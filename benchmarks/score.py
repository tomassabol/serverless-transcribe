"""Corpus error rates from paired transcripts, with no language-specific substitutions."""

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from .prepare import DATA, LANGUAGES, ROOT


def normalize(text):
    text = unicodedata.normalize("NFC", text).casefold()
    return re.findall(r"[^\W_]+", text)


def errors(reference, prediction):
    words = normalize(reference)
    heard = normalize(prediction)
    counts = Counter(op.tag for op in Levenshtein.editops(words, heard))
    return {
        "words": len(words),
        "substitutions": counts["replace"],
        "deletions": counts["delete"],
        "insertions": counts["insert"],
        "wordErrors": sum(counts.values()),
        "characters": len("".join(words)),
        "characterErrors": Levenshtein.distance("".join(words), "".join(heard)),
    }


def rates(counts):
    return dict(
        counts,
        wer=round(100 * counts["wordErrors"] / counts["words"], 2),
        cer=round(100 * counts["characterErrors"] / counts["characters"], 2),
    )


def score(system, directory=DATA):
    total = Counter()
    rows = {}
    for locale in LANGUAGES:
        source = json.loads((directory / f"{locale}.json").read_text())
        result = json.loads((directory / f"{locale}-{system}.json").read_text())
        counts = errors(source["reference"], result["text"])
        total.update(counts)
        rows[locale] = dict(
            rates(counts), seconds=source["seconds"], wallSeconds=result.get("wallSeconds")
        )
    return dict(rows, overall=rates(total))


def combined(system, root=ROOT):
    """Sum edits per recording to keep the boundary between test sets intact."""
    original = score(system, root)
    holdout = score(system, root / "holdout")
    result = {}
    for key in [*LANGUAGES, "overall"]:
        counts = {
            field: original[key][field] + holdout[key][field]
            for field in (
                "words",
                "wordErrors",
                "deletions",
                "substitutions",
                "insertions",
                "characters",
                "characterErrors",
            )
        }
        result[key] = rates(counts)
    return result


def saved_amazon(directories, archive):
    """Reuse recorded scores only for the exact same recordings."""
    for name, directory in directories.items():
        expected = archive[name]["flacSha256"]
        for locale in LANGUAGES:
            with (directory / f"{locale}.flac").open("rb") as source:
                if hashlib.file_digest(source, "sha256").hexdigest() != expected[locale]:
                    return None
    if len(directories) == 2:
        return archive["combined"]["amazon"]
    return archive[next(iter(directories))]["batch"]["amazon"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("systems", nargs="*", default=["worker"])
    parser.add_argument("--both", action="store_true", help="Pool edits over both sets")
    parser.add_argument(
        "--saved-amazon",
        action="store_true",
        help="Compare matching recordings with archived Amazon scores offline",
    )
    args = parser.parse_args()
    calculate = combined if args.both else score
    results = {s: calculate(s) for s in args.systems}
    if args.saved_amazon:
        archive = json.loads(
            Path(__file__).with_name("results").joinpath("graph-optimization.json").read_text()
        )
        sets = {"original": ROOT, "holdout": ROOT / "holdout"}
        selected = {k: path for k, path in sets.items() if args.both or path == DATA}
        baseline = saved_amazon(selected, archive)
        if baseline is None:
            print("Skipping saved Amazon scores because the FLAC hashes differ.", file=sys.stderr)
        else:
            results[f"amazon_saved_{archive['date']}"] = baseline
    print(json.dumps(results, indent=2))
