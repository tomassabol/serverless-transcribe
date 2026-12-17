from cost import estimates


def test_cost_skips_resumed_and_unrelated_requests():
    report = "REPORT RequestId: id\tBilled Duration: 10000 ms\tMemory Size: 4096 MB"
    events = [
        ("a", '{"audioSeconds": 300, "resumedAt": 0}'),
        ("b", '{"audioSeconds": 300, "resumedAt": 10}'),
        ("b", report),
        ("a", report),
        ("a", report),
    ]
    rows = list(estimates({"logStreamName": s, "message": line} for s, line in events))
    assert len(rows) == 1
    assert rows[0]["workerUSDPerAudioHour"] == 0.0064


def test_encoder_read_charged_once_and_only_on_cache_miss():
    report = "REPORT RequestId: id\tBilled Duration: 5000 ms\tMemory Size: 3072 MB"
    messages = [
        '{"loadSeconds": 2, "encoderCached": false}',
        '{"audioSeconds": 60}',
        report,
        '{"audioSeconds": 60}',
        report,
        '{"loadSeconds": 1, "encoderCached": true}',
        '{"audioSeconds": 60}',
        report,
    ]
    rows = list(
        estimates(({"logStreamName": "a", "message": line} for line in messages), paid_tmp_gb=2.5)
    )
    assert [row["encoderReadUSD"] for row in rows] == [0.0000036, 0, 0]
    assert [row["loadSeconds"] for row in rows] == [2, 0, 1]
    assert rows[0]["tmpUSD"] == 0.000000425


def test_snapstart_charges_only_billed_duration_and_no_extra_tmp():
    report = (
        "REPORT RequestId: id Duration: 1930 ms Billed Duration: 2000 ms "
        "Memory Size: 3072 MB Restore Duration: 900 ms Billed Restore Duration: 70 ms"
    )
    lines = ['{"audioSeconds": 300, "resumedAt": 0, "cpuPart": "0xd40"}', report]
    (row,) = estimates(({"logStreamName": "a", "message": line} for line in lines), paid_tmp_gb=0)
    assert row["billedSeconds"] == 2 and row["restoreReported"]
    assert row["tmpUSD"] == row["encoderReadUSD"] == 0
    assert row["workerUSD"] == 0.00008


def test_image_worker_bills_init_once_and_only_charges_for_extra_disk():
    messages = [
        '{"prefetchSeconds": 1.5}',
        '{"loadSeconds": 1.25, "cpuPart": "0xd40"}',
        '{"audioSeconds": 300, "resumedAt": 0, "cpuPart": "0xd40"}',
        "REPORT RequestId: id Duration: 5000 ms Billed Duration: 6000 ms Memory Size: 3072 MB Init Duration: 1000 ms",
    ]
    (row,) = estimates({"logStreamName": "a", "message": line} for line in messages)
    assert row["billedSeconds"] == 6 and row["initReported"]
    assert row["workerUSD"] == 0.00024
    assert row["tmpUSD"] == 0.0000003315 and row["encoderReadUSD"] == 0
