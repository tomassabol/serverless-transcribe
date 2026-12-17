import base64
import json
import os

from common.media import audio_key, inspect_audio
from common.resources import client

from .validation import language, only


def transcribe(data):
    only(data, "Media", "Language")
    if "Language" in data:
        language(data["Language"])
    media = data.get("Media")
    only(media, "MediaFileUri", "MediaBytes")
    if len(media) != 1:
        raise ValueError("Provide exactly one audio source")
    if "MediaFileUri" in media:
        key = audio_key(media["MediaFileUri"])
        job = {"input": key, "etag": inspect_audio(key, 10 * 1024**2)}
    else:
        audio = media["MediaBytes"]
        if isinstance(audio, str):
            audio = base64.b64decode(audio, validate=True)
        if not isinstance(audio, bytes) or not 0 < len(audio) <= 2 * 1024**2:
            raise ValueError("Inline media must be 1 byte to 2 MiB")
        job = {"bytes": base64.b64encode(audio).decode()}

    response = client("lambda").invoke(FunctionName=os.environ["WORKER"], Payload=json.dumps(job))
    if "FunctionError" in response:
        raise RuntimeError("Worker invocation failed")
    result = json.loads(response["Payload"].read())
    if "error" in result:
        raise ValueError(result["error"])
    return result
