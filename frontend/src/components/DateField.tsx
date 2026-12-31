import { CalendarDays } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { dayText, isDay, parseDay } from "../dates";
import { tr } from "../i18n";

interface Props {
  /** "2026-12-31", or "" */
  value: string;
  /** Gets the day, "" when emptied, or the text as typed while it is not a day (`wrongDay` finds those on saving). */
  onChange: (value: string) => void;
  disabled?: boolean;
  min?: string;
}

/**
 * A day, typed as 31/12/2026 or picked from a calendar.
 *
 * The browser's own date box follows the language of the computer. On one set to American English it wants the month
 * first, so 05/12 would quietly become 12 May, and it drops an impossible day such as 31/02 without a word.
 */
export default function DateField({ value, onChange, disabled, min }: Props) {
  const [text, setText] = useState(dayText(value));
  const [wrong, setWrong] = useState(false);
  const known = useRef(value); // the value this box itself reported last
  const calendar = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (value === known.current) return;
    known.current = value;
    setText(dayText(value));
    setWrong(false);
  }, [value]);

  function report(next: string) {
    known.current = next;
    if (next !== value) onChange(next);
  }

  function type(typed: string) {
    setText(typed);
    setWrong(false);
    report(typed.trim() ? (parseDay(typed) ?? typed) : "");
  }

  function leave() {
    const day = parseDay(text);
    if (day) setText(dayText(day)); // 5/1/26 becomes 05/01/2026
    setWrong(!day && text.trim() !== "");
  }

  return (
    <>
      <span className="datebox">
        <input
          type="text"
          inputMode="numeric"
          placeholder={disabled ? undefined : tr("dd/mm/yyyy")}
          maxLength={20}
          disabled={disabled}
          aria-invalid={wrong || undefined}
          value={text}
          onChange={(e) => type(e.target.value)}
          onBlur={leave}
        />
        {/* a convenience for the mouse; from the keyboard the day is typed */}
        <button type="button" tabIndex={-1} aria-hidden="true" title={tr("Pick from a calendar")} disabled={disabled} onClick={() => calendar.current?.showPicker()}>
          <CalendarDays size={16} />
        </button>
        <input
          ref={calendar}
          type="date"
          tabIndex={-1}
          aria-hidden="true"
          disabled={disabled}
          min={min && isDay(min) ? min : undefined}
          value={isDay(value) ? value : ""}
          onChange={(e) => {
            setText(dayText(e.target.value));
            setWrong(false);
            report(e.target.value);
          }}
        />
      </span>
      {wrong && <small className="error">{tr("Type the day like 31/12/2026.")}</small>}
    </>
  );
}
