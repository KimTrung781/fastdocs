import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { countsText, fmtBytes, fmtDateTime } from "../types";
import type { BackupInfo } from "../types";
import { ask } from "../ask";
import { desktop, readyText } from "../desktop";
import { useStillHere } from "../hooks";
import { tr } from "../i18n";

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
    run(tr("Making the backup…"), async () => {
      const made = await api.createBackup();
      api.saveBackup(made.file);
      if (!desktop) void api.backupSaved(); // the desktop app reports it once the file has really been saved
      return readyText(tr("The backup ({size})", { size: fmtBytes(made.size) }));
    });

  const restore = (file: File) =>
    run(tr("Checking the file…"), async () => {
      const found = await api.checkBackup(file);
      if (!stillHere.current) return ""; // no question about it on another page, which would go on showing the old data
      const now = await api.backupInfo(); // what is there at this moment
      setInfo(now);
      const sure = await ask(
        [
          tr("Restore the backup made on {when}?", { when: fmtDateTime(found.created_at) }),
          `${tr("It holds {counts}.", { counts: countsText(found) })}\n${tr("It replaces what is in the app now: {counts}.", { counts: countsText(now) })}`,
          tr("The current data is kept aside, so you can undo this."),
        ].join("\n\n"),
        tr("Restore"),
      );
      if (!sure) return "";
      setBusy(tr("Restoring…"));
      setInfo(await api.applyRestore(found.token));
      return tr("Restored. The app now shows the data from the backup.");
    });

  const undo = async () => {
    if (!(await ask(tr("Bring back the data you had before the last restore? What is in the app now is kept aside."), tr("Bring it back")))) return;
    await run(tr("Restoring…"), async () => {
      setInfo(await api.undoRestore());
      return tr("Done. The earlier data is back.");
    });
  };

  return (
    <div className="page narrow">
      <div className="page-head">
        <h1>{tr("Backup and restore")}</h1>
      </div>

      <section className="panel">
        <h2>{tr("Back up")}</h2>
        <p>
          {tr("Saves all projects, documents, templates and quotations into one file. Keep it on a USB drive or in Google Drive, not only on this computer.")}
        </p>
        {info && (
          <p className="muted" data-testid="now">
            {tr("In the app now: {counts} ({size}).", { counts: countsText(info), size: fmtBytes(info.size) })}
            <br />
            {info.last_backup_at ? tr("Last backup saved on {when}.", { when: fmtDateTime(info.last_backup_at) }) : tr("No saved backup is known yet.")}
          </p>
        )}
        <button className="btn btn-primary" disabled={!!busy} onClick={backUp}>
          {tr("Back up now")}
        </button>
      </section>

      <section className="panel">
        <h2>{tr("Restore")}</h2>
        <p>{tr("Replaces what is in the app with what is in a backup file. You are asked to confirm first.")}</p>
        <button className="btn btn-quiet" disabled={!!busy} onClick={() => picker.current?.click()}>
          {tr("Restore from a backup file…")}
        </button>
        <input
          ref={picker}
          type="file"
          hidden
          accept=".zip"
          aria-label={tr("Backup file")}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = ""; // the same file can be chosen again
            if (file) void restore(file);
          }}
        />
      </section>

      {info?.previous && (
        <section className="panel">
          <h2>{tr("Undo the last restore")}</h2>
          <p>
            {tr("The data you had before is still on this computer: {counts}.", { counts: countsText(info.previous) })}
            {info.previous.saved_at && ` ${tr("It was kept on {when}.", { when: fmtDateTime(info.previous.saved_at) })}`}
          </p>
          <button className="btn btn-quiet" disabled={!!busy} onClick={undo}>
            {tr("Bring it back")}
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
