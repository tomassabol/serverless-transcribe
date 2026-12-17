"""Pin the recognizer artifacts for the image build and local tests."""

import hashlib
import shutil
import time
from pathlib import Path
from urllib.request import urlopen

ENCODER = "encoder-model.int8.onnx"
REVISION = "743e48668fed59e6a048e6dfb00776385f4b9ee9"
BASE = f"https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/resolve/{REVISION}"
CHECKSUMS = {
    "config.json": "7bca5613d27a6afbd685bc7fed04a216e75370c5e62db1d14dbd97bbdc8b29cd",
    "vocab.txt": "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d",
    "nemo128.onnx": "a9fde1486ebfcc08f328d75ad4610c67835fea58c73ba57e3209a6f6cf019e9f",
    "decoder_joint-model.int8.onnx": "f47653b884df8e3ff8fb8153140398c2e3cbc76ef90d1265e2051041e6822c2c",
    ENCODER: "e8d4ad9e39f32d3fa75d7b688bd125fb9e4e471f84ef633254d8407982c80642",
}


VAD_BASE = "https://huggingface.co/istupakov/silero-vad-onnx/resolve/4eb445749f1adca3812a6a971e870c7d344d733d"
VAD_FILES = {"silero_vad.onnx": "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31"}


def install(directory: Path, base=BASE, checksums=CHECKSUMS):
    directory.mkdir(exist_ok=True, parents=True)
    for name, checksum in checksums.items():
        path = directory / name
        for attempt in range(3):
            try:
                with urlopen(f"{base}/{name}", timeout=90) as response, path.open("wb") as target:
                    shutil.copyfileobj(response, target)
                with path.open("rb") as source:
                    if hashlib.file_digest(source, "sha256").hexdigest() != checksum:
                        raise ValueError(f"Unexpected digest for {name}")
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2**attempt)


if __name__ == "__main__":
    install(Path("/opt/model"))
    install(Path("/opt/vad"), VAD_BASE, VAD_FILES)
