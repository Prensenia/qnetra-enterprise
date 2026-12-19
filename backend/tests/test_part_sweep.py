"""P07-F01: stale .part upload temp files are swept at startup."""

import os
import time


def test_sweep_removes_old_part_files_only(tmp_path, monkeypatch):
    from app import db

    monkeypatch.setattr(db, "EVIDENCE_DIR", tmp_path)
    old = tmp_path / ".oldhash.abc.part"
    fresh = tmp_path / ".freshhash.def.part"
    kept = tmp_path / "normalblob"
    old.write_bytes(b"old")
    fresh.write_bytes(b"fresh")
    kept.write_bytes(b"kept")
    old_time = time.time() - 7200
    os.utime(old, (old_time, old_time))
    removed = db.sweep_stale_parts(max_age_seconds=3600)
    assert removed == 1
    assert not old.exists()
    assert fresh.exists()
    assert kept.exists()
