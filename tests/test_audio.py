import numpy as np
import pytest

from worker import audio


def test_checkpoint_uses_exact_samples(monkeypatch):
    recording = np.ones(163 * audio.RATE, dtype=np.float32)
    recording[118 * audio.RATE : 119 * audio.RATE] = 0
    monkeypatch.setattr(audio, "samples", lambda source: iter(np.array_split(recording, 80)))
    windows = list(audio.chunks(None, 180))
    assert 118 < windows[1][0] / audio.RATE < 119
    np.testing.assert_array_equal(np.concatenate([w for _, w in windows]), recording)
    offset = windows[1][0]
    rest = list(audio.chunks(None, 180, offset))
    np.testing.assert_array_equal(np.concatenate([w for _, w in rest]), recording[offset:])
    with pytest.raises(ValueError):
        list(audio.chunks(None, 30))


def test_resume_inside_larger_window(monkeypatch):
    recording = np.arange(125 * audio.RATE, dtype=np.float32)
    monkeypatch.setattr(audio, "samples", lambda source: iter(np.array_split(recording, 50)))
    resume = 29 * audio.RATE + 104
    rest = list(audio.chunks(None, 180, resume))
    assert rest[0][0] == resume
    np.testing.assert_array_equal(np.concatenate([w for _, w in rest]), recording[resume:])
