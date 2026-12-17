from types import SimpleNamespace

from worker.transcript import batch_results, segment, sync_results


def test_token_merging_and_global_time():
    result = SimpleNamespace(
        text="Good morning!",
        tokens=[" Good", " mor", "ning", "!"],
        timestamps=[0, 0.3, 0.5, 0.8],
        end_timestamps=[0.3, 0.5, 0.8, 0.9],
    )
    parts = [segment(result, 0, 1), segment(result, 1, 2)]
    batch = batch_results({"name": "sample", "account": "123"}, parts)["results"]
    assert batch["audio_segments"][1]["items"] == [3, 4, 5]
    assert batch["items"][4]["start_time"] == "1.3"
    assert batch["items"][4]["end_time"] == "1.8"
    assert batch["items"][5]["type"] == "punctuation"
    assert sync_results(parts)["Items"][4]["Content"] == "morning"
    assert sync_results(parts)["Transcript"] == "Good morning! Good morning!"
