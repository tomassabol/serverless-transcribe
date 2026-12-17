from unittest.mock import Mock

import pytest
from benchmarks.sweep import temporary_worker


def test_temporary_worker_is_isolated_and_cleaned_up_on_error():
    client = Mock()
    source = {
        "Configuration": {
            "Role": "worker-role",
            "Environment": {"Variables": {"ORT_THREADS": "2", "ORT_SPIN_US": "0"}},
            "Architectures": ["arm64"],
            "EphemeralStorage": {"Size": 2176},
            "LoggingConfig": {"LogGroup": "worker-logs"},
        },
        "Code": {"ResolvedImageUri": "worker@sha256:digest"},
    }
    with pytest.raises(RuntimeError, match="probe failed"):
        with temporary_worker(client, source, 3538, 3) as name:
            raise RuntimeError("probe failed")
    created = client.create_function.call_args.kwargs
    assert created["FunctionName"] == name
    assert created["MemorySize"] == 3538
    assert created["Environment"]["Variables"] == {"ORT_THREADS": "3", "ORT_SPIN_US": "0"}
    assert source["Configuration"]["Environment"]["Variables"]["ORT_THREADS"] == "2"
    assert created["Timeout"] > 300
    assert created["Code"]["ImageUri"] == source["Code"]["ResolvedImageUri"]
    client.delete_function.assert_called_once_with(FunctionName=name)
