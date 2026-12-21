from weatherlog.store import Reading, add, connect, latest


def test_latest_reading() -> None:
    db = connect(":memory:")
    add(db, Reading("garden", "2026-01-01T10:00", 3.5))
    add(db, Reading("garden", "2026-01-01T11:00", 4.0))
    assert latest(db, "garden") == Reading("garden", "2026-01-01T11:00", 4.0)
    assert latest(db, "roof") is None
