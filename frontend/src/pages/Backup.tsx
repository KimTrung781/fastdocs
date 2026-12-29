import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { countsText, fmtBytes, fmtDateTime } from "../types";
import type { BackupInfo } from "../types";
import { ask } from "../ask";
import { desktop, readyText } from "../desktop";
import { useStillHere } from "../hooks";

export default function Backup() {
  const [info, setInfo] = useState<BackupInfo | null>(null);
  const [busy, setBusy] = useState(""); // what is being done, empty when idle
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const picker = useRef<HTMLInputElement>(null);
  const stillHere = useStillHere();

  useEffect(() => {
    const load = () => api.backupInfo().then(setInfo).catch((e: Error) => setError(e.message));
    void load();
    const saved = () => {
      setDone("");
      void load();
    };
    window.addEventListener("backup-saved", saved); // from SavedBar
    return () => window.removeEventListener("backup-saved", saved);
  }, []);

  async function run(label: string, action: () => Promise<string>) {
    setBusy(label);
    setError("");
    setDone("");
    try {
      setDone(await action());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  const backUp = () =>
    run("Making the backup…", async () => {
      const made = await api.createBackup();
      api.saveBackup(made.file);
      if (!desktop) void api.backupSaved(); // the desktop app reports it once the file has really been saved
      return readyText(`The backup (${fmtBytes(made.size)})`);
    });

  const restore = (file: File) =>
    run("Checking the file…", async () => {
      const found = await api.checkBackup(file);
      if (!stillHere.current) return ""; // no question about it on another page, which would go on showing the old data
      const now = await api.backupInfo(); // what is there at this moment
      setInfo(now);
      const sure = await ask(
        `Restore the backup made on ${fmtDateTime(found.created_at)}?\n\n` +
          `It holds ${countsText(found)}.\n` +
          `It replaces what is in the app now: ${countsText(now)}.\n\n` +
          "The current data is kept aside, so you can undo this.",
        "Restore",
      );
      if (!sure) return "";
      setBusy("Restoring…");
      setInfo(await api.applyRestore(found.token));
      return "Restored. The app now shows the data from the backup.";
    });

  const undo = async () => {
    if (!(await ask("Bring back the data you had before the last restore? What is in the app now is kept aside.", "Bring it back"))) return;
    await run("Restoring…", async () => {
      setInfo(await api.undoRestore());
      return "Done. The earlier data is back.";
    });
  };

  return (
    <div className="page narrow">
      <div className="page-head">
        <h1>Backup and restore</h1>
      </div>

      <section className="panel">
        <h2>Back up</h2>
        <p>
          Saves all projects, documents, templates and quotations into one file. Keep it on a USB drive or in Google Drive, not only
          on this computer.
        </p>
        {info && (
          <p className="muted" data-testid="now">
            In the app now: {countsText(info)} ({fmtBytes(info.size)}).
            <br />
            {info.last_backup_at ? `Last backup saved on ${fmtDateTime(info.last_backup_at)}.` : "No saved backup is known yet."}
          </p>
        )}
        <button className="btn btn-primary" disabled={!!busy} onClick={backUp}>
          Back up now
        </button>
      </section>

      <section className="panel">
        <h2>Restore</h2>
        <p>Replaces what is in the app with what is in a backup file. You are asked to confirm first.</p>
        <button className="btn btn-quiet" disabled={!!busy} onClick={() => picker.current?.click()}>
          Restore from a backup file…
        </button>
        <input
          ref={picker}
          type="file"
          hidden
          accept=".zip"
          aria-label="Backup file"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = ""; // the same file can be chosen again
            if (file) void restore(file);
          }}
        />
      </section>

      {info?.previous && (
        <section className="panel">
          <h2>Undo the last restore</h2>
          <p>
            The data you had before is still on this computer
            {info.previous.saved_at ? ` (kept on ${fmtDateTime(info.previous.saved_at)})` : ""}: {countsText(info.previous)}.
          </p>
          <button className="btn btn-quiet" disabled={!!busy} onClick={undo}>
            Bring it back
          </button>
        </section>
      )}

      {/* stays in view, whichever button was pressed and however small the window is */}
      {(busy || error || done) && (
        <div className="result-bar">
          {busy && (
            <p className="muted" role="status">
              {busy}
            </p>
          )}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {done && <p className="ok">{done}</p>}
        </div>
      )}
    </div>
  );
}
