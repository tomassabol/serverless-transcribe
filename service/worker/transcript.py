"""Translate Parakeet subword offsets to Transcribe words and punctuation."""

import re

TOKEN = re.compile(r"\w+(?:['’-]\w+)*|[^\w\s]")


def segment(result, start, end):
    raw = "".join(result.tokens)
    starts, ends = [], []
    for token, first, last in zip(
        result.tokens, result.timestamps, result.end_timestamps, strict=True
    ):
        starts.extend([min(end, start + first)] * len(token))
        ends.extend([min(end, start + last)] * len(token))
    words = []
    for match in TOKEN.finditer(raw):
        text = match.group()
        word = {"Content": text}
        if text[0].isalnum():
            word["StartTime"] = round(starts[match.start()], 3)
            word["EndTime"] = round(ends[match.end() - 1], 3)
        words.append(word)
    return {"text": result.text, "words": words, "start": start, "end": end}


def sync_results(segments):
    items = [word for part in segments for word in part["words"]]
    return {
        "Transcript": " ".join(part["text"] for part in segments if part["text"]),
        "Items": [dict(word, Id=i) for i, word in enumerate(items)],
    }


def batch_results(job, segments):
    items, audio_segments = [], []
    for part in segments:
        if not part["words"]:
            continue
        first = len(items)
        for word in part["words"]:
            item = {
                "id": len(items),
                "type": "punctuation",
                "alternatives": [{"content": word["Content"]}],
            }
            if "StartTime" in word:
                item.update(
                    type="pronunciation",
                    start_time=str(word["StartTime"]),
                    end_time=str(word["EndTime"]),
                )
            items.append(item)
        audio_segments.append(
            {
                "id": len(audio_segments),
                "transcript": part["text"],
                "start_time": str(round(part["start"], 3)),
                "end_time": str(round(part["end"], 3)),
                "items": list(range(first, len(items))),
            }
        )
    text = " ".join(part["text"] for part in segments if part["text"])
    return {
        "jobName": job["name"],
        "accountId": job["account"],
        "status": "COMPLETED",
        "results": {
            "transcripts": [{"transcript": text}],
            "items": items,
            "audio_segments": audio_segments,
        },
    }
