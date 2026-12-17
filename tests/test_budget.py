import json

import pytest
from benchmarks.budget import BASELINE, assess


def baseline_bills():
    data = json.loads(BASELINE.read_text())
    return [
        dict(audioSeconds=row["seconds"], billedSeconds=row["billedSeconds"], memoryMB=3072)
        for group in ("original", "holdout")
        for key, row in data[group]["batch"]["readAhead"].items()
        if key != "overall"
    ]


def sample(ms):
    return dict(memory=3072, initMs=100, restoreMs=0, clientMs=ms + 500, workerMs=ms, billedMs=ms)


def test_checks_cost_and_worker_median_independently():
    bills = baseline_bills()
    result = assess(bills, [sample(5000)])
    assert result["workerUSDPerAudioHour"] == 0.01113573
    assert result["withinBudget"] and not result["underFiveSeconds"]
    bills[0]["billedSeconds"] += 1
    result = assess(bills, [sample(4900)])
    assert not result["withinBudget"] and result["underFiveSeconds"]


def test_rejects_incomplete_or_mixed_runs():
    bills = baseline_bills()
    with pytest.raises(ValueError, match="six"):
        assess(bills[:-1], [sample(4500)])
    with pytest.raises(ValueError, match="cold"):
        assess(bills, [])
    with pytest.raises(ValueError, match="memory"):
        assess(bills, [dict(sample(4500), memory=4096)])


def test_tuning_results_reproduce_from_saved_measurements():
    from benchmarks.tuning import summarize_sweep

    data = json.loads(BASELINE.with_name("worker-tuning.json").read_text())
    bills = [
        dict(
            audioSeconds=row["seconds"],
            billedSeconds=row["billedSeconds"],
            memoryMB=row["memoryMB"],
        )
        for split in ("original", "holdout")
        for key, row in data[split]["batch"].items()
        if key != "overall"
    ]
    assert assess(bills, data["probes"]["samples"]) == data["assessment"]
    sweep = data["sweep"]
    assert len(sweep["samples"]) == 240
    assert len(sweep["summary"]) == 16
    assert summarize_sweep(sweep["samples"]) == sweep["summary"]
