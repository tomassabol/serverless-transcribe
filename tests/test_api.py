import base64
import json

import cbor2
import pytest

from api import jobs
from api.handler import handle


def request(operation, payload, binary=False):
    event = {
        "headers": {"x-amz-target": f"Transcribe.{operation}"},
        "requestContext": {"accountId": "123456789012"},
        "body": json.dumps(payload),
    }
    if binary:
        event.update(
            pathParameters={"operation": operation},
            headers={"content-type": "application/cbor"},
            body=base64.b64encode(cbor2.dumps(payload)).decode(),
            isBase64Encoded=True,
        )
    response = handle(event, None)
    body = response["body"]
    decoded = cbor2.loads(base64.b64decode(body)) if binary else json.loads(body)
    return response["statusCode"], decoded


@pytest.mark.parametrize("binary", [False, True])
def test_submit(monkeypatch, binary):
    monkeypatch.setenv("BUCKET", "media")
    sent = []
    saved = []

    class Table:
        def put_item(self, **args):
            saved.append(args["Item"])

    monkeypatch.setattr(jobs, "jobs", Table)
    monkeypatch.setattr(jobs, "inspect_audio", lambda key: "etag")
    monkeypatch.setattr(jobs, "enqueue", sent.append)
    data = {
        "TranscriptionJobName": "demo",
        "LanguageCode": "en-US",
        "Media": {"MediaFileUri": "s3://media/audio/test.wav"},
    }
    status, body = request("StartTranscriptionJob", data, binary)
    assert status == 200
    assert body["TranscriptionJob"]["TranscriptionJobStatus"] == "QUEUED"
    assert saved == sent
    assert saved[0]["output"].startswith("transcripts/demo/")
    assert request("StartTranscriptionJob", dict(data, Settings={}), binary)[0] == 400
    assert (
        request("StartTranscriptionJob", dict(data, OutputKey="audio/test.wav"), binary)[0] == 400
    )
    data["Media"]["MediaFileUri"] = "s3://other/audio/test.wav"
    assert request("StartTranscriptionJob", data, binary)[0] == 400
    assert len(sent) == 1
