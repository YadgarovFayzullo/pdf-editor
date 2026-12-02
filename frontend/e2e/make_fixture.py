"""Сохраняет contract.pdf генератором из backend/tests/fixtures (Task 2)."""
import sys
from pathlib import Path

backend = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(backend))
from tests.fixtures.pdfs import contract_pdf  # noqa: E402

out = Path(__file__).resolve().parent / "fixtures" / "contract.pdf"
out.write_bytes(contract_pdf())
