import { X } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { desktop } from "../desktop";
import type { SavedFile, SavingFile } from "../desktop";
import { rich, tr } from "../i18n";

/** Says how far the saving of a file is, then where it was saved, with buttons to open it, or that it did not work. */
export default function SavedBar() {
  const [saving, setSaving] = useState<SavingFile | null>(null);
  const [file, setFile] = useState<SavedFile | null>(null);
  const [problem, setProblem] = useState("");

  useEffect(() => desktop?.onSaving(setSaving), []);
  useEffect(
    () =>
      desktop?.onSaved((saved) => {
        setSaving(null);
        setProblem("");
        setFile(saved);
        if (saved.ok && /^WiWiPhotography-backup-.*\.zip$/i.test(saved.name)) {
          api.backupSaved().then(() => window.dispatchEvent(new Event("backup-saved")), () => {});
        }
      }),
    [],
  );

  if (saving) {
    return (
      <div className="saved-bar">
        <span className="saved-name">
          {rich("Saving {name}. Keep the app open and the drive connected.", { name: <strong>{saving.name}</strong> })}
        </span>
        <progress aria-label={saving.name} max={100} value={saving.percent} />
      </div>
    );
  }
  if (!file) return null;
  const open = async (how: "file" | "folder") => setProblem((await desktop?.openSaved(file.id, how)) ?? "");
  return (
    <div className={`saved-bar${file.ok ? "" : " failed"}`} role={file.ok ? "status" : "alert"}>
      {file.ok ? (
        <>
          <span className="saved-name">
            {rich("Saved {name} in {folder}", { name: <strong>{file.name}</strong>, folder: file.folder })}
          </span>
          {!/\.zip$/i.test(file.name) && (
            <button className="btn btn-quiet" onClick={() => void open("file")}>
              {tr("Open")}
            </button>
          )}
          <button className="btn btn-quiet" onClick={() => void open("folder")}>
            {tr("Show in folder")}
          </button>
        </>
      ) : (
        <span className="saved-name">
          {rich("{name} was not saved. If a file with this name is open in Word or Excel, close it there and try again. Otherwise check that the disk or USB drive is connected and has room.", {
            name: <strong>{file.name}</strong>,
          })}
        </span>
      )}
      {problem && <span className="error">{problem}</span>}
      <button className="icon-btn" aria-label={tr("Close this message")} onClick={() => setFile(null)}>
        <X size={16} />
      </button>
    </div>
  );
}
