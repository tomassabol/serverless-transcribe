"""Overlap read-ahead with imports, audio decoding and ONNX session creation."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .weights import prefetch


def initialize():
    directory = Path(os.getenv("MODEL_DIR", "/opt/model"))
    pool = ThreadPoolExecutor(max_workers=1)
    weights = directory / "encoder.weights"
    if not weights.is_file():
        weights = directory / "encoder-model.int8.onnx"
    pending = pool.submit(prefetch, weights)
    pool.shutdown(wait=False)

    from .handler import handle

    def invoke(event, context):
        nonlocal pending
        try:
            return handle(event, context)
        finally:
            # No barrier before inference. Join the one-off task before Lambda freezes.
            if pending is not None:
                try:
                    print(json.dumps({"prefetchSeconds": pending.result()}), flush=True)
                except OSError:
                    print('{"prefetchFailed": true}', flush=True)
                finally:
                    pending = None

    return invoke


handle = initialize()
