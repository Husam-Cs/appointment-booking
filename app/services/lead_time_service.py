"""Lead-time validation for new bookings (BR-003, approved: 30 minutes)."""
from datetime import datetime, timedelta

MIN_LEAD_TIME = timedelta(minutes=30)


def check_lead_time(start_time: datetime, now: datetime) -> bool:
    """Return True if `start_time` is at least MIN_LEAD_TIME from `now`.

    EP classes: (a) lead_time >= 30min -> True, (b) 0 <= lead_time < 30min -> False,
    (c) lead_time < 0 (start_time in the past) -> False.
    """
    return (start_time - now) >= MIN_LEAD_TIME
