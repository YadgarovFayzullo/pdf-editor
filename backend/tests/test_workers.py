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


def test_crashed_worker_raises_worker_failed_and_pool_recovers():
    from app.workers import WorkerUnavailable
    from tests.worker_tasks import task_crash, task_pid

    async def go():
        w = PdfWorkers(1, timeout=30)
        try:
            with pytest.raises(WorkerUnavailable) as ei:
                await w.run("doc", task_crash)
            assert ei.value.code == "worker_failed"
            return await w.run("doc", task_pid)  # тот же пул снова работает
        finally:
            w.shutdown()

    assert isinstance(asyncio.run(go()), int)


def test_task_timeout_kills_and_recycles_pool():
    from app.workers import WorkerUnavailable
    from tests.worker_tasks import task_pid, task_sleep

    async def go():
        w = PdfWorkers(1, timeout=0.5)
        try:
            pid_before = await w.run("doc", task_pid)
            old_pool = w._pool_for("doc")
            with pytest.raises(WorkerUnavailable) as ei:
                await w.run("doc", task_sleep, 30)
            assert ei.value.code == "timeout"
            assert w._pool_for("doc") is not old_pool
            pid_after = await w.run("doc", task_pid)
            return pid_before, pid_after
        finally:
            w.shutdown()

    before, after = asyncio.run(go())
    assert before != after


def test_worker_unavailable_maps_to_503(app, user_client, monkeypatch):
    from app.workers import WorkerUnavailable

    async def broken(*a, **kw):
        raise WorkerUnavailable("worker_failed")

    monkeypatch.setattr(app.state.workers, "run", broken)
    r = user_client.post(
        "/documents", files={"file": ("c.pdf", contract_pdf(), "application/pdf")}
    )
    assert r.status_code == 503 and r.json() == {"detail": {"code": "worker_failed"}}
