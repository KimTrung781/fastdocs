import { useLayoutEffect, useRef, useState } from "react";
import type { ChangeEvent, InputHTMLAttributes } from "react";

interface Props extends Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> {
  value: string;
  /** What to show for what was typed, or pasted, for example "1000" as "1,000". */
  format: (text: string, pasted: boolean) => string;
  /** The characters the person types; the others (thousands separators) are added by `format`. */
  typed?: RegExp;
  onChange: (value: string) => void;
}

/**
 * A text box that tidies its text while it is being typed.
 *
 * When code changes the text of a box, the browser moves the cursor to the end: turning 5,000,000 into 5,250,000 would
 * give 500,000,250. So the cursor is put back where the person was, with the same characters to its right.
 */
export default function FormattedInput({ value, format, typed = /\d/, onChange, ...rest }: Props) {
  const box = useRef<HTMLInputElement>(null);
  const edit = useRef<{ raw: string; at: number; forward: boolean } | null>(null);
  const [, redraw] = useState(0);

  useLayoutEffect(() => {
    const el = box.current;
    const last = edit.current;
    edit.current = null;
    if (!el || !last || document.activeElement !== el) return;
    const text = el.value;
    let pos = last.at;
    if (text !== last.raw) {
      let toTheRight = Array.from(last.raw.slice(last.at)).filter((c) => typed.test(c)).length;
      pos = text.length;
      while (toTheRight > 0 && pos > 0) if (typed.test(text[--pos])) toTheRight--;
      // left of a separator, so that the next Backspace takes away a digit (the Delete key works to the right)
      if (!last.forward && pos > 0 && !typed.test(text[pos - 1])) pos--;
    }
    el.setSelectionRange(pos, pos);
  });

  function change(e: ChangeEvent<HTMLInputElement>) {
    const { value: raw, selectionStart } = e.target;
    const how = (e.nativeEvent as InputEvent).inputType;
    edit.current = { raw, at: selectionStart ?? raw.length, forward: how === "deleteContentForward" };
    redraw((n) => n + 1); // also when the tidied text is the same as before
    onChange(format(raw, how === "insertFromPaste" || how === "insertFromDrop"));
  }

  return <input ref={box} value={value} onChange={change} {...rest} />;
}
