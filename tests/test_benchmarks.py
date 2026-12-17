from collections import Counter

from benchmarks.score import errors, normalize, rates


def test_normalization_keeps_accents_and_numbers():
    assert normalize("ÅBEN! a\u030aben, Prešov-42.") == ["åben", "åben", "prešov", "42"]


def test_corpus_rates_weight_by_reference_length():
    first = Counter(errors("One", ""))
    second = Counter(errors("a b c d", "a b x d"))
    total = rates(first + second)
    assert total["wer"] == 40
    assert total["cer"] == 57.14
    assert total["deletions"] == total["substitutions"] == 1


def test_snapstart_duration_counts_restore_once():
    from benchmarks.cold import report

    stats = report(
        "RESTORE_REPORT Restore Duration: 900 ms\n"
        '{"cpuPart":"0xd40"}\n'
        "REPORT RequestId: id Duration: 2431.5 ms Billed Duration: 2452 ms "
        "Memory Size: 3538 MB Max Memory Used: 1789 MB "
        "Restore Duration: 900 ms Billed Restore Duration: 20 ms"
    )
    assert stats["workerMs"] == 3331.5
    assert stats["billedMs"] == 2452
    assert stats["restoreMs"] == 900
    assert stats["cpuPart"] == "0xd40"


def test_warm_report_and_standard_cold_report():
    from benchmarks.cold import report

    line = (
        "REPORT RequestId: id Duration: 1600 ms Billed Duration: 1600 ms "
        "Memory Size: 3072 MB Max Memory Used: 1789 MB"
    )
    assert report(line)["workerMs"] == 1600
    assert report(line + " Init Duration: 100 ms")["workerMs"] == 1700


def test_pooled_errors_cannot_cancel_across_recordings(tmp_path):
    import json

    from benchmarks.prepare import LANGUAGES
    from benchmarks.score import combined

    (tmp_path / "holdout").mkdir()
    for locale in LANGUAGES:
        for directory, ref, transcript in [
            (tmp_path, "one two", "one"),
            (tmp_path / "holdout", "three", "two three"),
        ]:
            (directory / f"{locale}.json").write_text(json.dumps({"reference": ref, "seconds": 1}))
            (directory / f"{locale}-test.json").write_text(json.dumps({"text": transcript}))

    result = combined("test", tmp_path)
    assert result["overall"]["wordErrors"] == 2 * len(LANGUAGES)
    assert result["overall"]["wer"] == 66.67


def test_prefetch_is_already_included_in_worker_time():
    from benchmarks.cold import report

    row = report(
        '{"prefetchSeconds": 2.5}\n'
        '{"loadSeconds": 1.5, "cpuPart": "0xd40"}\n'
        "REPORT RequestId: id Duration: 4200 ms Billed Duration: 5200 ms "
        "Memory Size: 3072 MB Max Memory Used: 1960 MB Init Duration: 1000 ms"
    )
    assert row["workerMs"] == 5200
    assert row["prefetchSeconds"] == 2.5 and row["loadSeconds"] == 1.5


def test_suppressed_initialization_does_not_count_as_warm():
    from benchmarks.summary import group_probes

    row = dict(initMs=0, restoreMs=0, memory=3072, billedMs=2000, workerMs=2000, clientMs=2300)
    groups = group_probes(
        [row, dict(row, loadSeconds=1.5, workerMs=5000, clientMs=15000, billedMs=5000)]
    )
    assert groups["warm"]["count"] == groups["cold"]["count"] == 1
    assert groups["cold"]["meanGBSeconds"] == 15
    assert groups["cold"]["under5sWorker"] == 0
    assert groups["cold"]["clientMs"]["max"] == 15000
    assert group_probes([row])["cold"] == {"count": 0}


def test_model_summary_counts_only_reported_timings():
    from benchmarks.summary import group_probes

    row = dict(initMs=1, restoreMs=0, memory=5307, billedMs=4500, workerMs=4500, clientMs=5050)
    cold = group_probes(
        [dict(row, loadSeconds=1.2, prefetchSeconds=2), dict(row, loadSeconds=1), row]
    )["cold"]
    assert cold["count"] == 3
    assert cold["loadSeconds"]["count"] == 2
    assert cold["loadSeconds"]["median"] == 1.1
    assert cold["prefetchSeconds"]["count"] == 1
    assert cold["workerMs"]["median"] == 4500


def test_inference_benchmark_excludes_first_call_and_decodes_once(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from benchmarks import inference

    clip = tmp_path / "clip.flac"
    clip.touch()
    decode = Mock(return_value=[(0, b"waveform")])
    monkeypatch.setattr(inference, "chunks", decode)
    monkeypatch.setattr(inference, "regions", lambda signal: [(0, signal)])
    monkeypatch.setattr(inference, "model", Mock())
    monkeypatch.setattr(inference, "recognize", Mock(return_value=Mock(text="hello")))
    monkeypatch.setattr(inference, "perf_counter", Mock(side_effect=[0, 3, 3, 9, 9, 10, 10, 12]))
    result = inference.measure(clip, 2)
    decode.assert_called_once()
    assert result["loadSeconds"] == 3
    assert result["firstInferenceSeconds"] == 6
    assert result["medianWarmSeconds"] == 1.5


def test_saved_amazon_comparison_requires_matching_recordings(tmp_path):
    import hashlib

    from benchmarks.score import LANGUAGES, saved_amazon

    files = {}
    for locale in LANGUAGES:
        path = tmp_path / f"{locale}.flac"
        path.write_bytes(locale.encode())
        files[locale] = hashlib.sha256(path.read_bytes()).hexdigest()
    scores = {"overall": {"wer": 7.14}}
    release = {"original": {"flacSha256": files, "batch": {"amazon": scores}}}
    assert saved_amazon({"original": tmp_path}, release) == scores
    (tmp_path / "en_us.flac").write_bytes(b"changed")
    assert saved_amazon({"original": tmp_path}, release) is None


def test_sweep_keeps_threads_and_cpu_parts_separate():
    from benchmarks.tuning import summarize_sweep

    base = dict(initMs=0, restoreMs=0, memory=3072, threads=2, workerMs=1200, billedMs=1200)
    rows = [
        dict(base, cpuPart="a", loadSeconds=1, workerMs=4900),
        dict(base, cpuPart="a"),
        dict(base, cpuPart="b", workerMs=2400, billedMs=2400),
        dict(base, threads=3, initMs=100, workerMs=5000),
    ]
    two, three = summarize_sweep(rows)
    assert two["coldUnder5s"] == 1
    assert two["medianWarmMs"] == 1800
    assert two["medianWarmGBSeconds"] == 5.4
    assert two["cpuParts"]["a"]["medianWarmMs"] == 1200
    assert two["cpuParts"]["b"]["medianColdMs"] is None
    assert three["coldUnder5s"] == 0
    assert three["medianWarmGBSeconds"] is None
