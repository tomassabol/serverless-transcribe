"""Build small reproducible test recordings from Google FLEURS, CC BY 4.0."""

import io
import json
import os
import subprocess
import tarfile
from itertools import islice
from pathlib import Path

import av
import numpy as np

ROOT = Path("benchmarks/data")
HOLDOUT = os.getenv("FLEURS_HOLDOUT") == "1"
DATA = ROOT / "holdout" if HOLDOUT else ROOT
REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
LANGUAGES = {"en_us": "en-US", "da_dk": "da-DK", "sk_sk": "sk-SK"}
RATE = 16000
COUNT = 30


def download(lang, path, target, partial=False):
    if target.exists():
        return
    url = f"https://huggingface.co/datasets/google/fleurs/resolve/{REVISION}/data/{lang}/{path}"
    end = 49000000 if HOLDOUT else 24500000
    options = ["--range", f"0-{end}"] if partial else []
    partial_file = target.with_suffix(target.suffix + ".part")
    subprocess.run(
        ["curl", "-fsSL", "--retry", "3", *options, url, "-o", str(partial_file)], check=True
    )
    partial_file.replace(target)


def utterances(lang, count):
    tsv = DATA / f"{lang}.tsv"
    archive = DATA / f"{lang}.tar.gz"
    download(lang, "test.tsv", tsv)
    download(lang, "audio/test.tar.gz", archive, partial=True)
    records = {}
    for line in tsv.read_text().splitlines():
        key, name, reference, *_ = line.split("\t")
        records[name] = (key, reference)
    seen = set()
    with tarfile.open(archive, "r|gz") as source:
        for member in source:
            name = Path(member.name).name
            if name not in records or not member.isfile():
                continue
            key, reference = records[name]
            if key in seen:
                continue
            seen.add(key)
            with av.open(io.BytesIO(source.extractfile(member).read())) as clip:
                frames = [f.to_ndarray().ravel() for f in clip.decode(audio=0)]
            yield name, reference, np.concatenate(frames)
            if len(seen) == count:
                return
    raise RuntimeError(f"Too few clips for {lang}")


def save(path, signal, codec):
    with av.open(str(path), mode="w") as out:
        stream = out.add_stream(codec, rate=RATE)
        stream.cctx.layout = "mono"
        pcm = (np.clip(signal, -1, 1) * 32767).round().astype("<i2")
        frame = av.AudioFrame.from_ndarray(pcm[None, :], format="s16", layout="mono")
        frame.sample_rate = RATE
        out.mux(stream.encode(frame))
        out.mux(stream.encode(None))


def prepare(lang, count=COUNT):
    skip = COUNT if HOLDOUT else 0
    names, refs, audio = zip(*islice(utterances(lang, skip + count), skip, None))
    silence = np.zeros(RATE // 2, dtype=np.float32)
    signal = np.concatenate([part for clip in audio for part in (clip, silence)][:-1])
    if lang == "en_us":
        save(DATA / "probe.flac", signal[: 24 * RATE], "flac")
    save(DATA / f"{lang}.flac", signal, "flac")
    manifest = dict(clips=names, reference=" ".join(refs), seconds=len(signal) / RATE)
    (DATA / f"{lang}.json").write_text(json.dumps(manifest, ensure_ascii=False))
    print(lang, len(names), manifest["seconds"])


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True, parents=True)
    for locale in LANGUAGES:
        prepare(locale)
