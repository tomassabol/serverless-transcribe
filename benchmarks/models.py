"""Install a local benchmark model from the exact artifacts used in the comparison."""

import argparse
import hashlib
from pathlib import Path

from service.model import BASE, CHECKSUMS, VAD_BASE, VAD_FILES, install

LEGACY = "https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/resolve/36f28a2de19134f6ff12d6fe9da639041b92ae7f"
OLICORNE = "https://huggingface.co/Olicorne/parakeet-tdt-0.6b-v3-optimized-onnx/resolve/f005869a3306b471d234799717199cc0dfcf297e"
CANARY = "https://huggingface.co/istupakov/canary-1b-v2-onnx/resolve/fc7194ccbff20892af9c2b2cd34ce7e6fe0bcf6e"

MODELS = {
    "parakeet": {BASE: CHECKSUMS},
    "legacy": {
        LEGACY: {
            **CHECKSUMS,
            "encoder-model.int8.onnx": "6139d2fa7e1b086097b277c7149725edbab89cc7c7ae64b23c741be4055aff09",
            "decoder_joint-model.int8.onnx": "eea7483ee3d1a30375daedc8ed83e3960c91b098812127a0d99d1c8977667a70",
        }
    },
    "olicorne": {
        OLICORNE: {
            "config.json": "666903c76b9798caf2c210afd4f6cd60b08a8dbf9800ec8d7a3bc0d2148ac466",
            "vocab.txt": CHECKSUMS["vocab.txt"],
            "nemo128.onnx": CHECKSUMS["nemo128.onnx"],
        },
        f"{OLICORNE}/int8": {
            "encoder-model.int8.onnx": "019f798a42be5eee029d8591116308df8e8adf1f55a6292c15f1bd5583f04af4",
            "decoder_joint-model.int8.onnx": "e21a2ce74fb391c4463fd6972b68e2d5b0dedee3f026fdd88100f268f9f37ff7",
        },
    },
    "canary": {
        BASE: {"nemo128.onnx": CHECKSUMS["nemo128.onnx"]},
        CANARY: {
            "config.json": "38664aad1ec1a5784f559d67399db364bbebd7987b100bd57abd1f3bae060a5f",
            "vocab.txt": "2c9efe6104fd29522ea27ce0e3aef5d37c690af4e5a4232e643e23ca403ffea3",
            "encoder-model.int8.onnx": "7d4a57ff2b779680112519764e1f2f7cc615c006de9b731bc93b10a6b79e1dee",
            "decoder-model.int8.onnx": "feb2cf414fd7f791cc54d5921adea8121aa1cf07f1114de604b0ce186891d427",
        },
    },
}


def verified(path, checksum):
    if not path.is_file():
        return False
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest() == checksum


def prepare(directory, sources):
    for base, files in sources.items():
        missing = {name: sha for name, sha in files.items() if not verified(directory / name, sha)}
        if missing:
            install(directory, base, missing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=MODELS)
    args = parser.parse_args()
    prepare(Path("models/vad"), {VAD_BASE: VAD_FILES})
    prepare(Path("models", args.name), MODELS[args.name])
