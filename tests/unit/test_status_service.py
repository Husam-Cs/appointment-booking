"""White-box tests for the BR-008 state machine: every valid transition is a
statement-coverage hit; every guard (invalid transition, incl. the removed
auto-confirm path) is a branch-coverage hit."""
import pytest

from app.services.status_service import Status, transition_status

VALID_TRANSITIONS = [
    (Status.PENDING, Status.CONFIRMED),
    (Status.PENDING, Status.CANCELLED),
    (Status.CONFIRMED, Status.COMPLETED),
    (Status.CONFIRMED, Status.CANCELLED),
    (Status.CONFIRMED, Status.NO_SHOW),
]

INVALID_TRANSITIONS = [
    (Status.COMPLETED, Status.PENDING),
    (Status.PENDING, Status.COMPLETED),  # no skipping confirmation
    (Status.CANCELLED, Status.CONFIRMED),
    (Status.NO_SHOW, Status.COMPLETED),
    (Status.CONFIRMED, Status.PENDING),  # no un-confirming
]


@pytest.mark.parametrize("current,new", VALID_TRANSITIONS)
def test_valid_transitions_succeed(current, new):
    assert transition_status(current, new) == new


@pytest.mark.parametrize("current,new", INVALID_TRANSITIONS)
def test_invalid_transitions_raise(current, new):
    with pytest.raises(ValueError):
        transition_status(current, new)
