"""Summarize sweep JSON lines without mixing CPU types in the per-CPU breakdown."""

import json
import sys
from collections import defaultdict
from statistics import median

from .summary import is_cold


def metrics(rows):
    cold = [row for row in rows if is_cold(row)]
    warm = [row for row in rows if not is_cold(row)]

    def latency(group):
        if group:
            return round(median(row["workerMs"] for row in group), 2)
        return None

    return {
        "cold": len(cold),
        "warm": len(warm),
        "medianColdMs": latency(cold),
        "medianWarmMs": latency(warm),
        "medianWarmGBSeconds": (
            round(median(row["billedMs"] * row["memory"] / 1024000 for row in warm), 4)
            if warm
            else None
        ),
        "coldUnder5s": sum(row["workerMs"] < 5000 for row in cold),
    }


def summarize_sweep(samples):
    groups = defaultdict(list)
    for row in samples:
        groups[row["memory"], row["threads"]].append(row)

    results = []
    for (memory, threads), rows in sorted(groups.items()):
        cpus = defaultdict(list)
        for row in rows:
            cpus[row.get("cpuPart", "unknown")].append(row)
        results.append(
            {
                "memoryMB": memory,
                "threads": threads,
                **metrics(rows),
                "cpuParts": {cpu: metrics(group) for cpu, group in sorted(cpus.items())},
            }
        )
    return results


if __name__ == "__main__":
    print(json.dumps(summarize_sweep(map(json.loads, sys.stdin)), indent=2))
