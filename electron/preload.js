// The few things the page may ask of the desktop app (frontend/src/desktop.ts). It has no other access to the computer.
const { contextBridge, ipcRenderer } = require("electron");

/** Lets the page listen to one kind of message. What it gets back is a function that stops it. */
const listenTo = (channel) => (listener) => {
  const relay = (_event, message) => listener(message);
  ipcRenderer.on(channel, relay);
  return () => ipcRenderer.removeListener(channel, relay);
};

contextBridge.exposeInMainWorld("desktop", {
  /** A file is being written, and how far that is. */
  onSaving: listenTo("saving"),
  /** A file has been saved, or could not be. */
  onSaved: listenTo("saved"),
  /** Open a saved file ("file") or show where it is ("folder"). Answers with a message when that does not work. */
  openSaved: (id, how) => ipcRenderer.invoke("open-saved", id, how),
  /** Another language was chosen: the menus have to follow. */
  languageChosen: () => ipcRenderer.send("language-chosen"),
});
