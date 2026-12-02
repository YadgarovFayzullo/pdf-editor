import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Document, Operation, Organization, User


def _doc(db):
    org = Organization(name="o")
    db.add(org)
    db.flush()
    user = User(org_id=org.id, email="a@b.c", password_hash="x", role="admin")
    db.add(user)
    db.flush()
    doc = Document(
        id="d1", owner_id=user.id, filename="a.pdf", page_count=1,
        page_kinds=["text"], original_key="k",
    )
    db.add(doc)
    db.flush()
    return org, doc


def test_defaults(db):
    org, doc = _doc(db)
    assert (org.plan, org.max_file_mb, org.max_pages) == ("office", 50, 500)
    assert doc.revision == 0


def test_operation_seq_unique_per_document(db):
    _, doc = _doc(db)
    db.add(Operation(document_id=doc.id, seq=1, payload={}))
    db.flush()
    db.add(Operation(document_id=doc.id, seq=1, payload={}))
    with pytest.raises(IntegrityError):
        db.flush()


def test_email_lowercased(db):
    org = Organization(name="o")
    db.add(org)
    db.flush()
    assert User(org_id=org.id, email=" A@B.C ", password_hash="x", role="user").email == "a@b.c"
