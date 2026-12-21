from scripts.trial_summary import percentile, summarise


def test_percentiles_interpolate():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([10], 95) == 10
    assert percentile([], 50) is None


def test_summary_per_task_over_repeated_runs():
    runs = [
        {"textedit": {"took_s": 9.0, "first_action_s": 3.0}, "safari": {"took_s": 13.0}},
        {"textedit": {"took_s": 11.0, "first_action_s": 5.0}, "timeline": "not a task"},
    ]
    rows = summarise(runs)
    assert rows["textedit"]["trials"] == 2
    assert rows["textedit"]["first_p50"] == 4.0
    assert rows["textedit"]["took_p50"] == 10.0
    assert rows["safari"]["first_p50"] is None and rows["safari"]["trials"] == 1
    assert "timeline" not in rows
