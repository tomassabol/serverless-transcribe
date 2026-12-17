"""Estimate ARM64 worker duration charges for recent single-invocation batch jobs."""

import argparse
import json
import re
import time
from collections import defaultdict

import boto3

from client import REGION, stack_outputs

# First paid tier, eu-west-1. The worker has 2,176 MiB of temporary storage, including 512 MiB at no charge.
GB_SECOND_USD = 0.0000133334
TMP_GB_SECOND_USD = 0.000000034
S3_GET_USD = 0.0000004
PAID_TMP_GB = (2176 - 512) / 1024
# The S3 cache experiment downloaded the encoder on first speech. One HEAD and eight GETs.
ENCODER_READ_USD = 9 * S3_GET_USD
BILLING = re.compile(r"Billed Duration: (\d+) ms\s+Memory Size: (\d+) MB")


def estimates(events, paid_tmp_gb=PAID_TMP_GB):
    # Lambda handles one invocation at a time in each execution environment.
    pending = defaultdict(dict)
    for event in events:
        stream = event["logStreamName"]
        line = event["message"].strip()
        if line.startswith("START RequestId:"):
            pending[stream] = {}
        elif line.startswith(('{"loadSeconds":', '{"audioSeconds":')):
            pending[stream].update(json.loads(line))
        elif line.startswith("REPORT RequestId:"):
            audio = pending.pop(stream, {})
            match = BILLING.search(line)
            if not match or not audio.get("audioSeconds") or audio.get("resumedAt"):
                continue
            billed, memory = map(int, match.groups())
            hours = audio["audioSeconds"] / 3600
            cost = (memory / 1024) * (billed / 1000) * GB_SECOND_USD
            tmp_cost = paid_tmp_gb * (billed / 1000) * TMP_GB_SECOND_USD
            encoder_cost = ENCODER_READ_USD if audio.get("encoderCached") is False else 0
            yield {
                "request": line.split()[2],
                "audioSeconds": audio["audioSeconds"],
                "billedSeconds": billed / 1000,
                "memoryMB": memory,
                "initReported": "Init Duration:" in line,
                "restoreReported": "Restore Duration:" in line,
                "loadSeconds": audio.get("loadSeconds", 0),
                "cpuPart": audio.get("cpuPart"),
                "tmpUSD": round(tmp_cost, 10),
                "encoderReadUSD": encoder_cost,
                "workerUSD": round(cost, 7),
                "workerUSDPerAudioHour": round(cost / hours, 5),
                "workerWithTmpAndEncoderUSDPerAudioHour": round(
                    (cost + tmp_cost + encoder_cost) / hours, 7
                ),
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, default=60)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument(
        "--s3-cache",
        action="store_true",
        help="Use the 3 GiB disk profile for the S3 cache experiment",
    )
    profile.add_argument(
        "--included-disk", action="store_true", help="Use the included temporary disk"
    )
    args = parser.parse_args()
    logs = boto3.client("logs", region_name=REGION)
    pages = logs.get_paginator("filter_log_events").paginate(
        logGroupName=stack_outputs()["WorkerLogGroup"],
        startTime=int((time.time() - args.minutes * 60) * 1000),
    )
    events = (event for page in pages for event in page["events"])
    paid_tmp = 2.5 if args.s3_cache else 0 if args.included_disk else PAID_TMP_GB
    for sample in estimates(events, paid_tmp_gb=paid_tmp):
        print(json.dumps(sample))


if __name__ == "__main__":
    main()
