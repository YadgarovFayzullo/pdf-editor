import asyncio
import pickle

import pytest

from app.pdf.tasks import task_inspect
from app.pdf.types import EditError, PdfError
from app.workers import PdfWorkers
from tests.fixtures.pdfs import contract_pdf


def test_errors_pickle_with_code():
    e = pickle.loads(pickle.dumps(EditError("no_room", "msg")))
    assert (e.code, str(e)) == ("no_room", "msg")
    p = pickle.loads(pickle.dumps(PdfError("broken")))
    assert p.code == "broken"


def test_workers_process_mode_roundtrip():
    async def go():
        w = PdfWorkers(2)
        try:
            return await w.run("doc-1", task_inspect, contract_pdf(), None, 500)
        finally:
            w.shutdown()

    assert asyncio.run(go()).page_count == 1


def test_workers_propagate_error_code():
    async def go():
        w = PdfWorkers(1)
        try:
            await w.run(None, task_inspect, b"x", None, 500)
        finally:
            w.shutdown()

    with pytest.raises(PdfError) as ei:
        asyncio.run(go())
    assert ei.value.code == "broken"


def test_workers_inline_mode():
    async def go():
        return await PdfWorkers(0).run(None, task_inspect, contract_pdf(), None, 500)

    assert asyncio.run(go()).page_count == 1


def test_same_doc_same_pool():
    w = PdfWorkers(3)
    try:
        assert w._pool_for("x") is w._pool_for("x")
    finally:
        w.shutdown()
