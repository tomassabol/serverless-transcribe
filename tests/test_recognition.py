import importlib
import sys
from unittest.mock import Mock

import numpy as np
import onnxruntime as ort

import optimize
from worker import handler, recognition, weights


def test_prepared_graph_skips_runtime_optimization(monkeypatch):
    monkeypatch.setenv("ORT_THREADS", "3")
    monkeypatch.setenv("ORT_SPIN_US", "200")
    prepared = recognition.session_options(True)
    assert prepared.graph_optimization_level == ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    assert prepared.intra_op_num_threads == 3
    assert prepared.get_session_config_entry("session.intra_op.spin_duration_us") == "200"
    assert (
        recognition.session_options(False).graph_optimization_level
        != ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    )


def test_encoder_initializers_are_exported_at_build_time(tmp_path, monkeypatch):
    def save(source, sess_options, providers):
        from pathlib import Path

        assert providers == ["CPUExecutionProvider"]
        assert sess_options.graph_optimization_level == ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if Path(source).name == optimize.ENCODER:
            name = sess_options.get_session_config_entry(
                "session.optimized_model_external_initializers_file_name"
            )
            (tmp_path / name).write_bytes(b"weights")
        Path(sess_options.optimized_model_filepath).write_bytes(b"ready")

    monkeypatch.setattr(ort, "InferenceSession", save)
    optimize.prepare(tmp_path)
    assert (tmp_path / optimize.ENCODER).read_bytes() == b"ready"
    assert (tmp_path / optimize.DECODER).read_bytes() == b"ready"
    assert (tmp_path / "encoder.weights").read_bytes() == b"weights"


def test_read_ahead_targets_external_weights_once(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_DIR", str(tmp_path))
    path = tmp_path / "encoder.weights"
    path.touch()
    prefetch = Mock(return_value=0.25)
    monkeypatch.setattr(weights, "prefetch", prefetch)
    monkeypatch.setattr(handler, "handle", lambda event, context: event)
    try:
        boot = importlib.import_module("worker.bootstrap")
        assert boot.handle(1, None) == 1
        assert boot.handle(2, None) == 2
        prefetch.assert_called_once_with(path)
    finally:
        sys.modules.pop("worker.bootstrap", None)


def test_native_sample_rate_uses_one_waveform_and_preserves_timestamps(monkeypatch):
    result = object()
    recognizer = Mock()
    recognizer.asr.recognize_batch.return_value = iter([result])
    monkeypatch.setattr(recognition, "model", lambda: recognizer)
    signal = np.ones(6400, dtype=np.float32)
    assert recognition.recognize(signal) is result
    args, kwargs = recognizer.asr.recognize_batch.call_args
    samples, lengths = args
    assert samples.shape == (1, 8000)
    assert lengths.tolist() == [8000] and lengths.dtype == np.int64
    assert np.array_equal(samples[0, :6400], signal) and not samples[0, 6400:].any()
    assert kwargs == {"need_logprobs": False}
