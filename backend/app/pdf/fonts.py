import logging
from pathlib import Path

import pymupdf

from app.pdf.types import EditError

log = logging.getLogger(__name__)

_SERIF, _MONO, _BOLD, _ITALIC = 4, 8, 16, 2


class FontRegistry:
    def __init__(self, fonts_dir: Path):
        self._dir = Path(fonts_dir)
        self._cache: dict[str, pymupdf.Font] = {}

    def fallback(self, flags: int) -> tuple[str, pymupdf.Font]:
        bold, italic = bool(flags & _BOLD), bool(flags & _ITALIC)
        if flags & _MONO:
            family = "NotoSansMono"
            italic = False  # курсива моно в наборе нет
        elif flags & _SERIF:
            family = "NotoSerif"
        else:
            family = "NotoSans"
        style = ("Bold" if bold else "") + ("Italic" if italic else "") or "Regular"
        name = f"{family}-{style}.ttf"
        if name not in self._cache:
            self._cache[name] = pymupdf.Font(fontfile=str(self._dir / name))
        return name, self._cache[name]

    @staticmethod
    def covers(font: pymupdf.Font, text: str) -> bool:
        return all(c.isspace() or font.has_glyph(ord(c)) for c in text)


def _norm(name: str) -> str:
    return "".join(c for c in name.lower() if c.isalnum())


def _winansi(text: str) -> bool:
    try:
        text.encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


def _usable(page: pymupdf.Page, span_font: str, text: str) -> pymupdf.Font | None:
    """Шрифт спана, если им можно набрать text; иначе None.

    Встроенный шрифт берём, только если у него есть настоящий unicode-cmap
    (has_glyph по каждому символу). У subset-шрифта cmap нет: TextWriter молча
    подставил бы встроенный Noto Serif, поэтому такой шрифт не годится.
    Base14 без встраивания ограничен кодировкой WinAnsi, хотя Font("helv")
    в PyMuPDF и содержит кириллицу.
    """
    doc = page.parent
    for entry in page.get_fonts(full=True):
        xref, ext, ftype, basefont = entry[0], entry[1], entry[2], entry[3]
        if _norm(basefont.split("+", 1)[-1]) != _norm(span_font):
            continue
        if ftype == "Type3":
            return None
        if ext in ("", "n/a"):
            break  # не встроен: base14
        try:
            buf = doc.extract_font(xref)[3]
            if not buf:
                return None
            font = pymupdf.Font(fontbuffer=buf)
        except Exception:
            log.debug("cannot load embedded font %s", span_font, exc_info=True)
            return None
        if FontRegistry.covers(font, text):
            return font
        return None
    if not _winansi(text):
        return None
    try:
        return pymupdf.Font(span_font)
    except Exception:
        log.debug("cannot load base14 font %s", span_font, exc_info=True)
        return None


def resolve_font(
    page: pymupdf.Page,
    span_font: str,
    text: str,
    flags: int,
    reg: FontRegistry,
    force_fallback: bool = False,
) -> tuple[pymupdf.Font, bool]:
    if not force_fallback:
        font = _usable(page, span_font, text)
        if font is not None:
            return font, False
    font = reg.fallback(flags)[1]
    if not reg.covers(font, text):
        raise EditError("unsupported_chars")  # иначе в PDF ушли бы пустые квадраты
    return font, True
