"""Render resources/icon.svg to PNG sizes and build app.ico."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtCore import Qt
from PIL import Image

app = QApplication([])
res = ROOT / "wingetmate" / "resources"
svg = (res / "icon.svg").read_bytes()
renderer = QSvgRenderer(svg)

sizes = [256, 128, 64, 48, 32, 16]
png_paths = []
for s in sizes:
    img = QImage(s, s, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(p)
    p.end()
    out = res / f"icon_{s}.png"
    img.save(str(out))
    png_paths.append(out)

imgs = [Image.open(p).convert("RGBA") for p in png_paths if p.stem.split("_")[1] in ("256", "128", "64", "48", "32", "16")]
imgs[0].save(res / "app.ico", sizes=[(s, s) for s in sizes], append_images=imgs[1:])
print("icon written:", res / "app.ico")
