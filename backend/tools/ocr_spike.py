"""Document spike: see how well we can read YOUR documents before we build around it.

Usage (from the backend/ folder):

    python tools/ocr_spike.py "C:\\path\\to\\contract.docx"      # Word: text is read directly, no OCR
    python tools/ocr_spike.py scan1.png doc2.pdf                # images/PDF: PaddleOCR (needs requirements-ocr.txt)
    python tools/ocr_spike.py doc.pdf --engine paddle           # PaddleOCR alone (default: viet = PaddleOCR + VietOCR)
    python tools/ocr_spike.py doc.pdf --dpi 400                 # PDFs are rendered at 300 dpi by default
    python tools/ocr_spike.py photo.jpg --upscale 2             # enlarge small images before OCR
    python tools/ocr_spike.py doc.pdf --engine paddle --version PP-OCRv5   # compare PaddleOCR generations
    python tools/ocr_spike.py doc.pdf --lang en                 # compare language settings

For every input it prints the lines it found and the candidate "label: value" params, and writes
<name>.<settings>.json into ./tools/spike_out,
plus a PNG of every page exactly as the OCR saw it (so you can check what it was given). For scans, low-confidence lines and wrong diacritics are what
we want to look at.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `app.ocr_engine` is importable

LABEL_VALUE = re.compile(r"^\s*(?P<label>[^:：]{2,60}?)\s*[:：]\s*(?P<value>\S.*)$")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}

OCR_INSTALL_HELP = """
PaddleOCR is not installed in this Python environment. Install it with:

    python -m pip install paddlepaddle==3.2.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
    python -m pip install -r requirements-ocr.txt

If pip cannot find paddlepaddle 3.2.0, drop the "==3.2.0" part. If installation fails, check
`python --version`: 3.10 to 3.12 is the safest range.
"""

_ocr = None


def get_ocr(lang: str, version: str | None):
    """Load PaddleOCR once, only when an image/PDF actually needs it."""
    global _ocr
    if _ocr is None:
        try:
            from paddleocr import PaddleOCR
        except ModuleNotFoundError as e:
            if (e.name or "").split(".")[0] in {"paddleocr", "paddle", "paddlex"}:
                print(OCR_INSTALL_HELP, file=sys.stderr)
                raise SystemExit(1)
            raise
        _ocr = PaddleOCR(
            lang=lang,
            ocr_version=version,  # None = let PaddleOCR pick the default for the language
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
    return _ocr


# ---------- Word documents: read the text directly ----------

def read_docx(path: Path) -> list[dict]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))
    lines: list[str] = []
    params: list[dict] = []

    def add_pair(label: str, value: str, source: str):
        params.append({"label": label.strip().rstrip(":：").strip(), "value": value.strip(),
                       "score": None, "source": source})

    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = Paragraph(child, doc).text.strip()
            if text:
                lines.append(text)
                m = LABEL_VALUE.match(text)
                if m:
                    add_pair(m["label"], m["value"], "paragraph")
        elif tag == "tbl":
            for row in Table(child, doc).rows:
                cells: list[str] = []
                for cell in row.cells:
                    t = " ".join(cell.text.split())
                    if t and (not cells or cells[-1] != t):  # merged cells repeat their text
                        cells.append(t)
                if not cells:
                    continue
                lines.append(" | ".join(cells))
                if len(cells) == 2 and len(cells[0]) <= 60:
                    add_pair(cells[0], cells[1], "table")
                else:
                    for t in cells:
                        m = LABEL_VALUE.match(t)
                        if m:
                            add_pair(m["label"], m["value"], "table")
    return [{"page": 1, "lines": lines, "params": params}]


# ---------- Images and PDFs: PaddleOCR ----------

def page_lines(res) -> list[dict]:
    """Turn one PaddleOCR page result into [{text, score, box:[x1,y1,x2,y2]}]."""
    data = res.json.get("res", res.json) if hasattr(res, "json") else res
    texts = data.get("rec_texts", [])
    scores = data.get("rec_scores", [])
    boxes = data.get("rec_boxes", [])
    out = []
    for i, text in enumerate(texts):
        box = [int(v) for v in boxes[i]] if len(boxes) > i else [0, 0, 0, 0]
        out.append({"text": text, "score": float(scores[i]) if i < len(scores) else 0.0, "box": box})
    return out


def group_rows(lines: list[dict]) -> list[list[dict]]:
    """Group boxes that sit on the same visual row, left to right."""
    rows: list[list[dict]] = []
    for ln in sorted(lines, key=lambda l: (l["box"][1] + l["box"][3]) / 2):
        cy = (ln["box"][1] + ln["box"][3]) / 2
        height = max(ln["box"][3] - ln["box"][1], 1)
        for row in rows:
            ry = sum((l["box"][1] + l["box"][3]) / 2 for l in row) / len(row)
            if abs(cy - ry) < height * 0.6:
                row.append(ln)
                break
        else:
            rows.append([ln])
    return [sorted(r, key=lambda l: l["box"][0]) for r in rows]


def candidate_params(rows: list[list[dict]]) -> list[dict]:
    params = []
    for row in rows:
        text = " ".join(l["text"] for l in row)
        m = LABEL_VALUE.match(text)
        if m:
            params.append({"label": m["label"].strip(), "value": m["value"].strip(),
                           "score": round(min(l["score"] for l in row), 3), "source": "ocr"})
    return params


def load_pages(path: Path, dpi: int, upscale: float):
    """Yield (page_no, BGR numpy array, PIL image) at a resolution we choose.

    PaddleOCR renders PDFs at ~144 dpi by default, which is too coarse for small Vietnamese
    tone marks, so we render the pages ourselves.
    """
    import numpy as np
    from PIL import Image, ImageOps

    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(path))
        for i in range(len(pdf)):
            pil = pdf[i].render(scale=dpi / 72).to_pil().convert("RGB")
            yield i + 1, np.array(pil)[:, :, ::-1].copy(), pil
    else:
        pil = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        if upscale != 1:
            pil = pil.resize((round(pil.width * upscale), round(pil.height * upscale)), Image.LANCZOS)
        yield 1, np.array(pil)[:, :, ::-1].copy(), pil


_viet = None


def read_with_ocr(path: Path, args, out_dir: Path) -> list[dict]:
    global _viet
    if args.engine == "viet":
        from app.ocr_engine import VietPaddleOCR

        if _viet is None:
            _viet = VietPaddleOCR(det_model=args.det_model)
    else:
        ocr = get_ocr(args.lang, args.version)

    pages = []
    for page_no, bgr, pil in load_pages(path, args.dpi, args.upscale):
        pil.save(out_dir / f"{path.stem}.page{page_no}.png")  # exactly what the OCR sees
        if args.engine == "viet":
            lines = _viet.read(pil)
        else:
            lines = page_lines(list(ocr.predict(bgr))[0])
        rows = group_rows(lines)
        pages.append({
            "page": page_no,
            "size_px": list(pil.size),
            "lines": [
                f"[{min(l['score'] for l in row):.2f}] " + " | ".join(l["text"] for l in row)
                + ("   <-- low confidence" if min(l["score"] for l in row) < 0.85 else "")
                for row in rows
            ],
            "params": candidate_params(rows),
            "raw": lines,
        })
    return pages


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--engine", choices=["viet", "paddle"], default="viet",
                    help="viet = PaddleOCR finds lines + VietOCR reads them (default); paddle = PaddleOCR alone")
    ap.add_argument("--det-model", default="PP-OCRv5_server_det",
                    help="PaddleOCR detection model for --engine viet (e.g. PP-OCRv6_medium_det)")
    ap.add_argument("--lang", default="vi", help="[paddle engine] PaddleOCR language code (default: vi)")
    ap.add_argument("--version", default=None, help="[paddle engine] e.g. PP-OCRv5 or PP-OCRv6")
    ap.add_argument("--dpi", type=int, default=300, help="render resolution for PDFs (default: 300)")
    ap.add_argument("--upscale", type=float, default=1.0, help="enlarge images by this factor before OCR")
    args = ap.parse_args()

    out_dir = Path(__file__).parent / "spike_out"
    out_dir.mkdir(exist_ok=True)

    for path in args.files:
        if not path.exists():
            print(f"\n!! {path} not found, skipping", file=sys.stderr)
            continue
        ext = path.suffix.lower()
        tag = ""
        if ext == ".docx":
            how, pages = "read directly from Word (no OCR needed)", read_docx(path)
        elif ext == ".doc":
            print(f"\n!! {path.name}: old .doc format, please save it as .docx first", file=sys.stderr)
            continue
        elif ext == ".pdf" or ext in IMAGE_EXT:
            res_tag = f"{args.det_model}" if args.engine == "viet" else f"{args.version or 'auto'}.{args.lang}"
            size_tag = f"dpi{args.dpi}" if ext == ".pdf" else f"x{args.upscale:g}"
            tag = f".{args.engine}.{res_tag}.{size_tag}"
            how = f"OCR engine={args.engine} {res_tag} {size_tag}"
            try:
                pages = read_with_ocr(path, args, out_dir)
            except ModuleNotFoundError as e:
                if e.name == "app.ocr_engine":
                    print(
                        "\n!! Could not find backend\\app\\ocr_engine.py. Copy ocr_engine.py into the "
                        f"app folder:\n   {Path(__file__).resolve().parents[1] / 'app'}",
                        file=sys.stderr,
                    )
                    return 1
                raise
            except Exception as e:  # missing OCR packages get a friendly install message
                if type(e).__name__ == "OCRDependencyError":
                    print(e, file=sys.stderr)
                    return 1
                raise
        else:
            print(f"\n!! {path.name}: unsupported file type {ext or '(none)'}", file=sys.stderr)
            continue

        print(f"\n===== {path.name}  [{how}] =====")
        for pg in pages:
            size = f", rendered {pg['size_px'][0]}x{pg['size_px'][1]} px" if "size_px" in pg else ""
            print(f"--- page {pg['page']}: {len(pg['lines'])} lines{size}")
            for line in pg["lines"]:
                print(line)
            print(f"--- candidate params ({len(pg['params'])})")
            for p in pg["params"]:
                conf = f"   ({p['score']})" if p["score"] is not None else ""
                print(f"  {p['label']}: {p['value']}{conf}")

        (out_dir / f"{path.stem}{tag}.json").write_text(
            json.dumps(pages, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(f"\nSaved results and page images to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
