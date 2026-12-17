import pytest

from client import transcribe_client


def test_boto_signs_for_api_gateway_without_sending(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-secret")
    client = transcribe_client("https://example.invalid")

    class StopBeforeNetwork(Exception):
        pass

    def inspect(request, **kwargs):
        assert b"/eu-west-1/execute-api/aws4_request" in request.headers["Authorization"]
        raise StopBeforeNetwork

    client.meta.events.register("before-send.transcribe", inspect)
    with pytest.raises(StopBeforeNetwork):
        client.list_transcription_jobs()
