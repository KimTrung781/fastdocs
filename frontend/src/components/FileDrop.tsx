import { useState } from "react";
import type { DragEvent, ReactNode } from "react";

/** An area on which files can be dropped. */
export default function FileDrop({ disabled, onFiles, children }: { disabled?: boolean; onFiles: (files: File[]) => void; children: ReactNode }) {
  const [over, setOver] = useState(false);
  const withFiles = (e: DragEvent) => !disabled && e.dataTransfer.types.includes("Files");
  return (
    <div
      className={`filedrop${over ? " over" : ""}`}
      onDragOver={(e) => {
        if (!withFiles(e)) return;
        e.preventDefault(); // "yes, it can be dropped here"
        setOver(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={(e) => {
        setOver(false);
        if (!withFiles(e)) return;
        e.preventDefault();
        onFiles(Array.from(e.dataTransfer.files));
      }}
    >
      {children}
    </div>
  );
}
