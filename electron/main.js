// Electron shell for WiWiPhotography: starts the Python backend, shows a window on it, and looks after both.
const { app, BrowserWindow, dialog, ipcMain, Menu, net, screen, session, shell } = require("electron");
const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const nodeNet = require("node:net");
const path = require("node:path");
const { language, tr } = require("./i18n");

const DEV = process.env.FASTDOCS_DEV === "1"; // `npm run dev` starts the API (8765) and Vite (5173) itself
const NO_DIALOGS = process.env.FASTDOCS_NO_DIALOGS === "1"; // automated tests: print and exit instead of showing dialogs
const ICON = path.join(__dirname, "..", "build", "icon.png");
const START_TIMEOUT_MS = 180_000; // an old computer whose virus scanner sees all these files for the first time is slow
const FILE_ROUTE = /^\/api\/documents\/\d+\/file$/;

// The app only ever talks to its own backend on this computer, and must keep working without the internet. The browser
// inside Electron would still go online by itself (for a spelling dictionary, at the first start), so it may not.
app.commandLine.appendSwitch("host-resolver-rules", "MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost");
app.commandLine.appendSwitch("no-proxy-server");

// The calendar behind a date box is the browser's own, and would be in the language of the computer. (It can only be told
// at the start, so after changing the language it follows the next time. British English: weeks start on Monday.)
app.commandLine.appendSwitch("lang", language() === "vi" ? "vi" : "en-GB");

let win = null;
let backend = null;
let quitting = false;
let pageOrigin = "";
let lastPageCrash = 0;

// ---------- logging ----------

function openLog() {
  const dir = app.getPath("logs");
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, "backend.log");
  try {
    if (fs.statSync(file).size > 5 * 1024 * 1024) fs.truncateSync(file, 0); // keep it small
  } catch {
    /* first run */
  }
  fs.appendFileSync(file, `\n--- WiWiPhotography started ${new Date().toISOString()} ---\n`);
  return { file, fd: fs.openSync(file, "a") };
}

function tail(file, lines = 12) {
  try {
    return fs.readFileSync(file, "utf8").trimEnd().split(/\r?\n/).slice(-lines).join("\n");
  } catch {
    return "";
  }
}

// ---------- backend process ----------

function freePort() {
  return new Promise((resolve, reject) => {
    const server = nodeNet.createServer();
    server.unref();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
  });
}

function backendCommand(port) {
  // -X utf8: the embedded Python ignores PYTHON* environment variables, so ask for UTF-8 on the command line.
  // -s (installed app): a computer with its own Python must not lend us the packages installed for it.
  const args = [...(app.isPackaged ? ["-s"] : []), "-X", "utf8", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(port), "--log-level", "warning"];

  if (app.isPackaged) {
    // The installed app is self-contained: its own Python, backend, web pages and OCR models live
    // in the resources folder, and nothing is downloaded or looked up online.
    const res = process.resourcesPath;
    const python = process.env.FASTDOCS_PYTHON || path.join(res, "python", process.platform === "win32" ? "python.exe" : "bin/python3");
    return {
      cmd: python,
      args,
      cwd: path.join(res, "backend"),
      env: {
        FASTDOCS_BUNDLED_MODELS: path.join(res, "models"), // VietOCR files
        PADDLE_PDX_CACHE_HOME: path.join(res, "models", "paddlex"), // PaddleOCR models
        PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK: "True", // no "is the model server reachable?" wait when offline
        HF_HUB_OFFLINE: "1",
        // A signed Mac app must not be written into (that breaks its signature), so Python may not save .pyc files there
        ...(process.platform === "darwin" ? { PYTHONDONTWRITEBYTECODE: "1" } : {}),
      },
    };
  }

  // Development: whatever Python is on the PATH (or FASTDOCS_PYTHON), running the repository's backend
  const cmd = process.env.FASTDOCS_PYTHON || "python";
  return { cmd, args, cwd: path.join(__dirname, "..", "backend"), env: {} };
}

/** The person's environment, without settings meant for some other Python on their computer. */
function baseEnv() {
  const env = { ...process.env };
  if (app.isPackaged) {
    delete env.PYTHONHOME;
    delete env.PYTHONPATH;
  }
  return env;
}

function startBackend(port, log, envOverrides = {}) {
  const { cmd, args, cwd, env } = backendCommand(port);
  const child = spawn(cmd, args, {
    cwd,
    windowsHide: true, // no console window flashing up on Windows
    stdio: ["ignore", log.fd, log.fd],
    env: {
      ...baseEnv(),
      ...env,
      ...envOverrides,
      FASTDOCS_DATA_DIR: app.getPath("userData"),
      FASTDOCS_APP_PID: String(process.pid), // it stops when this app ends, even in a crash (lifeline.py)
      PYTHONUTF8: "1",
      PYTHONIOENCODING: "utf-8",
    },
  });
  const exited = new Promise((resolve) => {
    child.once("error", (error) => resolve({ error }));
    child.once("exit", (code, signal) => resolve({ code, signal }));
  });
  return { child, exited, cmd };
}

// Windows exit codes that have a plain-language explanation
const EXIT_HINTS = {
  3221225501: "This usually means the processor is too old for the OCR engine, which needs AVX instructions (almost every PC made since 2013 has them).",
  3221225477: "This usually means the computer ran out of memory while reading a document. Close other programs and try again.",
};

function describeExit(info, cmd) {
  if (info.error) return tr("Python could not be started ({cmd}): {why}", { cmd, why: info.error.message });
  const base = tr("The WiWiPhotography service stopped ({code}).", { code: info.signal || info.code });
  return EXIT_HINTS[info.code] ? `${base} ${tr(EXIT_HINTS[info.code])}` : base;
}

/** What went wrong, with the last lines of the log for whoever is asked for help. */
const withLog = (what, file) => `${what}\n\n${tr("The end of the log:")}\n${tail(file)}\n\n${tr("Full log: {file}", { file })}`;

function healthy(port) {
  return new Promise((resolve) => {
    const req = http.get({ host: "127.0.0.1", port, path: "/api/health", timeout: 1500 }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitUntilReady(port, exited, cmd) {
  const never = new Promise(() => {});
  const started = Date.now();
  let reassured = false;
  while (Date.now() < started + START_TIMEOUT_MS) {
    if (await healthy(port)) return;
    if (!reassured && Date.now() > started + 10_000) {
      reassured = true;
      showOnSplash(tr("Starting… The first time can take a few minutes."));
    }
    const early = await Promise.race([(exited || never).then((info) => ({ info })), new Promise((r) => setTimeout(() => r(null), 300))]);
    if (early) throw new Error(describeExit(early.info, cmd));
  }
  throw new Error(tr("The WiWiPhotography service did not start within {seconds} seconds.", { seconds: START_TIMEOUT_MS / 1000 }));
}

function killBackend() {
  const child = backend;
  backend = null;
  if (!child || child.exitCode !== null || child.signalCode) return;
  if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(child.pid), "/T", "/F"], { windowsHide: true });
  else child.kill("SIGKILL");
}

/** Mac/Linux quit: ask politely, but a backend busy reading a document may take minutes to finish, so force it after 3 s. */
function stopBackendGracefully() {
  const child = backend;
  backend = null;
  if (!child || child.exitCode !== null || child.signalCode) return Promise.resolve();
  return new Promise((resolve) => {
    const force = setTimeout(() => child.kill("SIGKILL"), 3000);
    child.once("exit", () => {
      clearTimeout(force);
      resolve();
    });
    child.kill("SIGTERM");
  });
}

/**
 * macOS: a signed app must never be written into (that breaks its signature), and a downloaded app may even run
 * from a read-only copy. PaddleOCR keeps lock files next to its models, so on first start the models are copied
 * into the person's own data folder. (FASTDOCS_COPY_MODELS=1 does the same on any system; used by tests.)
 */
async function prepareModelCache() {
  if (!app.isPackaged || (process.platform !== "darwin" && process.env.FASTDOCS_COPY_MODELS !== "1")) return null;
  const source = path.join(process.resourcesPath, "models", "paddlex");
  const target = path.join(app.getPath("userData"), "paddlex");
  const marker = path.join(target, `.copied-${app.getVersion()}`);
  if (!fs.existsSync(marker)) {
    showOnSplash(tr("Preparing WiWiPhotography for the first time…"));
    fs.rmSync(target, { recursive: true, force: true });
    await fs.promises.cp(source, target, { recursive: true });
    fs.writeFileSync(marker, "ok");
  }
  return target;
}

/** Say what went wrong, and stop everything. */
function shutdown(code, title, message) {
  // Closed on purpose (maybe while it was still starting), or already told: what fails now only follows from that.
  if (quitting) return;
  quitting = true;
  killBackend();
  console.error(`${title}: ${message}`);
  if (!NO_DIALOGS) dialog.showErrorBox(title, message);
  app.exit(code);
}

// ---------- window ----------

const splash = () =>
  "data:text/html;charset=utf-8," +
  encodeURIComponent(`<!doctype html><meta charset="utf-8"><title>WiWiPhotography</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<body style="margin:0;font-family:'Segoe UI',system-ui,sans-serif;background:#f5f6f4;color:#1c2722">
<div style="height:48px;background:#17541f;color:#fff;display:flex;align-items:center;padding:0 20px;font-weight:600">WiWiPhotography</div>
<div style="display:flex;height:calc(100vh - 48px);align-items:center;justify-content:center;color:#66756d">${tr("Starting…")}</div></body>`);

function showOnSplash(text) {
  win?.webContents.executeJavaScript(`document.body.lastElementChild.textContent = ${JSON.stringify(text)}`).catch(() => {});
}

/** A question before something is lost. True when the person wants to close all the same. */
function closeAnyway(message, detail, yes) {
  if (NO_DIALOGS) return true;
  const options = { type: "question", title: "WiWiPhotography", message, detail, buttons: [tr("Go back"), yes], defaultId: 0, cancelId: 0, noLink: true };
  return dialog.showMessageBoxSync(win, options) === 1;
}

/** Whether the window filled the screen the last time. */
const windowNote = () => path.join(app.getPath("userData"), "window.json");

function wasMaximized() {
  try {
    return JSON.parse(fs.readFileSync(windowNote(), "utf8")).maximized === true;
  } catch {
    return false; // first start
  }
}

function createWindow() {
  // On a small laptop (or with large text set in Windows) 1280 x 800 does not fit, and the buttons at the bottom of
  // the window would be out of reach.
  const { width, height } = screen.getPrimaryDisplay().workAreaSize;
  win = new BrowserWindow({
    width: Math.min(1280, width),
    height: Math.min(800, height),
    minWidth: Math.min(900, width),
    minHeight: Math.min(560, height),
    autoHideMenuBar: true,
    title: "WiWiPhotography",
    icon: ICON,
    backgroundColor: "#f5f6f4",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      preload: path.join(__dirname, "preload.js"),
      spellcheck: false, // it would underline every Vietnamese word in red
    },
  });
  if (width < 1360 || height < 840 || wasMaximized()) win.maximize();
  win.on("close", (event) => {
    if (beingSaved.size > 0) {
      if (!closeAnyway(tr("Close while a file is still being saved?"), tr("The file will then be missing from the place you chose."), tr("Close anyway"))) {
        event.preventDefault();
        quitting = false;
        return;
      }
      for (const item of beingSaved) item.cancel();
    }
    try {
      fs.writeFileSync(windowNote(), JSON.stringify({ maximized: win.isMaximized() }));
    } catch {
      /* only a convenience */
    }
  });
  win.on("closed", () => {
    win = null;
  });
  win.webContents.on("will-prevent-unload", (event) => {
    // The page still has something unsaved (useAskBeforeClosing in frontend/src/hooks.ts).
    if (closeAnyway(tr("Close without saving?"), tr("Something you typed has not been saved yet."), tr("Close without saving"))) {
      event.preventDefault(); // that is: do not let the page prevent it
    } else quitting = false;
  });
  win.webContents.on("render-process-gone", (_event, { reason }) => {
    // Without this the window would stay empty. What was saved is safe: the backend is a process of its own.
    if (quitting || !pageOrigin || reason === "clean-exit") return;
    console.error(`The page stopped: ${reason}`);
    const again = Date.now() - lastPageCrash < 60_000;
    lastPageCrash = Date.now();
    if (again) shutdown(6, tr("WiWiPhotography stopped"), tr("The window stopped working twice in a row. Open WiWiPhotography again; what you saved is safe."));
    else win?.loadURL(pageOrigin).catch(() => {});
  });
  win.webContents.on("context-menu", (_event, { isEditable, selectionText, editFlags }) => {
    // Electron has no right-click menu of its own, and for many people that is the way to paste.
    const items = [];
    if (isEditable) items.push(entry("undo", "Undo", { enabled: editFlags.canUndo }), LINE, entry("cut", "Cut", { enabled: editFlags.canCut }));
    if (isEditable || selectionText.trim()) items.push(entry("copy", "Copy", { enabled: editFlags.canCopy }));
    if (isEditable) items.push(entry("paste", "Paste", { enabled: editFlags.canPaste }), LINE, entry("selectAll", "Select all"));
    if (items.length > 0) Menu.buildFromTemplate(items).popup({ window: win });
  });
  win.loadURL(splash());
}

// ---------- menus ----------

const LINE = { type: "separator" };

/** Something Electron can do by itself. Its own names for these are only in English. */
const entry = (role, label, more = {}) => ({ role, label: tr(label), ...more });

/**
 * Made here because Electron's standard menu has keys that throw away what was typed: Ctrl+R (load again) and
 * Ctrl+W (close). Made again when another language is chosen.
 */
function setMenu() {
  const mac = process.platform === "darwin";
  const appMenu = [
    entry("about", "About WiWiPhotography"),
    LINE,
    entry("services", "Services"),
    LINE,
    entry("hide", "Hide WiWiPhotography"),
    entry("hideOthers", "Hide others"),
    entry("unhide", "Show all"),
    LINE,
    entry("quit", "Quit WiWiPhotography"),
  ];
  const editMenu = [
    entry("undo", "Undo"),
    entry("redo", "Redo"),
    LINE,
    entry("cut", "Cut"),
    entry("copy", "Copy"),
    entry("paste", "Paste"),
    entry("selectAll", "Select all"),
  ];
  const viewMenu = [
    entry("resetZoom", "Normal size"),
    entry("zoomIn", "Larger"),
    entry("zoomIn", "Larger", { accelerator: "CommandOrControl+=", visible: false }), // the same key without Shift
    entry("zoomOut", "Smaller"),
    // not on Windows: F11 is easily hit by accident, and then the button to close the app is gone
    ...(mac ? [LINE, entry("togglefullscreen", "Full screen")] : []),
  ];
  Menu.setApplicationMenu(
    Menu.buildFromTemplate([
      ...(mac ? [{ role: "appMenu", submenu: appMenu }] : []),
      entry("editMenu", "Edit", { submenu: editMenu }), // on a Mac, copy and paste only work with this menu present
      entry("viewMenu", "View", { submenu: viewMenu }),
      ...(mac ? [entry("windowMenu", "Window", { submenu: [entry("minimize", "Minimize"), entry("zoom", "Zoom")] })] : []),
    ]),
  );
}

// ---------- files the person saves ----------

const savedFiles = new Map(); // number -> path: the page can only open what was saved here
const beingSaved = new Set(); // Electron's download items

/**
 * Remove what a save that did not work has left behind: half a backup on a USB drive looks like a good one.
 * An older file of the same name that could not be replaced (it is open in Excel, say) must stay.
 */
function removeHalfFile(file, since) {
  try {
    if (fs.statSync(file).mtimeMs >= since - 2000) fs.rmSync(file); // USB drives keep the time only to 2 seconds
  } catch {
    // nothing is there, or the drive itself is gone
  }
}

/**
 * Electron says nothing while a file is being written, nor when that is finished or did not work. The page shows all
 * three (SavedBar.tsx).
 */
function watchDownloads() {
  session.defaultSession.on("will-download", (_event, item) => {
    const since = Date.now();
    let gaveUp = false;
    item.on("updated", (_updated, state) => {
      const file = item.getSavePath();
      if (!file) return; // the "save as" window is still open
      if (state === "interrupted") {
        // The drive is full, for one. Electron would now wait for someone to say "go on", without telling anyone.
        gaveUp = true;
        setImmediate(() => item.cancel());
        return;
      }
      beingSaved.add(item);
      const total = item.getTotalBytes();
      win?.webContents.send("saving", { name: path.basename(file), percent: total ? Math.floor((100 * item.getReceivedBytes()) / total) : 0 });
    });
    item.once("done", (_done, state) => {
      beingSaved.delete(item);
      const file = item.getSavePath();
      if (state !== "completed" && file) removeHalfFile(file, since);
      if (state === "cancelled" && !gaveUp) return; // they closed the "save as" window, or the app
      const folder = path.dirname(file);
      const id = savedFiles.size + 1;
      savedFiles.set(id, file);
      if (state !== "completed") console.error(`Saving ${file} failed: ${state}`);
      win?.webContents.send("saved", { ok: state === "completed", name: path.basename(file), folder: path.basename(folder) || folder, id });
    });
  });
  ipcMain.handle("open-saved", async (_event, id, how) => {
    const file = savedFiles.get(id);
    if (!file || !fs.existsSync(file)) return tr("That file is no longer there.");
    if (how === "folder") {
      shell.showItemInFolder(file);
      return "";
    }
    return (await shell.openPath(file)) ? tr("No program on this computer can open this kind of file.") : "";
  });
}

const EXTENSION_BY_TYPE = {
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
  "application/pdf": ".pdf",
  "image/png": ".png",
  "image/jpeg": ".jpg",
  "image/bmp": ".bmp",
  "image/tiff": ".tif",
  "image/webp": ".webp",
  "image/heic": ".heic",
  "image/heif": ".heif",
};

/** The file name from a Content-Disposition header, in either form the server may use. */
function filenameFrom(disposition) {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition); // non-ASCII names, e.g. Vietnamese
  if (encoded) return decodeURIComponent(encoded[1]);
  const plain = /filename="([^"]+)"/i.exec(disposition) || /filename=([^;]+)/i.exec(disposition);
  return plain ? plain[1].trim() : "";
}

/** File systems limit a name to 255 bytes, and Vietnamese letters take up to three bytes each. */
function shortName(name, bytes = 120) {
  const ext = path.extname(name).slice(0, 12);
  let stem = [...name.slice(0, name.length - path.extname(name).length)];
  while (stem.length && Buffer.byteLength(stem.join("") + ext) > bytes) stem.pop();
  return (stem.join("").trim() || "document") + ext;
}

/** Remove the copies made by "Open original" in earlier sessions. */
function clearOpenedCopies() {
  try {
    fs.rmSync(path.join(app.getPath("temp"), "WiWiPhotography"), { recursive: true, force: true });
  } catch (err) {
    // Windows will not delete a file that Word still has open: it can stay until next time
    console.warn("Some opened copies are still in use:", err.message);
  }
}

const justOpened = new Set(); // Word takes a while to appear, and a double-click must not open two copies

/** "Open original": fetch the file and hand it to the person's own program (Word, a PDF viewer, ...). */
async function openOriginal(url) {
  if (justOpened.has(url)) return;
  justOpened.add(url);
  setTimeout(() => justOpened.delete(url), 3000);
  try {
    const res = await net.fetch(url);
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
    let name = filenameFrom(res.headers.get("content-disposition") || "") || "document";
    const type = (res.headers.get("content-type") || "").split(";")[0].trim();
    if (!path.extname(name)) name += EXTENSION_BY_TYPE[type] || ""; // without an extension nothing can open it
    name = shortName(name.replace(/[\\/:*?"<>|\x00-\x1f]+/g, "_"));
    const dir = path.join(app.getPath("temp"), "WiWiPhotography");
    fs.mkdirSync(dir, { recursive: true });
    const file = path.join(dir, `${Date.now()}-${name}`);
    fs.writeFileSync(file, Buffer.from(await res.arrayBuffer()));
    // Read-only, because this is a copy that is thrown away later: Word then offers "Save As" instead of letting
    // someone work on it and lose everything.
    fs.chmodSync(file, 0o444);
    const problem = await shell.openPath(file);
    if (problem) {
      console.error(`Could not open ${file}: ${problem}`);
      throw new Error(tr("No program on this computer can open this kind of file."));
    }
  } catch (err) {
    console.error("Open original failed:", err);
    if (!NO_DIALOGS) dialog.showErrorBox("WiWiPhotography", tr("The original could not be opened. {why}", { why: err.message }));
  }
}

function guardNavigation(webContents) {
  webContents.setWindowOpenHandler(({ url }) => {
    let u;
    try {
      u = new URL(url);
    } catch {
      return { action: "deny" };
    }
    if (u.origin === pageOrigin) {
      if (FILE_ROUTE.test(u.pathname)) openOriginal(url);
    } else if (u.protocol === "https:" || u.protocol === "http:") {
      shell.openExternal(url); // other sites open in the person's browser, never inside the app
    }
    return { action: "deny" };
  });
  webContents.on("will-navigate", (event, url) => {
    if (new URL(url).origin !== pageOrigin) {
      event.preventDefault();
      if (/^https?:/.test(url)) shell.openExternal(url);
    }
  });
}

// ---------- data from before the app was renamed ----------

/** The app used to be called FastDocs and kept its data under that name. Copy it over once; the old folder stays as a backup. */
function adoptOldData() {
  const target = app.getPath("userData");
  const old = path.join(path.dirname(target), "FastDocs");
  const db = path.join(target, "fastdocs.db");
  try {
    if (fs.existsSync(db) || !fs.existsSync(path.join(old, "fastdocs.db"))) return;
    fs.mkdirSync(target, { recursive: true });
    if (fs.existsSync(path.join(old, "files"))) fs.cpSync(path.join(old, "files"), path.join(target, "files"), { recursive: true });
    fs.copyFileSync(path.join(old, "fastdocs.db"), `${db}.part`);
    fs.renameSync(`${db}.part`, db); // last, so an interrupted copy is simply done again next time
    console.log(`Copied the data of the earlier version from ${old}`);
  } catch (err) {
    console.error("Could not copy the earlier version's data:", err);
    const what = tr("Your earlier projects could not be copied from {folder}. They are still there. {why}", { folder: old, why: err.message });
    if (!NO_DIALOGS) dialog.showErrorBox("WiWiPhotography", what);
    app.exit(4); // starting now would create an empty database and hide the old projects for good
  }
}

// ---------- start up ----------

async function main() {
  clearOpenedCopies();
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  setMenu();
  ipcMain.on("language-chosen", setMenu);
  watchDownloads();
  createWindow();

  const log = openLog();
  let port = 8765;
  let exited = null;
  let cmd = "";
  if (!DEV) {
    port = Number(process.env.FASTDOCS_PORT) || (await freePort());
    const modelCache = await prepareModelCache();
    ({ child: backend, exited, cmd } = startBackend(port, log, modelCache ? { PADDLE_PDX_CACHE_HOME: modelCache } : {}));
  }
  const webUrl = DEV ? "http://127.0.0.1:5173" : `http://127.0.0.1:${port}`;
  pageOrigin = new URL(webUrl).origin;

  try {
    await waitUntilReady(port, exited, cmd);
  } catch (err) {
    return shutdown(2, tr("WiWiPhotography could not start"), withLog(err.message, log.file));
  }

  // From here on, a backend that dies is something the person must hear about.
  exited?.then((info) => shutdown(3, tr("WiWiPhotography stopped"), withLog(describeExit(info, cmd), log.file)));

  if (!win) return; // closed while starting
  guardNavigation(win.webContents);
  try {
    await win.loadURL(webUrl);
    win?.webContents.navigationHistory.clear(); // there must be no way "back" to the "Starting…" page
  } catch (err) {
    if (win && !quitting) throw err; // otherwise it was only closed at this very moment
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit(); // already running: the first copy takes over
} else {
  adoptOldData();
  if (process.platform === "win32") app.setAppUserModelId("com.wiwiphotography.app");
  app.on("second-instance", () => {
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", () => {
    quitting = true;
  });
  app.on("will-quit", (event) => {
    if (process.platform === "win32" || !backend) return killBackend();
    event.preventDefault(); // wait (up to 3 s) for the backend to stop, then really quit
    stopBackendGracefully().then(() => app.exit(0));
  });
  app
    .whenReady()
    .then(main)
    .catch((err) => shutdown(5, tr("WiWiPhotography could not start"), `${err.message}\n\n${tr("Close other programs and open WiWiPhotography again.")}`));
}
