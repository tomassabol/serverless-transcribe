"""Measure memory and thread choices on short-lived copies of the deployed worker."""

import base64
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from itertools import product

import boto3
from botocore.config import Config
from scripts.client import REGION, stack_outputs

from .cold import burst
from .prepare import ROOT

MEMORY_MB = (3072, 3538, 4096, 5307)
THREADS = (1, 2, 3, 4)


@contextmanager
def temporary_worker(client, source, memory, threads):
    config = source["Configuration"]
    name = "ServerlessTranscribe-probe-" + uuid.uuid4().hex[:12]
    variables = dict(config["Environment"]["Variables"], ORT_THREADS=str(threads))
    client.create_function(
        FunctionName=name,
        Role=config["Role"],
        Architectures=config["Architectures"],
        PackageType="Image",
        Code={"ImageUri": source["Code"]["ResolvedImageUri"]},
        ImageConfig={"Command": ["worker.bootstrap.handle"]},
        MemorySize=memory,
        Timeout=900,
        EphemeralStorage=config["EphemeralStorage"],
        Environment={"Variables": variables},
        LoggingConfig={"LogGroup": config["LoggingConfig"]["LogGroup"]},
    )
    try:
        client.get_waiter("function_active_v2").wait(FunctionName=name)
        yield name
    finally:
        client.delete_function(FunctionName=name)


def main():
    client = boto3.client(
        "lambda",
        region_name=REGION,
        config=Config(read_timeout=180, max_pool_connections=24, retries={"total_max_attempts": 1}),
    )
    source = client.get_function(FunctionName=stack_outputs()["WorkerName"])
    clip = base64.b64encode((ROOT / "probe.flac").read_bytes()).decode()
    payload = json.dumps({"bytes": clip})

    def measure(pair):
        threads, memory = pair
        rows = []
        with temporary_worker(client, source, memory, threads) as name:
            for trial in range(3):
                for sample in burst(client, name, payload, 5):
                    rows.append(dict(sample, threads=threads, burst=trial))
        return rows

    with ThreadPoolExecutor(max_workers=4) as pool:
        for rows in pool.map(measure, product(THREADS, MEMORY_MB)):
            for row in rows:
                print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
