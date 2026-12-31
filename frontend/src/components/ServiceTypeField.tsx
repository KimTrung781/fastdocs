import { useEffect, useId, useState } from "react";
import { api } from "../api";
import { tr } from "../i18n";

interface Props {
  value: string;
  disabled?: boolean;
  hint?: string;
  onChange: (value: string) => void;
}

/** Free text, with the service types already in use offered as suggestions. */
export default function ServiceTypeField({ value, disabled, hint, onChange }: Props) {
  const listId = useId();
  const hintId = useId();
  const [known, setKnown] = useState<string[]>([]);
  useEffect(() => {
    api.serviceTypes().then(setKnown).catch(() => {}); // suggestions are only a convenience
  }, []);
  return (
    <div className="field">
      <label>
        {tr("Service type")}
        <input
          list={listId}
          maxLength={80}
          disabled={disabled}
          placeholder={tr("e.g. F&B photo")}
          aria-describedby={hint ? hintId : undefined}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      </label>
      <datalist id={listId}>
        {known.map((k) => (
          <option key={k} value={k} />
        ))}
      </datalist>
      {hint && (
        <small id={hintId} className="muted">
          {hint}
        </small>
      )}
    </div>
  );
}
