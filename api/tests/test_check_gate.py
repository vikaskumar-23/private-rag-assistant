from evals.check_gate import check

BASELINE = {"hit_at_5": 0.90, "mrr": 0.75}


def test_within_tolerance_passes() -> None:
    assert check({"hit_at_5": 0.88, "mrr": 0.73}, BASELINE, tolerance=0.03) == []


def test_drop_beyond_tolerance_fails_with_reason() -> None:
    failures = check({"hit_at_5": 0.80, "mrr": 0.76}, BASELINE, tolerance=0.03)
    assert len(failures) == 1 and "hit_at_5" in failures[0]


def test_improvement_passes() -> None:
    assert check({"hit_at_5": 1.0, "mrr": 0.9}, BASELINE, tolerance=0.03) == []
