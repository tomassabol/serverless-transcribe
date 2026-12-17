"""Read ahead from the immutable Lambda image without copying the model into /tmp."""

import os
import time
from concurrent.futures import ThreadPoolExecutor

BLOCK = 1024 * 1024


def prefetch(path, readers=8):
    """Populate the page cache with bounded concurrent reads while Python imports libraries."""
    start = time.monotonic()
    with path.open("rb") as source, ThreadPoolExecutor(max_workers=readers) as pool:

        def read(offset):
            os.pread(source.fileno(), BLOCK, offset)

        list(pool.map(read, range(0, path.stat().st_size, BLOCK)))
    return round(time.monotonic() - start, 4)
