import pytest

from app.pdf import tasks
from app.pdf.edit import apply_span_edit
from app.pdf.inspect import open_pdf
from app.pdf.layout import page_layout
from app.pdf.replay import WorkingDocs
from app.pdf.types import EditError, SpanEdit
from tests.fixtures.pdfs import contract_pdf


def _span(text):
    doc = open_pdf(contract_pdf())
    return next(s for s in page_layout(doc, 0).spans if text in s.text)


def _op(old, new):
    return SpanEdit.from_span(0, _span(old), new).to_dict()


@pytest.fixture
def pdf_path(tmp_path):
    p = tmp_path / "orig.pdf"
    p.write_bytes(contract_pdf())
    return p


def make_ops():
    return [
        (1, _op("15", "16")),
        (2, _op("Toshkent", "Samarqand")),
        (3, _op("01.03", "02.04")),
    ]


def texts(doc):
    return [p.get_text() for p in doc]


def test_replay_incremental_equals_full(pdf_path):
    ops = make_ops()
    w = WorkingDocs()
    w.get("d", pdf_path, ops[:2])
    inc = texts(w.get("d", pdf_path, ops[:3]))
    full = texts(WorkingDocs().get("d", pdf_path, ops[:3]))
    assert inc == full
    assert "02.04" in inc[0]


def test_replay_undo_rebuilds(pdf_path):
    ops = make_ops()
    w = WorkingDocs()
    w.get("d", pdf_path, ops[:3])
    undone = texts(w.get("d", pdf_path, ops[:1]))
    assert undone == texts(WorkingDocs().get("d", pdf_path, ops[:1]))
    assert "Toshkent" in undone[0] and "Samarqand" not in undone[0]


def test_checkpoint_rebuild_after_undo(pdf_path):
    # 25 операций: откат до 22 идёт из чекпойнта на 20, результат тот же, что с нуля
    ops = [
        (i, _op("Toshkent", "Samarqand" if i % 2 else "Toshkent")) for i in range(1, 26)
    ]
    w = WorkingDocs()
    w.get("d", pdf_path, ops)
    assert 20 in w._entries["d"].checkpoints
    again = texts(w.get("d", pdf_path, ops[:22]))
    assert again == texts(WorkingDocs().get("d", pdf_path, ops[:22]))


def test_lru_evicts_oldest(pdf_path):
    w = WorkingDocs(max_docs=2)
    for name in ("a", "b", "c"):
        w.get(name, pdf_path, [])
    assert list(w._entries) == ["b", "c"]


def test_failed_apply_does_not_advance_cache(pdf_path):
    ops = make_ops()[:1]
    before = tasks.task_layout("fa", str(pdf_path), ops, 0)
    bad = _op("Toshkent", "Очень длинная строка " * 10)
    with pytest.raises(EditError) as ei:
        tasks.task_apply("fa", str(pdf_path), ops, bad)
    assert ei.value.code == "no_room"
    assert tasks.task_layout("fa", str(pdf_path), ops, 0) == before


def test_unexpected_exception_in_apply_drops_cache(pdf_path, monkeypatch):
    ops = make_ops()[:1]
    before = tasks.task_layout("ue", str(pdf_path), ops, 0)
    real = apply_span_edit

    def mutate_then_raise(doc, edit, reg):
        real(doc, edit, reg)
        raise RuntimeError("boom")

    monkeypatch.setattr("app.pdf.replay.apply_span_edit", mutate_then_raise)
    with pytest.raises(RuntimeError):
        tasks.task_apply("ue", str(pdf_path), ops, _op("Toshkent", "Samarqand"))
    monkeypatch.undo()
    assert tasks.task_layout("ue", str(pdf_path), ops, 0) == before


def test_apply_success_advances_cache(pdf_path):
    ops = make_ops()
    tasks.task_apply("ok", str(pdf_path), ops[:1], ops[1][1])
    # кэш уже содержит вторую операцию: get по двум ops не пересобирает документ
    w = tasks._docs
    doc = w._entries["ok"].doc
    assert w.get("ok", pdf_path, ops[:2]) is doc


def test_only_latest_two_checkpoints_kept(pdf_path, monkeypatch):
    monkeypatch.setattr("app.pdf.replay.CHECKPOINT_EVERY", 2)
    ops = [(i, _op("Toshkent", "Samarqand" if i % 2 else "Toshkent")) for i in range(1, 10)]
    w = WorkingDocs()
    w.get("d", pdf_path, ops)
    assert sorted(w._entries["d"].checkpoints) == [6, 8]
    assert texts(w.get("d", pdf_path, ops[:7])) == texts(WorkingDocs().get("d", pdf_path, ops[:7]))
