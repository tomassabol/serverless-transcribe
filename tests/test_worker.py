import io
import json
from contextlib import nullcontext
from types import SimpleNamespace

from worker import handler


def test_resume_skips_recognized_windows(monkeypatch):
    job = dict(
        name="meeting",
        run="unique",
        status="QUEUED",
        offset=0,
        account="123",
        output="transcripts/out.json",
    )
    message = dict(name="meeting", run="unique", offset=0)
    stored = {}
    sent = []
    calls = []

    def update(message, **changes):
        job.update(changes)
        return True

    def recognize(signal):
        calls.append(signal)
        return SimpleNamespace(text="Yes", tokens=[" Yes"], timestamps=[0], end_timestamps=[0.25])

    def chunks(source, duration, resume):
        return [(n, [n]) for n in [0, 1] if n >= resume]

    class Store:
        def get_object(self, Bucket, Key):
            return {"Body": io.BytesIO(json.dumps(stored[Key]).encode())}

    monkeypatch.setenv("BUCKET", "media")
    monkeypatch.setattr(handler, "get_job", lambda name: job)
    monkeypatch.setattr(handler, "update_active", update)
    monkeypatch.setattr(handler, "recording", lambda job: nullcontext())
    monkeypatch.setattr(handler, "write_json", stored.__setitem__)
    monkeypatch.setattr(handler, "enqueue", lambda job, offset: sent.append(offset))
    monkeypatch.setattr(handler, "client", lambda service: Store())
    monkeypatch.setattr(handler, "chunks", chunks)
    monkeypatch.setattr(handler, "regions", lambda signal: [(0, signal)])
    monkeypatch.setattr(handler, "recognize", recognize)

    context = SimpleNamespace(get_remaining_time_in_millis=lambda: 15000)
    handler.process(message, context)
    assert job["offset"] == 1 and sent == [1]
    handler.process(dict(message, offset=1), context)
    assert job["status"] == "COMPLETED"
    assert stored[job["output"]]["results"]["transcripts"] == [{"transcript": "Yes Yes"}]
    handler.process(message, context)
    handler.process(dict(message, run="obsolete"), context)
    assert calls == [[0], [1]]


def test_word_timestamps_include_decode_offset_and_silence(monkeypatch):
    sample_rate = handler.RATE
    words = SimpleNamespace(text="Yes", tokens=[" Yes"], timestamps=[0.1], end_timestamps=[0.45])
    monkeypatch.setattr(handler, "regions", lambda signal: [(3 * sample_rate, range(sample_rate))])
    monkeypatch.setattr(handler, "recognize", lambda signal: words)
    (part,) = handler.transcribe_window(120 * sample_rate, None)
    assert (part["start"], part["end"]) == (123, 124)
    assert part["words"] == [{"Content": "Yes", "StartTime": 123.1, "EndTime": 123.45}]


def test_silence_never_calls_recognizer(monkeypatch):
    def unexpected(signal):
        raise AssertionError("Parakeet invoked on silence")

    monkeypatch.setattr(handler, "regions", lambda signal: [])
    monkeypatch.setattr(handler, "recognize", unexpected)
    assert list(handler.transcribe_window(0, None)) == []


def test_duplicate_delivery_stops_before_downloading(monkeypatch):
    job = dict(name="meeting", run="unique", status="IN_PROGRESS", offset=0)

    def already_running(message, **kwargs):
        assert kwargs["claim"]
        assert kwargs["leaseUntil"] > handler.time.time() + 1800
        return False

    monkeypatch.setattr(handler, "get_job", lambda name: job)
    monkeypatch.setattr(handler, "update_active", already_running)
    handler.process(dict(name="meeting", run="unique", offset=0), None)
