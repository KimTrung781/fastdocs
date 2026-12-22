"""Download the OCR models into the bundle and prove they work with no internet.

Run by build_windows.py with the bundled Python:

    python prefetch_models.py <models folder>              download, then read a test image
    python prefetch_models.py <models folder> --offline    read the test image with the network blocked,
                                                           loading only from the bundle

If this passes, the installed app needs no internet, ever.
"""
from __future__ import annotations

import os
import socket
import sys
import tempfile
from pathlib import Path

TEXT = "Số hợp đồng: 01/2026"
FONTS = [
    os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "segoeui.ttf"),
    os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arial.ttf"),
    "/System/Library/Fonts/Supplemental/Arial.ttf",  # macOS
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def make_test_image(text: str = TEXT):
    """A white image with the text in a font that has Vietnamese letters."""
    from PIL import Image, ImageDraw, ImageFont

    font = next((ImageFont.truetype(f, 44) for f in FONTS if os.path.exists(f)), None)
    if font is None:
        raise SystemExit("No font with Vietnamese letters was found for the self-test image.")
    img = Image.new("RGB", (900, 130), "white")
    ImageDraw.Draw(img).text((30, 35), text, fill="black", font=font)
    return img


def block_network() -> None:
    """Make any connection to a non-local address fail, so a hidden download cannot go unnoticed."""
    local = {"127.0.0.1", "::1", "localhost"}
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def check(address):
        host = address[0] if isinstance(address, tuple) else str(address)
        if host not in local:
            raise OSError(f"network is blocked for this check (something tried to reach {host})")

    def connect(self, address, *a, **k):
        check(address)
        return real_connect(self, address, *a, **k)

    def connect_ex(self, address, *a, **k):
        check(address)
        return real_connect_ex(self, address, *a, **k)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex


def main() -> int:
    models = Path(sys.argv[1]).resolve()
    offline = "--offline" in sys.argv
    models.mkdir(parents=True, exist_ok=True)
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(models / "paddlex")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

    if offline:
        os.environ.update(FASTDOCS_BUNDLED_MODELS=str(models), PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True", HF_HUB_OFFLINE="1")
        block_network()
        own_dir = Path(tempfile.mkdtemp())  # empty: everything must come from the bundle
    else:
        os.environ.pop("FASTDOCS_BUNDLED_MODELS", None)
        own_dir = models / "vietocr"  # downloads land here

    from app.ocr_engine import VietPaddleOCR

    engine = VietPaddleOCR(models_dir=own_dir)
    lines = engine.read(make_test_image())
    text = " ".join(l["text"] for l in lines)
    print(f"{'offline' if offline else 'online'} self-test read: {text!r}")
    if "2026" not in text:
        print("SELF-TEST FAILED: the OCR did not read the test image correctly.", file=sys.stderr)
        return 1
    if not any(ch in text for ch in "ốợồ"):
        print("note: the Vietnamese tone marks were not all recognised; check the line above.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
