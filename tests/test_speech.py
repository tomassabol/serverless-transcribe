from types import SimpleNamespace

import numpy as np

from worker import speech


def test_detector_regions_slice_by_sample(monkeypatch):
    signal = np.arange(2 * speech.RATE)
    spans = [(0.125, 0.75), (1.25, 2.01)]
    output = SimpleNamespace(segment=lambda **kwargs: spans)
    detector = SimpleNamespace(process=lambda samples, sample_rate: output)
    monkeypatch.setattr(speech, "detector", lambda: detector)
    first, second = speech.regions(signal)
    assert first[0] == 2000 and second[0] == 20000
    np.testing.assert_array_equal(first[1], signal[2000:12000])
    np.testing.assert_array_equal(second[1], signal[20000:])


def test_tiny_tail_skips_detector():
    assert not list(speech.regions(np.zeros(100)))


def test_short_pause_retains_context_and_long_pause_splits(monkeypatch):
    from onnx_asr.adapters import VadResult

    # Each frame is 10 ms. Separate three words with 650 ms and 1 s of quiet.
    frames = np.repeat([0, 1, 0, 1, 0, 1, 0], [60, 50, 65, 50, 100, 50, 60]).astype(np.float32)
    signal = np.zeros(len(frames) * 160, dtype=np.float32)
    result = VadResult(frames, len(signal) / speech.RATE, speech.RATE, 0, 160, len(signal))
    fake = SimpleNamespace(process=lambda samples, sample_rate: result)
    monkeypatch.setattr(speech, "detector", lambda: fake)

    first, second = speech.regions(signal)
    assert first[0] == 24 * 160
    assert first[0] + len(first[1]) == 261 * 160
    assert second[0] == 289 * 160
    assert len(list(speech.regions(signal, silence_ms=550, padding_ms=240))) == 3
