"""Shared AWS clients and small operations used by both Lambda handlers."""

import json
import os
import time
from functools import cache


@cache
def client(service):
    import boto3

    return boto3.client(service)


@cache
def jobs():
    import boto3

    return boto3.resource("dynamodb").Table(os.environ["JOB_TABLE"])


def bucket():
    return os.environ["BUCKET"]


def get_job(name):
    return jobs().get_item(Key={"name": name}, ConsistentRead=True).get("Item")


def enqueue(job, offset=0):
    client("sqs").send_message(
        QueueUrl=os.environ["QUEUE_URL"],
        MessageBody=json.dumps({"name": job["name"], "run": job["run"], "offset": offset}),
    )


def update_active(message, *, claim=False, **changes):
    """Fence stale retries, including messages for a deleted and reused job name."""
    fields = {f"#f{i}": key for i, key in enumerate(changes)}
    values = {f":v{i}": value for i, value in enumerate(changes.values())}
    assignments = [f"#f{i} = :v{i}" for i in range(len(changes))]
    condition = "#run = :run AND #offset = :offset AND #status IN (:queued, :active)"
    if claim:
        # SQS may deliver the same offset to multiple environments.
        condition += " AND (attribute_not_exists(leaseUntil) OR leaseUntil <= :now)"
        values[":now"] = int(time.time())
    try:
        jobs().update_item(
            Key={"name": message["name"]},
            ConditionExpression=condition,
            UpdateExpression="SET " + ", ".join(assignments),
            ExpressionAttributeNames={
                **fields,
                "#run": "run",
                "#offset": "offset",
                "#status": "status",
            },
            ExpressionAttributeValues={
                **values,
                ":run": message["run"],
                ":offset": message["offset"],
                ":queued": "QUEUED",
                ":active": "IN_PROGRESS",
            },
        )
        return True
    except jobs().meta.client.exceptions.ConditionalCheckFailedException:
        return False
