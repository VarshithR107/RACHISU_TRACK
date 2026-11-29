"""Contact sheet: python sheet.py <dir> <out.png> [cols] [pattern]  (viewport shots, labelled)."""
import sys, os, json, re
from PIL import Image, ImageDraw, ImageFont
d, out = sys.argv[1], sys.argv[2]
cols = int(sys.argv[3]) if len(sys.argv) > 3 else 3
pat = re.compile(sys.argv[4]) if len(sys.argv) > 4 else None
files = sorted(f for f in os.listdir(d) if f.endswith('.png') and '-long' not in f and (not pat or pat.search(f)))
W, H, LH = 720, 450, 34
rows = (len(files) + cols - 1) // cols
sheet = Image.new('RGB', (cols * W, rows * (H + LH)), 'white')
try: font = ImageFont.truetype('arial.ttf', 22)
except Exception: font = ImageFont.load_default()
draw = ImageDraw.Draw(sheet)
for i, f in enumerate(files):
    im = Image.open(os.path.join(d, f)).convert('RGB').resize((W, H))
    x, y = (i % cols) * W, (i // cols) * (H + LH)
    sheet.paste(im, (x, y + LH))
    draw.rectangle([x, y, x + W, y + LH], fill='black')
    draw.text((x + 8, y + 5), f[:-4], fill='white', font=font)
sheet.save(out)
print(out, len(files))
