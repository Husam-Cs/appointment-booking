"""Future dates for tests: a Monday at least 7 days ahead, so bookings never fall in the past."""
from datetime import date, timedelta

_today = date.today()
_BASE = _today + timedelta(days=14 - _today.weekday())


def day(offset: int) -> str:
    """offset 0 = that Monday, 1 = Tuesday, ..."""
    return (_BASE + timedelta(days=offset)).isoformat()
