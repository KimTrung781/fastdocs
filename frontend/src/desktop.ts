import { tr } from "./i18n";

/** What the desktop app offers to its page (electron/preload.js). In an ordinary browser there is none of it. */
export interface SavedFile {
  ok: boolean; // false: it could not be written (a full disk, a USB drive that was pulled out)
  name: string;
  folder: string;
  id: number; // to open it with
}

export interface SavingFile {
  name: string;
  percent: number;
}

interface Desktop {
  onSaving: (listener: (file: SavingFile) => void) => () => void;
  onSaved: (listener: (file: SavedFile) => void) => () => void;
  openSaved: (id: number, how: "file" | "folder") => Promise<string>;
  languageChosen: () => void;
}

declare global {
  interface Window {
    desktop?: Desktop;
  }
}

export const desktop = window.desktop;

/** After a file was handed over for saving. The desktop app shows its own message once it has really been saved. */
export const readyText = (name: string) => (desktop ? "" : tr("{name} is ready: choose where to save it.", { name }));
