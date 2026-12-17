"""Summarize JSON lines from benchmarks.cold without dropping slow first calls."""

import json
import sys
from statistics import median


def is_cold(row):
    # Lambda can include a repeated init in Duration and omit Init Duration.
    # A model load or first-invocation read-ahead still marks a fresh speech worker.
    return bool(
        row["initMs"] or row["restoreMs"] or "prefetchSeconds" in row or "loadSeconds" in row
    )


def summarize(rows):
    if not rows:
        return {"count": 0}
    result = {
        "count": len(rows),
        "under5sWorker": sum(row["workerMs"] < 5000 for row in rows),
        "under5sClient": sum(row["clientMs"] < 5000 for row in rows),
        "meanGBSeconds": round(
            sum(row["billedMs"] * row["memory"] for row in rows) / len(rows) / 1024000, 5
        ),
    }
    for field in ("workerMs", "clientMs", "initMs", "restoreMs", "billedMs"):
        values = [row[field] for row in rows]
        result[field] = {"min": min(values), "median": round(median(values), 3), "max": max(values)}
    for field in ("loadSeconds", "prefetchSeconds"):
        values = [row[field] for row in rows if field in row]
        if values:
            result[field] = {
                "count": len(values),
                "minimum": round(min(values), 4),
                "median": round(median(values), 4),
                "maximum": round(max(values), 4),
            }
    return result


def group_probes(rows):
    return {
        label: summarize([row for row in rows if is_cold(row) == cold])
        for label, cold in (("cold", True), ("warm", False))
    }


if __name__ == "__main__":
    print(
        json.dumps(group_probes([json.loads(line) for line in sys.stdin if line.strip()]), indent=2)
    )
