import base64
import json
import logging
import time

import cbor2

from common.resources import update_active

from . import jobs
from .sync import transcribe


def dispatch(operation, data, account):
    if not isinstance(data, dict):
        raise ValueError("Expected an object")
    if operation == "StartTranscriptionJob":
        return jobs.start(data, account)
    if operation == "GetTranscriptionJob":
        return {"TranscriptionJob": jobs.describe(jobs.lookup(data))}
    if operation == "ListTranscriptionJobs":
        return jobs.list_jobs(data)
    if operation == "DeleteTranscriptionJob":
        return jobs.delete(data)
    if operation == "TranscribeAudio":
        return transcribe(data)
    raise ValueError("Unsupported operation")


def reply(data, binary, status=200):
    if binary:
        if "__type" in data:
            data["__type"] = "com.amazonaws.transcribe#" + data["__type"]
        content = cbor2.dumps(data, datetime_as_timestamp=True)
        headers = {"content-type": "application/cbor", "smithy-protocol": "rpc-v2-cbor"}
        body = base64.b64encode(content).decode()
    else:
        headers = {"content-type": "application/x-amz-json-1.1"}
        body = json.dumps(data, default=lambda t: t.timestamp())
    return {"statusCode": status, "headers": headers, "isBase64Encoded": binary, "body": body}


def handle(event, context):
    if "Records" in event:
        message = json.loads(event["Records"][0]["body"])
        update_active(
            message,
            status="FAILED",
            reason="Worker retries exhausted",
            CompletionTime=int(time.time()),
        )
        return

    headers = event["headers"]
    binary = headers.get("content-type", "").startswith("application/cbor")
    try:
        body = event.get("body", "")
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body, validate=True)
        if binary:
            operation = event["pathParameters"]["operation"]
            data = cbor2.loads(body)
        else:
            operation = headers.get("x-amz-target", "").removeprefix("Transcribe.")
            data = json.loads(body)
        return reply(dispatch(operation, data, event["requestContext"]["accountId"]), binary)
    except jobs.JobError as error:
        code, message = error.code, str(error)
    except (TypeError, KeyError, ValueError, cbor2.CBORDecodeError) as error:
        code, message = "BadRequestException", str(error)
    except Exception:
        logging.exception("Request failed")
        return reply(
            {"__type": "InternalFailureException", "message": "Request failed"}, binary, 500
        )
    return reply({"__type": code, "message": message}, binary, 400)
