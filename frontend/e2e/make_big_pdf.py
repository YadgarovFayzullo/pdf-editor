"""Пишет в argv[1] PDF больше argv[2] МБ: страница текста + картинка из случайного шума
(шум не сжимается, поэтому размер файла ≈ размеру картинки)."""
import math
import os
import sys

import pymupdf

out, mb = sys.argv[1], float(sys.argv[2])
side = math.ceil(math.sqrt(mb * 1024 * 1024 / 3)) + 16
doc = pymupdf.open()
page = doc.new_page()
page.insert_text((72, 72), "Large upload check", fontname="helv", fontsize=12)
pix = pymupdf.Pixmap(pymupdf.csRGB, side, side, os.urandom(side * side * 3), False)
page.insert_image(pymupdf.Rect(72, 100, 540, 568), pixmap=pix)
doc.save(out)
print(os.path.getsize(out))
