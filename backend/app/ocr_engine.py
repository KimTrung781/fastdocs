"""Vietnamese-friendly OCR: PaddleOCR finds the text lines, VietOCR reads them.

PaddleOCR's multilingual recognizers drop Vietnamese tone marks. VietOCR is trained on Vietnamese
text lines, so PaddleOCR is used only for detection ("where is the text?") and VietOCR does the
recognition ("what does it say?").
"""
from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path

# torch and paddle can both load the OpenMP runtime on Windows, which aborts with
# "libiomp5md.dll already initialized". This is the usual workaround.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

DEFAULT_DET_MODEL = "PP-OCRv5_server_det"
DEFAULT_VIET_CONFIG = "vgg_transformer"
MAX_LINE_ASPECT = 13.0  # VietOCR squeezes crops wider than ~16:1 and stops after 128 chars: cut long lines
BATCH = 32

PADDLE_HELP = """
PaddleOCR is not installed in this Python environment (it finds the text lines). Install it with:

    python -m pip install paddlepaddle==3.2.0 --extra-index-url https://www.paddlepaddle.org.cn/packages/stable/cpu/
    python -m pip install -r requirements-ocr.txt
"""

VIET_HELP = """
VietOCR is not installed in this Python environment (it reads the text). Install it with:

    python -m pip install torch torchvision --extra-index-url https://download.pytorch.org/whl/cpu
    python -m pip install einops pyyaml requests tqdm gdown
    python -m pip install vietocr --no-deps

--no-deps matters: VietOCR pins old versions of Pillow and other packages that clash with PaddleOCR.
"""


class OCRDependencyError(RuntimeError):
    """A required OCR package is missing; the message says how to install it."""


def default_models_dir() -> Path:
    base = os.environ.get("FASTDOCS_DATA_DIR") or Path(__file__).resolve().parents[2] / "data"
    d = Path(base) / "models" / "vietocr"
    d.mkdir(parents=True, exist_ok=True)
    return d


def bundled_models_dir() -> Path | None:
    """VietOCR files shipped inside the installed app (None when running from the repository)."""
    base = os.environ.get("FASTDOCS_BUNDLED_MODELS")
    return Path(base) / "vietocr" if base else None


def _first_existing(name: str, folders: list[Path]) -> Path | None:
    return next((f / name for f in folders if (f / name).exists()), None)


def _download(url: str, dest: Path) -> None:
    import requests

    print(f"Downloading VietOCR weights (one time): {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")  # a half-finished download never looks like a finished one
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
    tmp.replace(dest)


def paddle_safe_path(path: str) -> str:
    """The same folder, written with plain English letters only: PaddlePaddle on Windows can't open a model otherwise.

    The installed app lives in the person's own user folder, so for someone called "Phương" every scan would fail.
    (On macOS and Linux, and for paths that are already plain, nothing changes.)
    """
    if os.name != "nt" or path.isascii():
        return path
    for way in (_from_here, _short_name):
        try:
            os.makedirs(path, exist_ok=True)  # before the first download there is nothing to compare with
            other = way(path)
            if other.isascii() and os.path.samefile(other, path):
                return other
        except (OSError, ValueError):  # ValueError: it is on another drive, so there is no way from here
            pass
    return path


def _from_here(path: str) -> str:
    """The way from the current folder. That is inside the app too, so the person's name is not part of it."""
    # one folder can have two spellings (C:\Users\RUNNER~1 is C:\Users\runneradmin), so compare what they really are
    return os.path.relpath(os.path.realpath(path), os.path.realpath(os.getcwd()))


def _short_name(path: str) -> str:
    """The old-style name that Windows keeps for most folders, such as C:\\Users\\PHNG~1."""
    import ctypes

    name = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(path, name, len(name)):
        raise ctypes.WinError()
    return name.value


def split_wide(img, max_aspect: float = MAX_LINE_ASPECT):
    """Cut a very wide line crop into pieces at the blank gaps between words."""
    import numpy as np

    w, h = img.size
    max_w = max(int(h * max_aspect), 1)
    if w <= max_w:
        return [img]

    gray = np.asarray(img.convert("L"))
    ink = (gray < gray.mean() - 25).sum(axis=0)  # dark pixels per column (text darker than background)
    blank = ink <= 0
    min_gap = max(3, int(h * 0.15))
    cuts, run_start = [], None
    for x, b in enumerate(list(blank) + [False]):
        if b and run_start is None:
            run_start = x
        elif not b and run_start is not None:
            if x - run_start >= min_gap:
                cuts.append((run_start + x) // 2)
            run_start = None

    pieces, start = [], 0
    while w - start > max_w:
        usable = [c for c in cuts if start + max_w * 0.4 < c <= start + max_w]
        cut = usable[-1] if usable else start + max_w  # hard cut when no gap is found
        pieces.append(img.crop((start, 0, cut, h)))
        start = cut
    pieces.append(img.crop((start, 0, w, h)))
    return pieces


class VietPaddleOCR:
    """read(PIL image) -> [{text, score, box: [x1, y1, x2, y2], rotated}] in reading order."""

    def __init__(self, det_model: str = DEFAULT_DET_MODEL, viet_config: str = DEFAULT_VIET_CONFIG,
                 device: str = "cpu", models_dir: Path | None = None):
        self.det_model_name = det_model
        self.viet_config = viet_config
        self.device = device
        self.models_dir = Path(models_dir) if models_dir else default_models_dir()
        self._det = None
        self._rec = None

    # ----- models (loaded on first use) -----

    @property
    def det(self):
        if self._det is None:
            # before the import: PaddleX reads this setting when it is first loaded
            home = os.environ.get("PADDLE_PDX_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".paddlex")
            os.environ["PADDLE_PDX_CACHE_HOME"] = paddle_safe_path(home)
            try:
                from paddleocr import TextDetection
            except ModuleNotFoundError as e:
                raise OCRDependencyError(PADDLE_HELP) from e
            self._det = TextDetection(model_name=self.det_model_name)
        return self._det

    @property
    def rec(self):
        if self._rec is None:
            try:
                from vietocr.tool.config import Cfg
                from vietocr.tool.predictor import Predictor
            except ModuleNotFoundError as e:
                raise OCRDependencyError(VIET_HELP) from e

            # Files already on disk win: first the person's own folder, then the ones shipped with the app.
            folders = [self.models_dir] + ([b] if (b := bundled_models_dir()) else [])
            cfg_file = _first_existing(f"{self.viet_config}.yml", folders)
            if cfg_file:
                cfg = Cfg.load_config_from_file(str(cfg_file))
            else:
                cfg = Cfg.load_config_from_name(self.viet_config)  # fetched from VietOCR's server
                self.models_dir.mkdir(parents=True, exist_ok=True)  # Cfg.save() will not create the folder itself
                cfg.save(str(self.models_dir / f"{self.viet_config}.yml"))  # keep a copy: later runs work offline

            weights = str(cfg["weights"])
            if weights.startswith("http"):
                name = weights.rsplit("/", 1)[-1]
                local = _first_existing(name, folders)
                if local is None:
                    local = self.models_dir / name
                    _download(weights, local)
                cfg["weights"] = str(local)
            cfg["device"] = self.device
            cfg["cnn"]["pretrained"] = False  # we load full trained weights; skip the ImageNet download
            cfg["predictor"]["beamsearch"] = False
            self._rec = Predictor(cfg)
        return self._rec

    # ----- pipeline -----

    def detect(self, pil):
        det = self.det  # first: without the OCR packages this gives the clear "install the OCR packages" message
        import numpy as np

        bgr = np.asarray(pil.convert("RGB"))[:, :, ::-1].copy()
        res = det.predict(bgr)[0]
        data = res.json.get("res", res.json) if hasattr(res, "json") else res
        polys = data.get("dt_polys", [])
        scores = data.get("dt_scores") or [1.0] * len(polys)
        boxes = []
        for poly, score in zip(polys, scores):
            xs, ys = [p[0] for p in poly], [p[1] for p in poly]
            boxes.append((int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)), float(score)))
        return boxes

    def _recognize(self, images):
        results = []
        for i in range(0, len(images), BATCH):
            texts, probs = self.rec.predict_batch(images[i:i + BATCH], return_prob=True)
            results.extend(zip(texts, [float(p) for p in probs]))
        return results

    def read(self, pil) -> list[dict]:
        pil = pil.convert("RGB")
        lines, jobs = [], []  # jobs: (line_idx, variant_idx, piece_idx, image)
        for x1, y1, x2, y2, _ in self.detect(pil):
            w, h = x2 - x1, y2 - y1
            if w < 6 or h < 6:
                continue
            # Tall boxes are vertical text (e.g. a rotated sidebar label): try both rotations, keep the better read.
            rotated = h > 1.8 * w and h > 40
            text_h = w if rotated else h  # the height of the letters themselves
            pad_along, pad_across = int(text_h * 0.24), int(text_h * 0.12)  # context so tone marks are not clipped
            px, py = (pad_across, pad_along) if rotated else (pad_along, pad_across)
            crop = pil.crop((max(x1 - px, 0), max(y1 - py, 0), min(x2 + px, pil.width), min(y2 + py, pil.height)))
            variants = [crop.rotate(-90, expand=True), crop.rotate(90, expand=True)] if rotated else [crop]
            idx = len(lines)
            lines.append({"box": [x1, y1, x2, y2], "rotated": rotated, "n_variants": len(variants)})
            for v, img in enumerate(variants):
                for k, piece in enumerate(split_wide(img)):
                    jobs.append((idx, v, k, piece))

        recognized = self._recognize([j[3] for j in jobs]) if jobs else []
        reads = defaultdict(list)  # (line, variant) -> [(piece_idx, text, prob)]
        for (idx, v, k, _), (text, prob) in zip(jobs, recognized):
            reads[(idx, v)].append((k, text.strip(), prob))

        out = []
        for idx, line in enumerate(lines):
            best = None
            for v in range(line["n_variants"]):
                pieces = sorted(reads[(idx, v)])
                text = " ".join(t for _, t, _ in pieces if t)
                score = min((p for _, _, p in pieces), default=0.0)  # weakest piece decides
                if text and (best is None or score > best[1]):
                    best = (text, score)
            if best:
                out.append({"text": best[0], "score": float(best[1]), "box": line["box"], "rotated": line["rotated"]})
        out.sort(key=lambda l: (l["box"][1], l["box"][0]))
        return out
