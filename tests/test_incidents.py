

def test_incident_resolved_at_ninety_percent():
    from datetime import datetime, timedelta
    from pipeline.incidents import resolved_time
    t0 = datetime(2026, 5, 1, 10)
    times = [t0 + timedelta(hours=h) for h in range(1, 10)]          # 9 of 10 resolved
    assert resolved_time(10, times + [None]) == times[8]             # the 9th reaches 90 per cent
    assert resolved_time(10, times[:8] + [None, None]) is None       # 8 of 10 is not enough
    assert resolved_time(3, times[:2] + [None]) is None              # below ten, all are needed
    assert resolved_time(3, times[:3]) == times[2]
