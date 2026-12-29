import { Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api";
import type { PreviewParagraph, TemplateDetail, TemplateField } from "../types";

interface Pending {
  p: number;
  start: number;
  end: number;
  text: string;
}

const paraOf = (n: Node | null): HTMLElement | null =>
  (n instanceof Element ? n : (n?.parentElement ?? null))?.closest<HTMLElement>("[data-p]") ?? null;

// The server counts an emoji (or another rare symbol) as one character, the browser as two. Positions
// sent to it and received from it are in its count, so text is measured and cut letter by letter.
const letterCount = (text: string) => Array.from(text).length;

const countOccurrences = (haystack: string, needle: string) => (needle ? haystack.split(needle).length - 1 : 0);

function FieldRow({
  field,
  onChange,
  onError,
  onShow,
}: {
  field: TemplateField;
  onChange: (t: TemplateDetail) => void;
  onError: (message: string) => void;
  onShow: (id: number) => void;
}) {
  const [name, setName] = useState(field.name);
  useEffect(() => setName(field.name), [field.name]);

  async function rename() {
    if (name.trim() === field.name) return;
    if (!name.trim()) {
      setName(field.name);
      return;
    }
    try {
      onError("");
      onChange(await api.renameTemplateField(field.id, name));
    } catch (e) {
      onError((e as Error).message);
      setName(field.name);
    }
  }

  async function remove() {
    try {
      onChange(await api.deleteTemplateField(field.id));
    } catch (e) {
      onError((e as Error).message);
    }
  }

  return (
    <li className="field-row">
      <input aria-label="Field name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} onBlur={rename} />
      <span className="field-sample" title={field.sample_value}>
        {field.sample_value}
      </span>
      <span className="field-meta">
        <button className="link-btn" onClick={() => onShow(field.id)}>
          {field.spots.length} {field.spots.length === 1 ? "place" : "places"}
        </button>
        <button className="icon-btn" aria-label={`Delete field ${field.name}`} onClick={remove}>
          <Trash2 size={16} />
        </button>
      </span>
    </li>
  );
}

export default function FieldsTab({ tpl, onChange }: { tpl: TemplateDetail; onChange: (t: TemplateDetail) => void }) {
  const [paras, setParas] = useState<PreviewParagraph[] | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [name, setName] = useState("");
  const [everywhere, setEverywhere] = useState(true);
  const [error, setError] = useState("");
  const previewRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api
      .templatePreview(tpl.id)
      .then(setParas)
      .catch((e: Error) => setError(e.message));
  }, [tpl.id]);

  // paragraph index -> the highlighted spans inside it
  const spotsByPara = useMemo(() => {
    const m = new Map<number, { s: number; e: number; field: TemplateField }[]>();
    for (const field of tpl.fields)
      for (const sp of field.spots) m.set(sp.p, [...(m.get(sp.p) ?? []), { s: sp.s, e: sp.e, field }]);
    for (const list of m.values()) list.sort((a, b) => a.s - b.s);
    return m;
  }, [tpl.fields]);

  function onMouseUp() {
    const sel = window.getSelection();
    if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return;
    const range = sel.getRangeAt(0);
    const el = paraOf(range.startContainer);
    if (!el || el !== paraOf(range.endContainer) || !previewRef.current?.contains(el)) {
      setPending(null);
      setError("Select text inside one paragraph.");
      return;
    }
    const before = range.cloneRange();
    before.selectNodeContents(el);
    before.setEnd(range.startContainer, range.startOffset);
    const start = letterCount(before.toString());
    const raw = range.toString();
    const lead = raw.length - raw.trimStart().length;
    const text = raw.trim();
    if (!text) return;
    setError("");
    setPending({ p: Number(el.dataset.p), start: start + lead, end: start + lead + letterCount(text), text });
  }

  async function makeField(e: FormEvent) {
    e.preventDefault();
    if (!pending) return;
    if (!name.trim()) {
      setError("Give the field a name.");
      return;
    }
    try {
      onChange(
        await api.addTemplateField(tpl.id, {
          name,
          p: pending.p,
          start: pending.start,
          end: pending.end,
          scope: everywhere ? "all" : "one",
        })
      );
      setPending(null);
      setName("");
      setError("");
      window.getSelection()?.removeAllRanges();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  function show(fieldId: number) {
    const marks = previewRef.current?.querySelectorAll<HTMLElement>(`mark[data-field="${fieldId}"]`);
    const first = marks?.[0];
    if (!first) return;
    first.scrollIntoView({ block: "center", behavior: "smooth" });
    marks.forEach((m) => {
      m.classList.remove("flash");
      void m.offsetWidth; // restart the animation
      m.classList.add("flash");
    });
  }

  const sameName = pending && tpl.fields.find((f) => f.name.toLowerCase() === name.trim().toLowerCase());
  const places = pending && paras ? paras.reduce((n, p) => n + countOccurrences(p.text, pending.text), 0) : 0;

  return (
    <div className="editor">
      <div>
        {tpl.source_kind !== "docx" && (
          <p className="note">
            This template was made from a {tpl.source_kind === "pdf" ? "PDF" : "photo or scan"}. WiWiPhotography rebuilt it as a
            plain Word document, so its fonts and layout differ from the original.
          </p>
        )}
        <div className="preview" ref={previewRef} onMouseUp={onMouseUp}>
          {!paras && !error && <p className="muted">Loading…</p>}
          {paras?.map((par) => {
            const spots: { s: number; e: number; field?: TemplateField }[] = [...(spotsByPara.get(par.index) ?? [])];
            if (pending && pending.p === par.index && !spots.some((sp) => pending.start < sp.e && sp.s < pending.end)) {
              spots.push({ s: pending.start, e: pending.end });
              spots.sort((a, b) => a.s - b.s);
            }
            const letters = Array.from(par.text);
            const cut = (from: number, to?: number) => letters.slice(from, to).join("");
            const parts: (string | JSX.Element)[] = [];
            let pos = 0;
            for (const sp of spots) {
              if (sp.s > pos) parts.push(cut(pos, sp.s));
              parts.push(
                sp.field ? (
                  <mark key={`${sp.field.id}-${sp.s}`} data-field={sp.field.id} data-name={sp.field.name}>
                    {cut(sp.s, sp.e)}
                  </mark>
                ) : (
                  <mark key="pending" className="pending">
                    {cut(sp.s, sp.e)}
                  </mark>
                )
              );
              pos = sp.e;
            }
            if (pos < letters.length) parts.push(cut(pos));
            return (
              <p key={par.index} className={`pv-p${par.in_table ? " pv-cell" : ""}`} data-p={par.index}>
                {parts}
              </p>
            );
          })}
        </div>

        {pending ? (
          <form className="selbar" onSubmit={makeField}>
            <div className="selbar-text">
              Selected: <strong>“{pending.text.length > 70 ? `${pending.text.slice(0, 70)}…` : pending.text}”</strong>
            </div>
            <div className="selbar-row">
              <input
                aria-label="Name for the new field"
                maxLength={120}
                placeholder="Field name, e.g. Customer name"
                list="field-names"
                autoFocus
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <datalist id="field-names">
                {tpl.fields.map((f) => (
                  <option key={f.id} value={f.name} />
                ))}
              </datalist>
              <button className="btn btn-primary" type="submit">
                {sameName ? "Add to field" : "Make field"}
              </button>
              <button className="btn btn-quiet" type="button" onClick={() => setPending(null)}>
                Cancel
              </button>
            </div>
            <label className="check-row">
              <input type="checkbox" checked={everywhere} onChange={(e) => setEverywhere(e.target.checked)} />
              Use it everywhere this exact text appears ({places} {places === 1 ? "place" : "places"})
            </label>
            {sameName && <span className="muted small">A field called “{sameName.name}” exists, so this adds one more place to it.</span>}
          </form>
        ) : (
          <p className="muted small hint">Select text in the document to turn it into a field.</p>
        )}
      </div>

      <aside className="fields-panel">
        <h2>Fields ({tpl.fields.length})</h2>
        {error && (
          <p className="error small" role="alert">
            {error}
          </p>
        )}
        {tpl.fields.length === 0 ? (
          <p className="muted small">No fields yet. Select text in the document to make one.</p>
        ) : (
          <ul className="field-list">
            {tpl.fields.map((f) => (
              <FieldRow key={f.id} field={f} onChange={onChange} onError={setError} onShow={show} />
            ))}
          </ul>
        )}
      </aside>
    </div>
  );
}
