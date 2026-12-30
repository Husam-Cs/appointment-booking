"""One Pytest test per report table row; the test id is the Test Case ID."""
import json
import os

import pytest

from tests.report_cases import CASES, World


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_report_case(case, db_session):
    case_id, _condition, _input, expected, run = case
    actual = run(World(db_session))
    if path := os.environ.get("REPORT_RESULTS"):
        with open(path, "a") as out:
            out.write(json.dumps({"id": case_id, "actual": actual}) + "\n")
    assert actual == expected
