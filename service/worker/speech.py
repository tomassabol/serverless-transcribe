"""Find speech with Silero, keeping padding and offsets in the original sample timeline."""

import os
from functools import cache

import onnx_asr
import onnxruntime as ort

from .audio import RATE


@cache
def detector():
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    return onnx_asr.load_vad(
        "silero",
        path=os.getenv("VAD_DIR", "/opt/vad"),
        providers=["CPUExecutionProvider"],
        sess_options=options,
    )


def regions(signal, *, silence_ms=800, padding_ms=360):
    """Keep short pauses within an utterance and preserve context at its edges."""
    if len(signal) < RATE // 10:
        return
    probabilities = detector().process(signal, sample_rate=RATE)
    for start, end in probabilities.segment(
        min_silence_duration_ms=silence_ms,
        min_speech_duration_ms=100,
        speech_pad_ms=padding_ms,
        max_speech_duration_s=28,
    ):
        left, right = round(start * RATE), round(end * RATE)
        yield left, signal[left:right]
