import io
import os
import sqlite3
from uuid import uuid4

import pytest
from PIL import Image

from backend.history.processing import checked_visual, observed_predict
from backend.storage.private import PrivateStore


def test_private_bucket_consent_and_restart(tmp_path):
    path = tmp_path / "history.sqlite"
    store = PrivateStore(path)
    owner = str(uuid4())
    sid, _ = store.create(owner, None, {}, "test", False, None)
    with pytest.raises(sqlite3.IntegrityError), store.transaction() as db:
        store.put(db, sid, "image", "image/png", {}, b"synthetic")
    recovered = PrivateStore(path)
    with recovered.transaction() as db:
        assert recovered.owned(db, owner, sid)["status"] == "failed"
        assert not db.execute("select 1 from assets").fetchone()
        assert db.execute("pragma secure_delete").fetchone()[0] == 1


def test_quality_bounds_and_geometry():
    buffer = io.BytesIO()
    Image.new("RGB", (6, 8)).save(buffer, format="PNG")
    flag = dict(
        code="blur", severity="warning", bounds=dict(x=0, y=0, width=1, height=1)
    )
    output = buffer.getvalue(), dict(quality=dict(status="warning", flags=[flag]))
    assert checked_visual("quality_overlay", output, (6, 8))[1]["quality"]["flags"] == [
        flag
    ]
    with pytest.raises(ValueError):
        checked_visual("quality_overlay", output, (8, 6))
    flag["bounds"]["x"] = -1
    with pytest.raises(ValueError):
        checked_visual("quality_overlay", output, (6, 8))


@pytest.mark.skipif(
    not os.environ.get("A0_MODEL_DIR"), reason="requires the read-only A0 artifacts"
)
def test_frozen_a0_synthetic_rejection():
    buffer = io.BytesIO()
    Image.new("RGB", (20, 18)).save(buffer, format="PNG")
    events = []
    result = observed_predict(
        buffer.getvalue(),
        dict(image_id="synthetic"),
        lambda *event: events.append(event),
    )
    assert result["decision"] == "INVALID_INPUT" and list(result["agents"]) == ["A0"]
    assert events[:2] == [("A0", "running"), ("A0", "completed")]
    assert all(status == "skipped" for _, status in events[2:])
