from datetime import datetime, timedelta, timezone

from app.api.documents import get_owned_document
from app.models import Document, User


def test_last_opened_write_throttled(db, org):
    u = User(org_id=org.id, email="u@t.uz", password_hash="x")
    db.add(u)
    db.commit()
    fresh = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.add(Document(id="d", owner_id=u.id, filename="d.pdf", page_count=1, page_kinds=["text"],
                    original_key="k", last_opened_at=fresh))
    db.commit()
    get_owned_document("d", u, db)
    stored = db.get(Document, "d").last_opened_at.replace(tzinfo=timezone.utc)
    assert stored == fresh  # свежая метка не перезаписана

    db.get(Document, "d").last_opened_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    db.commit()
    get_owned_document("d", u, db)
    stored = db.get(Document, "d").last_opened_at.replace(tzinfo=timezone.utc)
    assert datetime.now(timezone.utc) - stored < timedelta(minutes=1)
