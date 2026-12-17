"""Check one six-file run against the recorded worker cost and the cold worker target."""

import argparse
import json
from pathlib import Path

from .summary import group_probes

BASELINE = Path(__file__).with_name("results") / "graph-optimization.json"
COST_FIELD = "workerWithTmpAndEncoderUSDPerAudioHour"


def worker_cost(bills, pricing):
    seconds = sum(row["billedSeconds"] for row in bills)
    gb_seconds = sum(row["billedSeconds"] * row["memoryMB"] / 1024 for row in bills)
    hours = sum(row["audioSeconds"] for row in bills) / 3600
    compute = gb_seconds * pricing["lambdaUSDPerGBSecond"]
    storage = seconds * (2176 - 512) / 1024 * pricing["tmpUSDPerGBSecond"]
    return {
        "billedSeconds": round(seconds, 3),
        "gbSeconds": round(gb_seconds, 6),
        "workerUSDPerAudioHour": round((compute + storage) / hours, 8),
    }


def assess(bills, probes):
    baseline = json.loads(BASELINE.read_text())
    reference = baseline["combined"]["readAhead"]["overall"][COST_FIELD]
    expected = [
        row["seconds"]
        for split in ("original", "holdout")
        for key, row in baseline[split]["batch"]["readAhead"].items()
        if key != "overall"
    ]
    if sorted(row["audioSeconds"] for row in bills) != sorted(expected):
        raise ValueError("Expected one worker bill for each of the six FLEURS recordings")
    memory = {row["memoryMB"] for row in bills}
    if len(memory) != 1 or any(row["memory"] not in memory for row in probes):
        raise ValueError("Use one memory setting for the bills and probes")
    cold = group_probes(probes)["cold"]
    if not cold["count"]:
        raise ValueError("No cold worker calls detected")
    cost = worker_cost(bills, baseline)
    median_ms = cold["workerMs"]["median"]
    return {
        **cost,
        "ceilingUSDPerAudioHour": reference,
        "withinBudget": cost["workerUSDPerAudioHour"] <= reference,
        "coldCalls": cold["count"],
        "medianColdMs": median_ms,
        "underFiveSeconds": median_ms < 5000,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bills", type=Path)
    parser.add_argument("probes", type=Path)
    args = parser.parse_args()
    bills, probes = [
        [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        for path in (args.bills, args.probes)
    ]
    print(json.dumps(assess(bills, probes), indent=2))
