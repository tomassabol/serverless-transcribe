"""Time local model construction and recognition on predecoded speech."""

import argparse
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter

from service.worker.audio import RATE, chunks
from service.worker.recognition import model, recognize
from service.worker.speech import regions


def measure(path, runs):
    with path.open("rb") as source:
        utterances = [speech for _, signal in chunks(source, 30) for _, speech in regions(signal)]
    if not utterances:
        raise ValueError("The clip must contain speech")

    start = perf_counter()
    model()
    load = perf_counter() - start
    timings = []
    for _ in range(runs + 1):
        start = perf_counter()
        results = [recognize(speech) for speech in utterances]
        timings.append(perf_counter() - start)
        if not any(result.text for result in results):
            raise ValueError("The recognizer returned no text")

    return {
        "speechSeconds": sum(map(len, utterances)) / RATE,
        "loadSeconds": load,
        "firstInferenceSeconds": timings[0],
        "warmInferenceSeconds": timings[1:],
        "medianWarmSeconds": median(timings[1:]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--vad", type=Path, default=Path("models/vad"))
    parser.add_argument("--clip", type=Path, default=Path("benchmarks/data/probe.flac"))
    parser.add_argument("--threads", type=int, default=3)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if args.runs < 1 or args.threads < 1:
        parser.error("runs and threads must be positive")
    os.environ.update(
        MODEL_DIR=str(args.model.resolve()),
        VAD_DIR=str(args.vad.resolve()),
        ORT_THREADS=str(args.threads),
        ORT_SPIN_US="0",
    )
    print(json.dumps(measure(args.clip, args.runs)))


if __name__ == "__main__":
    main()
