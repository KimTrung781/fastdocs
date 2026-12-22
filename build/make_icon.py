"""Generate the app icon (build/icon.png and build/icon.ico). Run: python build/make_icon.py (needs Pillow)."""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent
S = 4096  # draw large, then shrink for smooth edges
U = S / 1024


def scaled(*pts):
    return [(x * U, y * U) for x, y in pts]


img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((0, 0, S - 1, S - 1), radius=int(230 * U), fill="#17541F")

# a page with a folded corner
d.polygon(scaled((270, 190), (590, 190), (754, 354), (754, 834), (270, 834)), fill="#FFFFFF")
d.polygon(scaled((590, 190), (590, 354), (754, 354)), fill="#BFD9C3")
# text lines
for y, right in ((470, 684), (570, 684), (670, 560)):
    d.rounded_rectangle((340 * U, y * U, right * U, (y + 44) * U), radius=int(22 * U), fill="#17541F")

full = img.resize((1024, 1024), Image.LANCZOS)
full.save(OUT / "icon.png")
full.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
full.resize((64, 64), Image.LANCZOS).save(OUT.parent / "frontend" / "public" / "favicon.png")
print("icon written")
