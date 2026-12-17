import base64
import re
import time
import uuid
from datetime import UTC, datetime

from boto3.dynamodb.conditions import Attr

from common.media import audio_key, inspect_audio
from common.resources import bucket, enqueue, get_job, jobs, update_active

from .validation import FORMATS, NAME, language, name_of, only


class JobError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def describe(job, summary=False):
    data = {
        "TranscriptionJobName": job["name"],
        "TranscriptionJobStatus": job["status"],
        "LanguageCode": job["language"],
    }
    for field in ("CreationTime", "StartTime", "CompletionTime"):
        if field in job:
            data[field] = datetime.fromtimestamp(int(job[field]), UTC)
    if "reason" in job:
        data["FailureReason"] = job["reason"]
    if summary:
        return data
    data["Media"] = {"MediaFileUri": f"s3://{bucket()}/{job['input']}"}
    if job.get("format"):
        data["MediaFormat"] = job["format"]
    if job["status"] == "COMPLETED":
        data["Transcript"] = {"TranscriptFileUri": f"s3://{bucket()}/{job['output']}"}
    return data


def start(data, account):
    only(
        data,
        "TranscriptionJobName",
        "Media",
        "MediaFormat",
        "LanguageCode",
        "OutputBucketName",
        "OutputKey",
    )
    name = name_of(data)
    code = language(data.get("LanguageCode"))
    media = data.get("Media")
    only(media, "MediaFileUri")
    key = audio_key(media.get("MediaFileUri"))
    if "MediaFormat" in data and data["MediaFormat"] not in FORMATS:
        raise ValueError("Unsupported media format")
    if data.get("OutputBucketName", bucket()) != bucket():
        raise ValueError("Output must use the stack bucket")
    run = uuid.uuid4().hex
    output = data.get("OutputKey", f"transcripts/{name}/{run}.json")
    if (
        not isinstance(output, str)
        or ".." in output.split("/")
        or len(output.encode()) > 1024
        or not re.fullmatch(r"transcripts/[\w./-]+\.json", output)
    ):
        raise ValueError("Use transcripts/<name>.json for OutputKey")
    job = {
        "name": name,
        "run": run,
        "account": account,
        "status": "QUEUED",
        "CreationTime": int(time.time()),
        "offset": 0,
        "language": code,
        "input": key,
        "etag": inspect_audio(key),
        "output": output,
        "format": data.get("MediaFormat"),
    }
    try:
        jobs().put_item(
            Item=job,
            ConditionExpression="attribute_not_exists(#n)",
            ExpressionAttributeNames={"#n": "name"},
        )
    except jobs().meta.client.exceptions.ConditionalCheckFailedException:
        raise JobError("ConflictException", "Job name already exists") from None
    try:
        enqueue(job)
    except Exception:
        update_active(
            job, status="FAILED", reason="Queue submission failed", CompletionTime=int(time.time())
        )
        raise
    return {"TranscriptionJob": describe(job)}


def lookup(data):
    only(data, "TranscriptionJobName")
    job = get_job(name_of(data))
    if not job:
        raise JobError("NotFoundException", "Job does not exist")
    return job


def delete(data):
    job = lookup(data)
    if job["status"] not in ("COMPLETED", "FAILED"):
        raise ValueError("Cannot delete an active job")
    try:
        jobs().delete_item(
            Key={"name": job["name"]},
            ConditionExpression="#run = :id",
            ExpressionAttributeNames={"#run": "run"},
            ExpressionAttributeValues={":id": job["run"]},
        )
    except jobs().meta.client.exceptions.ConditionalCheckFailedException:
        raise JobError("ConflictException", "Job changed") from None
    return {}


def list_jobs(data):
    only(data, "Status", "JobNameContains", "NextToken", "MaxResults")
    limit = data.get("MaxResults", 100)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("MaxResults must be 1–100")
    args = {"Limit": limit, "ConsistentRead": True}
    if "Status" in data:
        if data["Status"] not in ("QUEUED", "IN_PROGRESS", "COMPLETED", "FAILED"):
            raise ValueError("Invalid Status")
        args["FilterExpression"] = Attr("status").eq(data["Status"])
    if "JobNameContains" in data:
        if not isinstance(data["JobNameContains"], str):
            raise ValueError("Invalid JobNameContains")
        match = Attr("name").contains(data["JobNameContains"])
        if "FilterExpression" in args:
            match &= args["FilterExpression"]
        args["FilterExpression"] = match
    if "NextToken" in data:
        name = base64.urlsafe_b64decode(data["NextToken"]).decode()
        if not NAME.fullmatch(name):
            raise ValueError("Invalid NextToken")
        args["ExclusiveStartKey"] = {"name": name}
    page = jobs().scan(**args)
    result = {"TranscriptionJobSummaries": [describe(j, summary=True) for j in page["Items"]]}
    if "LastEvaluatedKey" in page:
        result["NextToken"] = base64.urlsafe_b64encode(
            page["LastEvaluatedKey"]["name"].encode()
        ).decode()
    if "Status" in data:
        result["Status"] = data["Status"]
    return result
