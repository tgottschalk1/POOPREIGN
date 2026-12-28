"""Puts several preview sheets under each other: contact.py out.jpg a.png b.png ..."""
import sys
from PIL import Image
I = [Image.open(p).convert("RGB") for p in sys.argv[2:]]; w = 1600; I = [i.resize((w, i.height * w // i.width), Image.LANCZOS) for i in I]
o = Image.new("RGB", (w, sum(i.height for i in I))); y = 0
for i in I: o.paste(i, (0, y)); y += i.height
o.save(sys.argv[1], quality=92)
