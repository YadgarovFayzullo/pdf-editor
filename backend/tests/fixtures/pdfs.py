"""Генераторы тестовых PDF. Каждая функция возвращает bytes."""
from pathlib import Path

import pymupdf

FONTS = Path(__file__).resolve().parents[2] / "fonts"


def _font(name: str) -> str:
    return str(FONTS / f"{name}.ttf")


def _png_logo() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pix.set_rect(pix.irect, (200, 30, 30))
    return pix.tobytes("png")


def contract_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname="NSB", fontfile=_font("NotoSerif-Bold"))
    page.insert_font(fontname="NSR", fontfile=_font("NotoSerif-Regular"))
    page.insert_text((72, 100), "Договор № 15", fontname="NSB", fontsize=14)
    page.insert_text((200, 100), "от 01.03.2026", fontname="NSR", fontsize=14)
    page.insert_text((72, 130), "Toshkent shahri", fontname="NSR", fontsize=14)
    doc.subset_fonts()
    return doc.tobytes()


def table_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname="NSR", fontfile=_font("NotoSans-Regular"))
    page.insert_image(pymupdf.Rect(72, 80, 112, 120), stream=_png_logo())
    page.draw_rect(pymupdf.Rect(120, 80, 320, 120), color=(0, 0, 0), width=1)
    page.draw_line((220, 80), (220, 120), color=(0, 0, 0), width=1)
    page.insert_text((130, 105), "Сумма: 1 000 000", fontname="NSR", fontsize=12)
    return doc.tobytes()


def base14_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Hello", fontname="helv", fontsize=14)
    return doc.tobytes()


def rotated_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((300, 400), "Vertical", fontname="helv", fontsize=14, rotate=90)
    return doc.tobytes()


def ocr_scan_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 100, 140), False)
    pix.set_rect(pix.irect, (235, 235, 235))
    page.insert_image(page.rect, stream=pix.tobytes("png"))
    page.insert_font(fontname="NSR", fontfile=_font("NotoSans-Regular"))
    page.insert_text((72, 100), "Скан", fontname="NSR", fontsize=14, render_mode=3)
    return doc.tobytes()


def encrypted_pdf(password: str = "1234") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Secret", fontname="helv", fontsize=14)
    return doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw=password, user_pw=password
    )


def empty_pdf() -> bytes:
    doc = pymupdf.open()
    doc.new_page()
    return doc.tobytes()
