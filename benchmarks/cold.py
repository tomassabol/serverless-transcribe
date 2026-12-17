"""Measure full worker time, including initialization or snapshot restore."""

import argparse
import base64
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import boto3
from botocore.config import Config


def report(logs):
    # REPORT includes the full restore and the billed subset. Never add both.
    line = next(line for line in logs.splitlines() if "REPORT RequestId:" in line)

    def number(field, default=None):
        value = re.search(r"(?:^|\s)" + field + r":\s*([\d.]+)", line)
        return float(value[1]) if value else default

    duration = number("Duration")
    restore = number("Restore Duration", 0)
    init = number("Init Duration", 0)
    stats = {
        "durationMs": duration,
        "billedMs": int(number("Billed Duration")),
        "memory": int(number("Memory Size")),
        "peakMB": int(number("Max Memory Used")),
        "restoreMs": restore,
        "billedRestoreMs": number("Billed Restore Duration", 0),
        "initMs": init,
        "workerMs": round(duration + restore + init, 2),
    }
    for line in logs.splitlines():
        if line.startswith(('{"cpuPart":', '{"loadSeconds":', '{"prefetchSeconds":')):
            stats.update(json.loads(line))
    return stats


def invoke(client, name, payload):
    start = time.monotonic()
    response = client.invoke(FunctionName=name, Payload=payload, LogType="Tail")
    logs = base64.b64decode(response["LogResult"]).decode(errors="replace")
    data = json.loads(response["Payload"].read())
    elapsed = round(1000 * (time.monotonic() - start), 2)
    if "FunctionError" in response:
        raise RuntimeError(data.get("errorMessage", "Invocation failed"))
    if "error" in data:
        raise RuntimeError(data["error"])
    result = data["TranscriptResponse"]["Results"]
    if not result["Transcript"]:
        raise RuntimeError("Empty transcript")
    return dict(report(logs), clientMs=elapsed, items=len(result["Items"]))


def burst(client, name, payload, count):
    barrier = Barrier(count, timeout=30)

    def request(_):
        barrier.wait()
        return invoke(client, name, payload)

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(request, range(count)))


def main():
    from scripts.client import REGION, stack_outputs

    from .prepare import ROOT
    from .regional import run

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=8, choices=range(1, 21))
    parser.add_argument(
        "--regional", action="store_true", help="Run from a temporary Lambda using the API role"
    )
    args = parser.parse_args()
    client = boto3.client(
        "lambda",
        region_name=REGION,
        config=Config(read_timeout=120, retries={"total_max_attempts": 1}),
    )
    outputs = stack_outputs()
    if args.regional:
        run(client, outputs, ROOT / "probe.flac", args.count)
        return
    name = outputs["WorkerName"]
    clip = base64.b64encode((ROOT / "probe.flac").read_bytes()).decode()
    payload = json.dumps({"bytes": clip})
    for trial in range(4):
        for row in burst(client, name, payload, args.count):
            print(json.dumps(dict(burst=trial, **row)), flush=True)


if __name__ == "__main__":
    main()
