import json
import os
import time
from functools import cache
from pathlib import Path

import numpy as np
import onnx_asr
import onnxruntime as ort

from .audio import RATE


def cpu_part():
    try:
        with open("/proc/cpuinfo") as info:
            for line in info:
                if line.startswith("CPU part"):
                    return line.split(":")[-1].strip()
    except OSError:
        pass
    return "unknown"


def session_options(prepared):
    options = ort.SessionOptions()
    options.intra_op_num_threads = int(os.getenv("ORT_THREADS", "2"))
    options.inter_op_num_threads = 1
    if prepared:
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    # Limit how long helper threads busy-wait between short encoder operations.
    spin = int(os.getenv("ORT_SPIN_US", "200"))
    options.add_session_config_entry("session.intra_op.allow_spinning", "1" if spin else "0")
    options.add_session_config_entry("session.intra_op.spin_duration_us", str(spin))
    options.add_session_config_entry("session.intra_op.spin_backoff_max", "8")
    return options


@cache
def model():
    started = time.monotonic()
    ort.disable_telemetry_events()
    directory = Path(os.getenv("MODEL_DIR", "/opt/model"))
    options = session_options((directory / "encoder.weights").is_file())
    recognizer = onnx_asr.load_model(
        path=directory,
        quantization="int8",
        providers=["CPUExecutionProvider"],
        sess_options=options,
    ).with_timestamps()
    print(
        json.dumps(
            {
                "loadSeconds": time.monotonic() - started,
                "threads": options.intra_op_num_threads,
                "cpuPart": cpu_part(),
            }
        ),
        flush=True,
    )
    return recognizer


def recognize(signal):
    if len(signal) < RATE // 2:
        signal = np.pad(signal, (0, RATE // 2 - len(signal)))
    # PyAV already provides a single 16 kHz waveform. Skip resampling and the
    # confidence calculation, retaining the transducer's token timestamps.
    lengths = np.array([len(signal)], dtype=np.int64)
    (result,) = model().asr.recognize_batch(signal[None, :], lengths, need_logprobs=False)
    return result
