"""把 design/screenshots/ 下的 PNG 压成 256 色，控制仓库体积。用法：python3 design/build/shrink.py"""
from pathlib import Path

from PIL import Image

for f in sorted((Path(__file__).parent.parent / "screenshots").glob("*.png")):
    im = Image.open(f)
    if im.mode != "P":
        im.convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(f, optimize=True)
