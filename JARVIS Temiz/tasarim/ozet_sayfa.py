"""tasarim_ornekleri klasorundeki goruntulerden etiketli ozet sayfa (00_hepsi_bir_arada.png) uretir."""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "tasarim_ornekleri"
files = sorted(p for p in OUT.glob("[0-9][0-9]_*.png") if not p.name.startswith("00_"))
TW = 560
font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 20)
small = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 15)
cols = 4
cells = []
for p in files:
    im = Image.open(p).convert("RGB")
    th = im.resize((TW, int(im.height * TW / im.width)), Image.LANCZOS)
    cells.append((p.stem, im.size, th))
rows = (len(cells) + cols - 1) // cols
cellh = max(c[2].height for c in cells) + 56
sheet = Image.new("RGB", (cols * (TW + 24) + 24, rows * cellh + 90), (2, 6, 8))
d = ImageDraw.Draw(sheet)
d.text((24, 22), "JARVIS arayüzü: bütün sayfalar (şu anki hali)", font=ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 30),
       fill=(93, 221, 239))
for i, (name, size, th) in enumerate(cells):
    x = 24 + (i % cols) * (TW + 24)
    y = 90 + (i // cols) * cellh
    d.text((x, y), name.replace("_", " ", 1), font=font, fill=(233, 246, 249))
    d.text((x, y + 26), f"{size[0]}×{size[1]} px", font=small, fill=(111, 141, 153))
    sheet.paste(th, (x, y + 52))
    d.rectangle((x - 1, y + 51, x + TW, y + 52 + th.height), outline=(20, 55, 67))
sheet.save(OUT / "00_hepsi_bir_arada.png")
print("tamam", len(cells), sheet.size)
