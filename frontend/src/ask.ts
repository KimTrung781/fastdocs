import { tr } from "./i18n";

/**
 * An "are you sure?" box drawn by the app itself. window.confirm is not used: in Electron on Windows it can
 * leave the text boxes unable to take focus until the person switches to another window and back.
 */
export function ask(message: string, yes: string): Promise<boolean> {
  return new Promise((resolve) => {
    const before = document.activeElement as HTMLElement | null;
    const box = document.createElement("dialog");
    box.className = "ask";

    const text = document.createElement("p");
    text.id = "ask-text";
    text.textContent = message;
    box.setAttribute("aria-labelledby", text.id);

    let answered = false;
    const answer = (value: boolean) => {
      if (answered) return;
      answered = true;
      box.close();
      box.remove();
      before?.focus();
      resolve(value);
    };
    const button = (label: string, className: string, value: boolean) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = className;
      b.textContent = label;
      b.onclick = () => answer(value);
      return b;
    };

    const row = document.createElement("div");
    row.className = "ask-actions";
    const no = button(tr("Cancel"), "btn btn-quiet", false);
    row.append(no, button(yes, "btn btn-primary", true));
    box.append(text, row);
    box.addEventListener("close", () => answer(false)); // Escape
    document.body.append(box);
    box.showModal();
    no.focus(); // Enter pressed by habit must not destroy anything
  });
}

/** True while such a box is open (so Escape is left to it). */
export const asking = () => document.querySelector("dialog.ask") !== null;
