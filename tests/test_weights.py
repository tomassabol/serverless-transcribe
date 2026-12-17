import os
from unittest.mock import Mock

import pytest

import model
from worker import weights


def test_read_ahead_covers_the_entire_file_including_its_tail(tmp_path, monkeypatch):
    path = tmp_path / "encoder"
    path.write_bytes(b"0123456789")
    monkeypatch.setattr(weights, "BLOCK", 4)
    read = Mock(wraps=os.pread)
    monkeypatch.setattr(weights.os, "pread", read)
    assert weights.prefetch(path, readers=2) >= 0
    assert sorted(call.args[1:] for call in read.call_args_list) == [(4, 0), (4, 4), (4, 8)]
    assert path.read_bytes() == b"0123456789"


def test_failed_read_ahead_surfaces_error(tmp_path, monkeypatch):
    path = tmp_path / "encoder"
    path.write_bytes(b"encoder")
    monkeypatch.setattr(weights.os, "pread", Mock(side_effect=OSError("read failed")))
    with pytest.raises(OSError, match="read failed"):
        weights.prefetch(path)


def test_build_rejects_bad_encoder_digest(tmp_path, monkeypatch):
    from io import BytesIO

    monkeypatch.setattr(model, "urlopen", lambda *a, **kw: BytesIO(b"corrupt"))
    with pytest.raises(ValueError, match="Unexpected digest"):
        model.install(tmp_path, checksums={model.ENCODER: model.CHECKSUMS[model.ENCODER]})


def test_bootstrap_runs_read_ahead_once_then_reuses_handler(monkeypatch, tmp_path):
    import importlib
    import sys

    from worker import handler

    monkeypatch.setenv("MODEL_DIR", str(tmp_path))
    prefetch = Mock(return_value=0.25)
    monkeypatch.setattr(weights, "prefetch", prefetch)
    monkeypatch.setattr(handler, "handle", lambda event, context: event)
    try:
        boot = importlib.import_module("worker.bootstrap")
        assert boot.handle(1, None) == 1
        assert boot.handle(2, None) == 2
        prefetch.assert_called_once_with(tmp_path / model.ENCODER)
    finally:
        sys.modules.pop("worker.bootstrap", None)
