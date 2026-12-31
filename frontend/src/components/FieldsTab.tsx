import { Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api";
import { rich, tr } from "../i18n";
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

/** Two neighbouring characters of one word, or of one run of the same sign (a dotted line). As in docx_tools.py. */
const belongTogether = (a: string, b: string) =>
  (/[\p{L}\p{N}\p{M}]/u.test(a) && /[\p{L}\p{N}\p{M}]/u.test(b)) || (a === b && !/\s/.test(a));

/** Where the text stands on its own in a paragraph: "An" is not found inside "Anh". Positions in letters. */
function standsAlone(paragraph: string, needle: string): number[] {
  const text = Array.from(paragraph);
  const wanted = Array.from(needle);
  const found: number[] = [];
  for (let at = 0; at + wanted.length <= text.length; at++) {
    if (!wanted.every((c, i) => text[at + i] === c)) continue;
    const end = at + wanted.length;
    if (at > 0 && belongTogether(text[at - 1], text[at])) continue;
    if (end < text.length && belongTogether(text[end - 1], text[end])) continue;
    found.push(at);
    at = end - 1;
  }
  return found;
}

const placesText = (n: number) => (n === 1 ? tr("1 place") : tr("{n} places", { n }));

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

  const sameWords = field.detail.toLowerCase() === field.name.trim().toLowerCase();
  return (
    <li className="field-row">
      <input aria-label={tr("Field name")} maxLength={120} list="detail-names" value={name} onChange={(e) => setName(e.target.value)} onBlur={rename} />
      <span className="field-sample" title={field.sample_value}>
        {field.sample_value}
      </span>
      <span className="field-meta">
        <button className="link-btn" onClick={() => onShow(field.id)}>
          {placesText(field.spots.length)}
        </button>
        <button className="icon-btn" aria-label={tr("Delete field {name}", { name: field.name })} onClick={remove}>
          <Trash2 size={16} />
        </button>
      </span>
      {field.detail && (
        <small className="field-auto">{sameWords ? tr("Filled in from the project") : tr("Filled in from the project: {detail}", { detail: field.detail })}</small>
      )}
    </li>
  );
}

export default function FieldsTab({ tpl, onChange }: { tpl: TemplateDetail; onChange: (t: TemplateDetail) => void }) {
  const [paras, setParas] = useState<PreviewParagraph[] | null>(null);
  const [details, setDetails] = useState<string[]>([]); // names that the app fills in from a project
  const [pending, setPending] = useState<Pending | null>(null);
  const [name, setName] = useState("");
  const [everywhere, setEverywhere] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const previewRef = useRef<HTMLDivElement>(null);
  const pressedIn = useRef<HTMLElement | null>(null); // the paragraph in which the mouse button went down

  useEffect(() => {
    api
      .templatePreview(tpl.id)
      .then(setParas)
      .catch((e: Error) => setError(e.message));
    api.projectDetails().then(setDetails).catch(() => {}); // only suggestions
  }, [tpl.id]);

  // paragraph index -> the highlighted spans inside it
  const spotsByPara = useMemo(() => {
    const m = new Map<number, { s: number; e: number; field: TemplateField }[]>();
    for (const field of tpl.fields)
      for (const sp of field.spots) m.set(sp.p, [...(m.get(sp.p) ?? []), { s: sp.s, e: sp.e, field }]);
    for (const list of m.values()) list.sort((a, b) => a.s - b.s);
    return m;
  }, [tpl.fields]);

  function takeSelection(pressed: HTMLElement) {
    const sel = window.getSelection();
    if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return;
    const range = sel.getRangeAt(0).cloneRange();
    // dragged past the edge of the document: up to the end of the paragraph it began in
    if (!previewRef.current?.contains(range.startContainer)) range.setStart(pressed, 0);
    if (!previewRef.current?.contains(range.endContainer)) range.setEnd(pressed, pressed.childNodes.length);
    const el = paraOf(range.startContainer);
    if (el && el !== paraOf(range.endContainer)) {
      // a triple click takes the whole paragraph, and the browser ends that at the start of the next one
      const rest = range.cloneRange();
      rest.setStart(el, el.childNodes.length);
      if (rest.toString().trim() === "") range.setEnd(el, el.childNodes.length);
    }
    if (!el || el !== paraOf(range.endContainer)) {
      setPending(null);
      setError(tr("Select text inside one paragraph."));
      return;
    }
    const before = range.cloneRange();
    before.selectNodeContents(el);
    before.setEnd(range.startContainer, range.startOffset);
    const letters = Array.from(el.textContent ?? "");
    let start = letterCount(before.toString());
    let end = start + letterCount(range.toString());
    while (start < end && /\s/.test(letters[start])) start++;
    while (end > start && /\s/.test(letters[end - 1])) end--;
    if (start === end) return;
    const blank = !letters.slice(start, end).some((c) => /[\p{L}\p{N}]/u.test(c));
    if (blank) {
      // a dotted line to write on: take all of it, or some dots would stay behind the filled-in text
      while (start > 0 && letters[start - 1] === letters[start]) start--;
      while (end < letters.length && letters[end] === letters[end - 1]) end++;
    }
    setError("");
    setEverywhere(!blank); // the other dotted lines are for other things
    setPending({ p: Number(el.dataset.p), start, end, text: letters.slice(start, end).join("") });
  }

  // The button may be let go outside the document, so that is listened for on the whole page.
  useEffect(() => {
    const onMouseUp = () => {
      const pressed = pressedIn.current;
      pressedIn.current = null;
      if (pressed) takeSelection(pressed);
    };
    document.addEventListener("mouseup", onMouseUp);
    return () => document.removeEventListener("mouseup", onMouseUp);
  }, []);

  async function makeField(e: FormEvent) {
    e.preventDefault();
    if (!pending || busy) return;
    if (!name.trim()) {
      setError(tr("Give the field a name."));
      return;
    }
    setBusy(true);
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
    } finally {
      setBusy(false);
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
  // the selected place always counts, the others where the same text stands on its own
  const places = !pending
    ? 0
    : 1 +
      (paras ?? []).reduce(
        (n, p) =>
          n + standsAlone(p.text, pending.text).filter((at) => p.index !== pending.p || at >= pending.end || at + letterCount(pending.text) <= pending.start).length,
        0,
      );

  return (
    <div className="editor">
      <div>
        {tpl.source_kind !== "docx" && (
          <p className="note">
            {tr("This template was made from a PDF, a photo or a scan. WiWiPhotography rebuilt it as a plain Word document, so its fonts and layout differ from the original.")}
          </p>
        )}
        <div className="preview" ref={previewRef} onMouseDown={(e) => (pressedIn.current = paraOf(e.target as Node))}>
          {!paras && !error && <p className="muted">{tr("Loading…")}</p>}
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
              {rich("Selected: {text}", { text: <strong>“{pending.text.length > 70 ? `${pending.text.slice(0, 70)}…` : pending.text}”</strong> })}
            </div>
            <div className="selbar-row">
              <input
                aria-label={tr("Name for the new field")}
                maxLength={120}
                placeholder={tr("Field name, e.g. Customer name")}
                list="field-names"
                autoFocus
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <datalist id="field-names">
                {[...new Set([...tpl.fields.map((f) => f.name), ...details])].map((n) => (
                  <option key={n} value={n} />
                ))}
              </datalist>
              <button className="btn btn-primary" type="submit" disabled={busy}>
                {sameName ? tr("Add to field") : tr("Make field")}
              </button>
              <button className="btn btn-quiet" type="button" onClick={() => setPending(null)}>
                {tr("Cancel")}
              </button>
            </div>
            <label className="check-row">
              <input type="checkbox" checked={everywhere} onChange={(e) => setEverywhere(e.target.checked)} />
              {tr("Use it everywhere this exact text appears ({places})", { places: placesText(places) })}
            </label>
            {sameName && <span className="muted small">{tr("A field called “{name}” exists, so this adds one more place to it.", { name: sameName.name })}</span>}
          </form>
        ) : (
          <p className="muted small hint">{tr("Select text in the document to turn it into a field.")}</p>
        )}
      </div>

      <aside className="fields-panel">
        <datalist id="detail-names">
          {details.map((n) => (
            <option key={n} value={n} />
          ))}
        </datalist>
        <h2>
          {tr("Fields")} ({tpl.fields.length})
        </h2>
        {error && (
          <p className="error small" role="alert">
            {error}
          </p>
        )}
        {tpl.fields.length === 0 ? (
          <p className="muted small">{tr("No fields yet. Select text in the document to make one.")}</p>
        ) : (
          <ul className="field-list">
            {tpl.fields.map((f) => (
              <FieldRow key={f.id} field={f} onChange={onChange} onError={setError} onShow={show} />
            ))}
          </ul>
        )}
        <p className="muted small hint">
          {tr("Give a field the name of a project detail, such as {examples}, and the app fills it in when you choose the project.", {
            examples: `${tr("Contract value")}, ${tr("Contract value in words")}, ${tr("Invoice number")}`,
          })}
        </p>
      </aside>
    </div>
  );
}
