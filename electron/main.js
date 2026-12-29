// Electron shell for WiWiPhotography: starts the Python backend, shows a window on it, and looks after both.
const { app, BrowserWindow, dialog, net, session, shell } = require("electron");
const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const nodeNet = require("node:net");
const path = require("node:path");

const DEV = process.env.FASTDOCS_DEV === "1"; // `npm run dev` starts the API (8765) and Vite (5173) itself
const NO_DIALOGS = process.env.FASTDOCS_NO_DIALOGS === "1"; // automated tests: print and exit instead of showing dialogs
const ICON = path.join(__dirname, "..", "build", "icon.png");
const START_TIMEOUT_MS = 90_000;
const FILE_ROUTE = /^\/api\/documents\/\d+\/file$/;

let win = null;
let backend = null;
let quitting = false;
let pageOrigin = "";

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
    env: { ...baseEnv(), ...env, ...envOverrides, FASTDOCS_DATA_DIR: app.getPath("userData"), PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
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
  if (info.error) return `Could not start Python (${cmd}): ${info.error.message}`;
  const base = `The WiWiPhotography service stopped (${info.signal ? `signal ${info.signal}` : `exit code ${info.code}`}).`;
  return EXIT_HINTS[info.code] ? `${base} ${EXIT_HINTS[info.code]}` : base;
}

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
  const deadline = Date.now() + START_TIMEOUT_MS;
  while (Date.now() < deadline) {
    if (await healthy(port)) return;
    const early = await Promise.race([(exited || never).then((info) => ({ info })), new Promise((r) => setTimeout(() => r(null), 300))]);
    if (early) throw new Error(describeExit(early.info, cmd));
  }
  throw new Error(`The WiWiPhotography service did not start within ${START_TIMEOUT_MS / 1000} seconds.`);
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
    await win?.webContents.executeJavaScript("document.body && (document.body.lastElementChild.lastElementChild.textContent = 'Preparing WiWiPhotography for the first time…')").catch(() => {});
    fs.rmSync(target, { recursive: true, force: true });
    await fs.promises.cp(source, target, { recursive: true });
    fs.writeFileSync(marker, "ok");
  }
  return target;
}

/** Stop everything. With a title, tell the person what went wrong first. */
function shutdown(code, title, message) {
  quitting = true;
  killBackend();
  if (title) {
    console.error(`${title}: ${message}`);
    if (!NO_DIALOGS) dialog.showErrorBox(title, message);
  }
  app.exit(code);
}

// ---------- window ----------

const SPLASH =
  "data:text/html;charset=utf-8," +
  encodeURIComponent(`<!doctype html><meta charset="utf-8"><title>WiWiPhotography</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<body style="margin:0;font-family:'Segoe UI',system-ui,sans-serif;background:#f5f6f4;color:#1c2722">
<div style="height:48px;background:#17541f;color:#fff;display:flex;align-items:center;padding:0 20px;font-weight:600">WiWiPhotography</div>
<div style="display:flex;height:calc(100vh - 48px);align-items:center;justify-content:center;color:#66756d">Starting…</div></body>`);

function createWindow() {
  win = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 900,
    minHeight: 600,
    autoHideMenuBar: true,
    title: "WiWiPhotography",
    icon: ICON,
    backgroundColor: "#f5f6f4",
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  win.on("closed", () => {
    win = null;
  });
  win.loadURL(SPLASH);
}

const EXTENSION_BY_TYPE = {
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
  "application/pdf": ".pdf",
  "image/png": ".png",
  "image/jpeg": ".jpg",
  "image/bmp": ".bmp",
  "image/tiff": ".tif",
  "image/webp": ".webp",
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

/** "Open original": fetch the file and hand it to the person's own program (Word, a PDF viewer, ...). */
async function openOriginal(url) {
  try {
    const res = await net.fetch(url);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    let name = filenameFrom(res.headers.get("content-disposition") || "") || "document";
    const type = (res.headers.get("content-type") || "").split(";")[0].trim();
    if (!path.extname(name)) name += EXTENSION_BY_TYPE[type] || ""; // without an extension nothing can open it
    name = shortName(name.replace(/[\\/:*?"<>|\x00-\x1f]+/g, "_"));
    const dir = path.join(app.getPath("temp"), "WiWiPhotography");
    fs.mkdirSync(dir, { recursive: true });
    const file = path.join(dir, `${Date.now()}-${name}`);
    fs.writeFileSync(file, Buffer.from(await res.arrayBuffer()));
    const problem = await shell.openPath(file);
    if (problem) console.error(`Could not open ${file}: ${problem}`);
  } catch (err) {
    console.error("Open original failed:", err);
    if (!NO_DIALOGS) dialog.showErrorBox("WiWiPhotography", `The original could not be opened: ${err.message}`);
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
    if (!NO_DIALOGS) dialog.showErrorBox("WiWiPhotography", `Your earlier projects could not be copied from ${old}.\nThey are still there. ${err.message}`);
    app.exit(4); // starting now would create an empty database and hide the old projects for good
  }
}

// ---------- start up ----------

async function main() {
  clearOpenedCopies();
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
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
    return shutdown(2, "WiWiPhotography could not start", `${err.message}\n\nThe end of the log:\n${tail(log.file)}\n\nFull log: ${log.file}`);
  }

  // From here on, a backend that dies is something the person must hear about.
  exited?.then((info) => {
    if (!quitting) shutdown(3, "WiWiPhotography stopped", `${describeExit(info, cmd)}\n\nThe end of the log:\n${tail(log.file)}\n\nFull log: ${log.file}`);
  });

  if (!win) return; // closed while starting
  guardNavigation(win.webContents);
  await win.loadURL(webUrl);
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
    .catch((err) => shutdown(5, "WiWiPhotography could not start", `${err.message}\n\nClose other programs and open WiWiPhotography again.`));
}
