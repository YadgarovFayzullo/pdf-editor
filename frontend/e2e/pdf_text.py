"""Печатает текст PDF-файла (для сквозного теста)."""
import sys

import pymupdf

doc = pymupdf.open(sys.argv[1])
print("\n".join(page.get_text() for page in doc))
