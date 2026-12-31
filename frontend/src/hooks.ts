import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { ask } from "./ask";
import { tr } from "./i18n";

/** False once the page has been left: an answer that comes in late must not take the person somewhere else. */
export function useStillHere() {
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);
  return here;
}

/** While something is unsaved, closing the window is not silent: the desktop app then asks (see electron/main.js). */
export function useAskBeforeClosing(unsaved: boolean) {
  useEffect(() => {
    if (!unsaved) return;
    const onClose = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", onClose);
    return () => window.removeEventListener("beforeunload", onClose);
  }, [unsaved]);
}

let question = ""; // of the page that is open now, if something in it is unsaved

/** Whether the page may be left (or loaded anew): asks when something in it is unsaved. */
export const mayLeave = async () => !question || ask(question, tr("Leave"));

/** While something is unsaved, ask before another page is opened or the window is closed. */
export function useAskBeforeLeaving(unsaved: boolean, words: string) {
  const navigate = useNavigate();
  useAskBeforeClosing(unsaved);
  useEffect(() => {
    if (!unsaved) return;
    question = words;
    const onClick = (e: MouseEvent) => {
      const link = (e.target as Element).closest?.('a[href^="#/"]');
      if (!link) return;
      e.preventDefault(); // hold the click until the person has answered
      e.stopPropagation();
      const to = link.getAttribute("href")!.slice(1);
      void mayLeave().then((leave) => leave && navigate(to));
    };
    document.addEventListener("click", onClick, true);
    return () => {
      question = "";
      document.removeEventListener("click", onClick, true);
    };
  }, [unsaved, words, navigate]);
}
