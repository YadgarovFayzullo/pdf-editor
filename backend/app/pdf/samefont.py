"""Путь «тот же шрифт»: новый текст пишется кодами глифов уже встроенного шрифта.

Урезанные (subset) встроенные шрифты почти никогда не несут unicode-cmap, и
pymupdf.Font рисовать ими не может. Зато у них есть /ToUnicode: разворачиваем
его в карту unicode → код и пишем коды прямо в контент страницы ресурсом
шрифта, который у страницы уже есть. Новый шрифт в файл не добавляется.

Подвох subset-шрифтов: ToUnicode часто остаётся от полного шрифта, а контуры
неиспользованных глифов выброшены. Поэтому каждый выбранный код проверяется
по программе шрифта через MuPDF (у глифа должен быть контур), иначе вместо
буквы была бы пустота.
"""
import logging
import re
from dataclasses import dataclass

import pymupdf
from pymupdf import mupdf

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SameFontPlan:
    resource: str  # имя ресурса шрифта на странице, без «/»
    xref: int
    code_bytes: int  # 2 — Type0/Identity-H, 1 — простой шрифт
    codes: tuple[int, ...]
    width: float  # ширина строки в долях кегля (умножить на size → pt)

    def hex(self) -> str:
        return "".join(f"{c:0{2 * self.code_bytes}x}" for c in self.codes)


def _norm(name: str) -> str:
    return "".join(c for c in name.lower() if c.isalnum())


_HEX = r"<([0-9A-Fa-f\s]*)>"
_BFCHAR = re.compile(r"beginbfchar(.*?)endbfchar", re.S)
_BFRANGE = re.compile(r"beginbfrange(.*?)endbfrange", re.S)
_PAIR = re.compile(_HEX + r"\s*" + _HEX)
_RANGE = re.compile(_HEX + r"\s*" + _HEX + r"\s*(?:" + _HEX + r"|\[(.*?)\])", re.S)


def _hexval(s: str) -> str:
    return re.sub(r"\s", "", s)


def _ucs(hexstr: str) -> str | None:
    """Строка назначения ToUnicode → один символ, иначе None (лигатуры и пр.)."""
    h = _hexval(hexstr)
    if not h or len(h) % 4:
        return None
    try:
        s = bytes.fromhex(h).decode("utf-16-be")
    except (ValueError, UnicodeDecodeError):
        return None
    return s if len(s) == 1 else None


def parse_tounicode(cmap: str) -> tuple[dict[str, list[int]], int]:
    """ToUnicode CMap → (unicode → коды в порядке появления, длина кода в байтах)."""
    rev: dict[str, list[int]] = {}
    nbytes = 0

    def add(src_hex: str, code: int, ch: str | None) -> None:
        nonlocal nbytes
        nbytes = max(nbytes, len(src_hex) // 2)
        if ch is not None:
            rev.setdefault(ch, []).append(code)

    for block in _BFCHAR.findall(cmap):
        for src, dst in _PAIR.findall(block):
            src = _hexval(src)
            if src:
                add(src, int(src, 16), _ucs(dst))
    for block in _BFRANGE.findall(cmap):
        for lo, hi, dst, arr in _RANGE.findall(block):
            lo, hi = _hexval(lo), _hexval(hi)
            if not lo or not hi:
                continue
            a, b = int(lo, 16), int(hi, 16)
            if b < a or b - a > 0xFFFF:
                continue
            if arr:
                dsts = [_hexval(x) for x in re.findall(_HEX, arr)]
                for i, code in enumerate(range(a, b + 1)):
                    if i < len(dsts):
                        add(lo, code, _ucs(dsts[i]))
            else:
                d = _hexval(dst)
                if not d or len(d) % 4:
                    continue
                base = int(d, 16)
                for i, code in enumerate(range(a, b + 1)):
                    v = base + i
                    add(lo, code, _ucs(f"{v:0{len(d)}x}"))
    return rev, nbytes


class _FontDesc:
    """Шрифт ресурса, загруженный MuPDF так же, как при отрисовке страницы."""

    def __init__(self, doc: pymupdf.Document, xref: int):
        pdf = mupdf.pdf_specifics(doc.this)
        obj = mupdf.pdf_load_object(pdf, xref)
        self._desc = mupdf.ll_pdf_load_font(pdf.m_internal, mupdf.PdfObj().m_internal, obj.m_internal)
        self._font = mupdf.FzFont(mupdf.ll_fz_keep_font(self._desc.font))

    def close(self) -> None:
        if self._desc is not None:
            mupdf.ll_pdf_drop_font(self._desc)
            self._desc = None

    def has_outline(self, cid: int) -> bool:
        gid = mupdf.ll_pdf_font_cid_to_gid(self._desc, cid)
        r = mupdf.fz_bound_glyph(self._font, gid, mupdf.FzMatrix())
        return r.x1 - r.x0 > 1e-3 and r.y1 - r.y0 > 1e-3

    def advance(self, cid: int) -> float:
        """Ширина из /W (Type0) или /Widths+/FirstChar (простой) в долях кегля."""
        return mupdf.ll_pdf_lookup_hmtx(self._desc, cid).w / 1000.0


def _page_font(page: pymupdf.Page, span_font: str) -> list[tuple[int, str, str]]:
    """Ресурсы шрифта самой страницы (не Form XObject) с именем span_font."""
    out = []
    for xref, _ext, ftype, basefont, name, encoding, referencer in page.get_fonts(full=True):
        if referencer != 0 or ftype == "Type3":
            continue
        if _norm(basefont.split("+", 1)[-1]) != _norm(span_font):
            continue
        if ftype == "Type0" and encoding != "Identity-H":
            continue
        out.append((xref, name, ftype))
    return out


def _plan_for(doc: pymupdf.Document, xref: int, name: str, ftype: str, text: str) -> SameFontPlan | None:
    kind, ref = doc.xref_get_key(xref, "ToUnicode")
    if kind != "xref":
        return None
    try:
        cmap = doc.xref_stream(int(ref.split()[0])).decode("latin-1")
    except Exception:
        log.debug("cannot read ToUnicode of font %s", xref, exc_info=True)
        return None
    rev, nbytes = parse_tounicode(cmap)
    code_bytes = 2 if ftype == "Type0" else 1
    if nbytes and nbytes != code_bytes:
        return None
    try:
        desc = _FontDesc(doc, xref)
    except Exception:
        log.debug("cannot load font %s", xref, exc_info=True)
        return None
    try:
        codes: list[int] = []
        width = 0.0
        chosen: dict[str, int] = {}
        for ch in text:
            if ch not in chosen:
                ok = [c for c in rev.get(ch, []) if c < 256**code_bytes]
                if not ch.isspace():
                    ok = [c for c in ok if desc.has_outline(c)]
                if not ok:
                    return None
                chosen[ch] = ok[0]
            code = chosen[ch]
            codes.append(code)
            width += desc.advance(code)
        return SameFontPlan(name, xref, code_bytes, tuple(codes), width)
    finally:
        desc.close()


def plan_same_font(page: pymupdf.Page, span_font: str, text: str) -> SameFontPlan | None:
    """План набора text шрифтом span_font, уже лежащим в ресурсах страницы, или None."""
    for xref, name, ftype in _page_font(page, span_font):
        plan = _plan_for(page.parent, xref, name, ftype, text)
        if plan is not None:
            return plan
    return None


def page_box(doc: pymupdf.Document, xref: int, key: str) -> list[float] | None:
    """Наследуемый /MediaBox или /CropBox страницы в координатах PDF."""
    seen = set()
    while xref and xref not in seen:
        seen.add(xref)
        kind, val = doc.xref_get_key(xref, key)
        if kind == "array":
            nums = [float(v) for v in val.strip("[]").split()]
            if len(nums) == 4:
                x0, y0, x1, y1 = nums
                return [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]
        kind, val = doc.xref_get_key(xref, "Parent")
        xref = int(val.split()[0]) if kind == "xref" else 0
    return None


def to_pdf_point(page: pymupdf.Page, point: tuple[float, float]) -> tuple[float, float]:
    """Точка get_text (неповёрнутая страница, начало — левый верх CropBox) → PDF.

    page.transformation_matrix на страницах с /Rotate ошибается (теряет сдвиг
    CropBox), поэтому считаем от самих /MediaBox и /CropBox.
    """
    doc = page.parent
    media = page_box(doc, page.xref, "MediaBox") or [0.0, 0.0, 612.0, 792.0]
    crop = page_box(doc, page.xref, "CropBox") or media
    x0 = max(crop[0], media[0])
    y1 = min(crop[3], media[3])
    return point[0] + x0, y1 - point[1]


def _ensure_resource(page: pymupdf.Page, plan: SameFontPlan) -> str:
    """Имя ресурса шрифта, по которому плановый xref доступен со страницы.

    apply_redactions пересобирает /Resources и выбрасывает шрифт, если
    удалённый фрагмент был его единственным пользователем.
    """
    doc = page.parent
    fonts = {e[4]: e[0] for e in page.get_fonts(full=True) if e[6] == 0}
    name = plan.resource
    if fonts.get(name) == plan.xref:
        return name
    i = 0
    while name in fonts:
        i += 1
        name = f"{plan.resource}e{i}"
    # xref_set_key не ходит по пути через косвенные объекты — разворачиваем сами
    holder, prefix = page.xref, "Resources/"
    kind, val = doc.xref_get_key(holder, "Resources")
    if kind == "xref":
        holder, prefix = int(val.split()[0]), ""
    kind, val = doc.xref_get_key(holder, prefix + "Font")
    if kind == "xref":
        holder, path = int(val.split()[0]), name
    else:
        path = f"{prefix}Font/{name}"
    doc.xref_set_key(holder, path, f"{plan.xref} 0 R")
    return name


def isolate_contents(page: pymupdf.Page) -> None:
    """Наш текст начинается с исходного состояния графики.

    Вызывается после apply_redactions: фильтр MuPDF при редакции переписывает
    весь контент страницы, заворачивая каждую отрисовку в собственную пару
    q/Q, поэтому незакрытые cm/gs/цвет исходного файла дальше не протекают
    (это проверяют тесты test_graphics_state_does_not_leak). Здесь остаётся
    выровнять баланс q/Q на случай лишних «Q».
    """
    page.wrap_contents()


def _set_contents(page: pymupdf.Page, xrefs: list[int]) -> None:
    page.parent.xref_set_key(page.xref, "Contents", "[" + " ".join(f"{x} 0 R" for x in xrefs) + "]")


def _num(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".") or "0"


def write_same_font(
    page: pymupdf.Page,
    plan: SameFontPlan,
    origin: tuple[float, float],
    size: float,
    color: int,
    scale: float,
) -> None:
    """Дописывает в конец контента страницы текст кодами плана."""
    if not plan.codes:
        return
    doc = page.parent
    name = _ensure_resource(page, plan)
    isolate_contents(page)
    x, y = to_pdf_point(page, origin)
    r, g, b = ((color >> 16) & 255) / 255, ((color >> 8) & 255) / 255, (color & 255) / 255
    ops = (
        f"q BT 0 Tr 0 Tc 0 Tw 0 Ts 0 TL /{name} {_num(size)} Tf {_num(scale * 100)} Tz "
        f"{_num(r)} {_num(g)} {_num(b)} rg 1 0 0 1 {_num(x)} {_num(y)} Tm "
        f"<{plan.hex()}> Tj ET Q"
    )
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, ops.encode("ascii"))
    _set_contents(page, [*page.get_contents(), xref])
