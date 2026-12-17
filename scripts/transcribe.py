"""Submit a recording from disk and print its transcript."""

import argparse
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import boto3

from client import REGION, stack_outputs, transcribe_client


def wait_for_result(client, name, timeout=7200):
    deadline = time.monotonic() + timeout
    delay = 1
    while time.monotonic() < deadline:
        job = client.get_transcription_job(TranscriptionJobName=name)["TranscriptionJob"]
        if job["TranscriptionJobStatus"] == "COMPLETED":
            return job["Transcript"]["TranscriptFileUri"]
        if job["TranscriptionJobStatus"] == "FAILED":
            raise RuntimeError(job["FailureReason"])
        time.sleep(delay)
        delay = min(delay * 2, 15)
    raise TimeoutError(f"{name} is still running")


def batch(client, s3, bucket, path, language):
    name = "job-" + uuid.uuid4().hex
    key = f"audio/{name}{path.suffix}"
    s3.upload_file(str(path), bucket, key)
    print(f"Submitted {name} with input s3://{bucket}/{key}")
    client.start_transcription_job(
        TranscriptionJobName=name,
        LanguageCode=language,
        Media={"MediaFileUri": f"s3://{bucket}/{key}"},
    )
    result = urlparse(wait_for_result(client, name))
    print(result.geturl())
    obj = s3.get_object(Bucket=result.netloc, Key=result.path.lstrip("/"))
    return json.loads(obj["Body"].read())["results"]["transcripts"][0]["transcript"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--language", default="en-US", help="Batch language label")
    parser.add_argument("--sync", action="store_true", help="Inline audio up to 2 MiB / 30 seconds")
    args = parser.parse_args()
    outputs = stack_outputs()
    client = transcribe_client(outputs["Endpoint"])
    if args.sync:
        if args.audio.stat().st_size > 2 * 1024**2:
            parser.error("Use batch mode for recordings over 2 MiB")
        response = client.transcribe_audio(Media={"MediaBytes": args.audio.read_bytes()})
        print(response["TranscriptResponse"]["Results"]["Transcript"])
    else:
        s3 = boto3.client("s3", region_name=REGION)
        print(batch(client, s3, outputs["Bucket"], args.audio, args.language))


if __name__ == "__main__":
    main()
