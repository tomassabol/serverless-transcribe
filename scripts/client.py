"""Use boto3's Transcribe operations with an IAM-authorized API Gateway endpoint."""

import boto3
from botocore.config import Config

REGION = "eu-west-1"


def stack_outputs():
    cloudformation = boto3.client("cloudformation", region_name=REGION)
    stack = cloudformation.describe_stacks(StackName="ServerlessTranscribe")["Stacks"][0]
    return {entry["OutputKey"]: entry["OutputValue"] for entry in stack["Outputs"]}


def sign_for_gateway(request, **kwargs):
    request.context.setdefault("signing", {})["signing_name"] = "execute-api"


def transcribe_client(endpoint):
    client = boto3.client(
        "transcribe",
        region_name=REGION,
        endpoint_url=endpoint,
        config=Config(retries={"total_max_attempts": 1}),
    )
    client.meta.events.register("before-sign.transcribe", sign_for_gateway)
    return client
