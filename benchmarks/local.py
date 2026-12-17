"""Screen a local ONNX export on the original fixtures using the worker's speech detector."""

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np
from service.worker.audio import RATE, chunks
from service.worker.recognition import model
from service.worker.speech import regions
from service.worker.transcript import segment

from .prepare import DATA, LANGUAGES
from .score import score


def transcribe(recognizer, locale, canary, segmentation):
    language = locale.split("_")[0] if canary else None
    parts = []
    with (DATA / f"{locale}.flac").open("rb") as source:
        for _, signal in chunks(source, 14400):
            for _, speech in regions(signal, **segmentation):
                if len(speech) < RATE // 2:
                    speech = np.pad(speech, (0, RATE // 2 - len(speech)))
                result = recognizer.recognize(speech, sample_rate=RATE, language=language)
                if not canary:
                    # Reject exports whose token times are incompatible with the worker.
                    segment(result, 0, len(speech) / RATE)
                parts.append(result.text)
    return " ".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="Local INT8 model directory")
    parser.add_argument(
        "--vad", type=Path, required=True, help="Directory containing silero_vad.onnx"
    )
    parser.add_argument(
        "--canary", action="store_true", help="Use explicit language and score text only"
    )
    parser.add_argument(
        "--short-boundaries", action="store_true", help="Use 550 ms silence and 240 ms padding"
    )
    args = parser.parse_args()
    segmentation = {"silence_ms": 550, "padding_ms": 240} if args.short_boundaries else {}
    os.environ.update(
        MODEL_DIR=str(args.model.resolve()), VAD_DIR=str(args.vad.resolve()), ENCODER_KEY=""
    )
    recognizer = model()
    for locale in LANGUAGES:
        start = time.monotonic()
        text = transcribe(recognizer, locale, args.canary, segmentation)
        result = {"text": text, "wallSeconds": round(time.monotonic() - start, 2)}
        (DATA / f"{locale}-local.json").write_text(json.dumps(result, ensure_ascii=False))
    print(json.dumps(score("local"), indent=2))


if __name__ == "__main__":
    main()
