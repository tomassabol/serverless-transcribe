"""Run an inline probe burst from Ireland so local upload bandwidth doesn't serialize it."""

import base64
import io
import json
import uuid
import zipfile
from pathlib import Path

import boto3
from botocore.config import Config


def drive(event, context):
    """Entrypoint in the short-lived benchmark Lambda."""
    import os

    from benchmarks.cold import burst

    count = int(os.environ["COUNT"])
    name = os.environ["TARGET"]
    client = boto3.client(
        "lambda",
        config=Config(
            read_timeout=60, max_pool_connections=count, retries={"total_max_attempts": 1}
        ),
    )
    payload = json.dumps({"bytes": base64.b64encode(Path("probe.flac").read_bytes()).decode()})
    return [
        dict(row, burst=trial) for trial in range(4) for row in burst(client, name, payload, count)
    ]


def run(client, outputs, path, count):
    driver = "ServerlessTranscribe-probe-" + uuid.uuid4().hex[:12]
    api = client.get_function_configuration(FunctionName=outputs["ApiName"])
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(path, "probe.flac")
        for module in ["__init__", "cold", "regional"]:
            bundle.write(f"benchmarks/{module}.py")
    client.create_function(
        FunctionName=driver,
        Role=api["Role"],
        Runtime="python3.13",
        Handler="benchmarks.regional.drive",
        Code={"ZipFile": data.getvalue()},
        Architectures=["arm64"],
        MemorySize=1024,
        Timeout=110,
        Environment={"Variables": {"COUNT": str(count), "TARGET": outputs["WorkerName"]}},
        LoggingConfig={"LogGroup": api["LoggingConfig"]["LogGroup"]},
    )
    try:
        client.get_waiter("function_active_v2").wait(FunctionName=driver)
        response = client.invoke(FunctionName=driver, Payload=b"{}")
        rows = json.loads(response["Payload"].read())
        if "FunctionError" in response:
            raise RuntimeError(rows.get("errorMessage", "Benchmark driver failed"))
        for row in rows:
            print(json.dumps(row))
    finally:
        client.delete_function(FunctionName=driver)
