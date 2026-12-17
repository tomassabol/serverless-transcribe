"""Check the deployed batch lifecycle on a local speech file and remove the test objects."""

import argparse
import json
import time
import uuid
from pathlib import Path

import boto3

from client import REGION, stack_outputs, transcribe_client
from transcribe import wait_for_result


def check(path, language):
    outputs = stack_outputs()
    client = transcribe_client(outputs["Endpoint"])
    bucket = outputs["Bucket"]
    s3 = boto3.client("s3", region_name=REGION)
    name = "check-" + uuid.uuid4().hex
    source = f"audio/{name}{path.suffix}"
    dest = f"transcripts/{name}.json"
    request = {
        "TranscriptionJobName": name,
        "LanguageCode": language,
        "Media": {"MediaFileUri": f"s3://{bucket}/{source}"},
        "OutputKey": dest,
    }
    print(f"Testing {name}", flush=True)
    s3.upload_file(str(path), bucket, source)
    started = time.monotonic()
    client.start_transcription_job(**request)
    try:
        client.start_transcription_job(**request)
    except client.exceptions.ConflictException:
        pass
    else:
        raise AssertionError("Duplicate job accepted")

    uri = wait_for_result(client, name)
    assert uri == f"s3://{bucket}/{dest}"
    page = client.list_transcription_jobs(JobNameContains=name, Status="COMPLETED")
    while not page["TranscriptionJobSummaries"] and page.get("NextToken"):
        page = client.list_transcription_jobs(
            JobNameContains=name, Status="COMPLETED", NextToken=page["NextToken"]
        )
    assert page["TranscriptionJobSummaries"][0]["TranscriptionJobName"] == name
    body = s3.get_object(Bucket=bucket, Key=dest)["Body"].read()
    results = json.loads(body)["results"]
    words = [item for item in results["items"] if item["type"] == "pronunciation"]
    assert words and results["transcripts"][0]["transcript"]
    assert all(float(item["start_time"]) <= float(item["end_time"]) for item in words)
    print(
        f"{len(words)} words, {len(results['audio_segments'])} segments, "
        f"{time.monotonic() - started:.2f}s including polling"
    )
    client.delete_transcription_job(TranscriptionJobName=name)
    try:
        client.get_transcription_job(TranscriptionJobName=name)
    except client.exceptions.NotFoundException:
        pass
    else:
        raise AssertionError("Deleted job still present")
    s3.head_object(Bucket=bucket, Key=dest)
    for key in (source, dest):
        s3.delete_object(Bucket=bucket, Key=key)
    print("Batch lifecycle passed. Removed test audio and output.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--language", default="en-US")
    args = parser.parse_args()
    check(args.audio, args.language)
