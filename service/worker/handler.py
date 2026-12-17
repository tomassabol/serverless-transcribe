import base64
import faulthandler
import json
import shutil
import tempfile
import time
from contextlib import contextmanager

import av
from botocore.exceptions import ClientError

from common.resources import bucket, client, enqueue, get_job, update_active

from .audio import RATE, chunks
from .recognition import cpu_part, recognize
from .speech import regions
from .transcript import batch_results, segment, sync_results


@contextmanager
def recording(job):
    with tempfile.TemporaryFile() as temp:
        if "bytes" in job:
            temp.write(base64.b64decode(job["bytes"], validate=True))
        else:
            response = client("s3").get_object(
                Bucket=bucket(), Key=job["input"], IfMatch=job["etag"]
            )
            with response["Body"] as stream:
                shutil.copyfileobj(stream, temp)
        temp.seek(0)
        yield temp


def write_json(key, data):
    client("s3").put_object(
        Bucket=bucket(),
        Key=key,
        ContentType="application/json",
        Body=json.dumps(data, ensure_ascii=False).encode(),
    )


def transcribe_window(offset, signal):
    for relative, speech in regions(signal):
        start = offset + relative
        yield segment(recognize(speech), start / RATE, (start + len(speech)) / RATE)


def process(message, context):
    job = get_job(message["name"])
    if not job or job["run"] != message["run"] or job["status"] in ("COMPLETED", "FAILED"):
        return
    resume = int(job["offset"])
    if message["offset"] != resume:
        # A previous invocation may have saved the checkpoint but failed to send its message.
        if message["offset"] < resume:
            enqueue(job, resume)
        return
    if not update_active(
        message,
        claim=True,
        leaseUntil=int(time.time()) + 1810,
        status="IN_PROGRESS",
        StartTime=job.get("StartTime", int(time.time())),
    ):
        return

    segments = []
    if resume:
        saved = client("s3").get_object(Bucket=bucket(), Key=job["checkpoint"])
        segments = json.loads(saved["Body"].read())

    with recording(job) as source:
        for offset, signal in chunks(source, 14400, resume):
            if offset > resume and context.get_remaining_time_in_millis() < 300000:
                key = f"scratch/{job['run']}/{offset}.json"
                write_json(key, segments)
                if update_active(message, offset=offset, checkpoint=key, leaseUntil=0):
                    enqueue(job, offset)
                return
            segments.extend(transcribe_window(offset, signal))
            duration = (offset + len(signal)) / RATE

    write_json(job["output"], batch_results(job, segments))
    update_active(message, status="COMPLETED", CompletionTime=int(time.time()))
    print(
        json.dumps(
            {
                "audioSeconds": duration,
                "cpuPart": cpu_part(),
                "resumedAt": resume / RATE,
                "run": job["run"],
                "speechSeconds": round(sum(p["end"] - p["start"] for p in segments), 3),
            }
        )
    )


def synchronous(job):
    with recording(job) as source:
        segments = [
            part
            for offset, signal in chunks(source, 30)
            for part in transcribe_window(offset, signal)
        ]
    return {"TranscriptResponse": {"Results": sync_results(segments)}}


def dispatch(event, context):
    if "Records" not in event:
        try:
            return synchronous(event)
        except (ValueError, av.FFmpegError):
            return {"error": "Provide a decodable audio clip of at most 30 seconds"}
    message = json.loads(event["Records"][0]["body"])
    try:
        process(message, context)
    except (ValueError, av.FFmpegError):
        update_active(
            message,
            status="FAILED",
            reason="Invalid media or duration exceeds four hours",
            CompletionTime=int(time.time()),
        )
    except ClientError as error:
        if error.response["Error"]["Code"] not in ("NoSuchKey", "PreconditionFailed"):
            raise
        update_active(
            message,
            status="FAILED",
            reason="Media changed or disappeared",
            CompletionTime=int(time.time()),
        )


def handle(event, context):
    # Report the Python call site for stalled native inference without logging audio.
    faulthandler.dump_traceback_later(240)
    started = time.monotonic()
    try:
        return dispatch(event, context)
    finally:
        faulthandler.cancel_dump_traceback_later()
        print(json.dumps({"cpuPart": cpu_part(), "dispatchSeconds": time.monotonic() - started}))
