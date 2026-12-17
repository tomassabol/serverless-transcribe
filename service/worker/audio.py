"""Decode incrementally and cut at quiet frames near the end of each window."""

import av
import numpy as np

RATE = 16000
WINDOW = 120 * RATE
FRAME = RATE // 50


def quiet_cut(samples):
    # Pick a 20 ms pause in the last four seconds of the window.
    tail = samples[WINDOW - 4 * RATE : WINDOW].reshape(-1, FRAME)
    energy = np.mean(tail * tail, axis=1)
    return WINDOW - 4 * RATE + (int(energy.argmin()) + 1) * FRAME


def samples(source):
    with av.open(source, options={"protocol_whitelist": "pipe"}) as container:
        if not container.streams.audio:
            raise ValueError("No audio stream")
        resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)
        for frame in container.decode(audio=0):
            for mono in resampler.resample(frame):
                yield mono.to_ndarray().ravel()
        for mono in resampler.resample(None):
            yield mono.to_ndarray().ravel()


def chunks(source, max_seconds, resume=0):
    pending, count, offset = [], 0, 0
    for block in samples(source):
        pending.append(block)
        count += len(block)
        if offset + count > max_seconds * RATE:
            raise ValueError(f"Audio exceeds {max_seconds} seconds")
        if count < WINDOW:
            continue
        buffer = np.concatenate(pending)
        cut = quiet_cut(buffer)
        if offset + cut > resume:
            skip = max(0, resume - offset)
            yield offset + skip, buffer[skip:cut]
        offset += cut
        pending, count = [buffer[cut:]], len(buffer) - cut
    if not offset and not count:
        raise ValueError("Audio is empty")
    if count and offset + count > resume:
        skip = max(0, resume - offset)
        yield offset + skip, np.concatenate(pending)[skip:]
