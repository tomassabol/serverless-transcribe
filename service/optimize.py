"""Prepare Parakeet graphs in the ARM64 image, using the same runtime as inference."""

from pathlib import Path

import onnxruntime as ort

from model import ENCODER

DECODER = "decoder_joint-model.int8.onnx"
WEIGHTS = "encoder.weights"


def optimize(path):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    output = path.with_suffix(".optimized.onnx")
    options.optimized_model_filepath = str(output)
    if path.name == ENCODER:
        # Keep large initializers outside the protobuf so ORT can map them directly.
        options.add_session_config_entry(
            "session.optimized_model_external_initializers_file_name", WEIGHTS
        )
        options.add_session_config_entry(
            "session.optimized_model_external_initializers_min_size_in_bytes", "16384"
        )
    ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
    output.replace(path)


def prepare(directory):
    ort.disable_telemetry_events()
    for name in (ENCODER, DECODER):
        optimize(directory / name)
    if not (directory / WEIGHTS).stat().st_size:
        raise RuntimeError("Encoder weights were not exported")


if __name__ == "__main__":
    prepare(Path("/opt/model"))
