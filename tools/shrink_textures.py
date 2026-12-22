"""Convert Rocketbox TGA textures to web-sized PNG/JPG next to the originals.

Usage: python -I shrink_textures.py <Textures dir>
Colour maps -> 1024px JPG (with a PNG copy when they carry alpha); normals -> 1024px JPG.
"""
import sys
from pathlib import Path

from PIL import Image

folder = Path(sys.argv[1])
for tga in folder.glob("*.tga"):
    im = Image.open(tga)
    size = 1024 if im.width >= 1024 else im.width
    im = im.resize((size, size), Image.LANCZOS)
    has_alpha = im.mode == "RGBA" and im.getextrema()[3][0] < 250
    if has_alpha or "opacity" in tga.stem:
        im.save(tga.with_suffix(".png"), optimize=True)
    else:
        im.convert("RGB").save(tga.with_suffix(".jpg"), quality=85, optimize=True)
    print(tga.name, im.mode, "alpha" if has_alpha else "")
