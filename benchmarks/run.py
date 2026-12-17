"""Submit FLACs to our deployed service."""

import argparse
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import boto3
from scripts.client import REGION, stack_outputs, transcribe_client

from .prepare import DATA, LANGUAGES


def run_job(client, s3, bucket, source, locale, system, *, directory=DATA):
    name = f"fleurs-{system}-{locale.replace('_', '-')}-{uuid.uuid4().hex[:12]}"
    dest = f"transcripts/{name}.json"
    print("Submitting", name, flush=True)
    start = time.monotonic()
    client.start_transcription_job(
        TranscriptionJobName=name,
        Media={"MediaFileUri": f"s3://{bucket}/{source}"},
        MediaFormat="flac",
        LanguageCode=LANGUAGES[locale],
        OutputBucketName=bucket,
        OutputKey=dest,
    )
    while time.monotonic() - start < 900:
        job = client.get_transcription_job(TranscriptionJobName=name)["TranscriptionJob"]
        status = job["TranscriptionJobStatus"]
        if status in ("COMPLETED", "FAILED"):
            break
        time.sleep(2)
    else:
        raise TimeoutError(name)
    elapsed = round(time.monotonic() - start, 2)
    if status == "FAILED":
        raise RuntimeError(job["FailureReason"])
    transcript = json.loads(s3.get_object(Bucket=bucket, Key=dest)["Body"].read())
    text = transcript["results"]["transcripts"][0]["transcript"]
    result = {"text": text, "wallSeconds": elapsed}
    (directory / f"{locale}-{system}.json").write_text(json.dumps(result, ensure_ascii=False))
    print(name, elapsed, len(text), flush=True)
    client.delete_transcription_job(TranscriptionJobName=name)
    s3.delete_object(Bucket=bucket, Key=dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--label",
        default="worker",
        choices=["worker", "baseline", "candidate"],
        help="Local result label for comparisons across deployments",
    )
    args = parser.parse_args()
    outputs = stack_outputs()
    bucket = outputs["Bucket"]
    s3 = boto3.client("s3", region_name=REGION)
    client = transcribe_client(outputs["Endpoint"])
    with ThreadPoolExecutor(max_workers=3) as pool:
        uploads = {}
        for locale in LANGUAGES:
            key = f"audio/bench-{uuid.uuid4().hex}.flac"
            uploads[locale] = (
                key,
                pool.submit(s3.upload_file, str(DATA / f"{locale}.flac"), bucket, key),
            )
        for locale, (key, upload) in uploads.items():
            upload.result()
            run_job(client, s3, bucket, key, locale, args.label)
            s3.delete_object(Bucket=bucket, Key=key)


if __name__ == "__main__":
    main()
