from .resources import bucket, client

MAX_BYTES = 2 * 1024**3


def audio_key(uri):
    prefix = f"s3://{bucket()}/audio/"
    if not isinstance(uri, str) or not uri.startswith(prefix) or len(uri) <= len(prefix):
        raise ValueError(f"MediaFileUri must start with {prefix}")
    return uri.removeprefix(f"s3://{bucket()}/")


def inspect_audio(key, limit=MAX_BYTES):
    s3 = client("s3")
    try:
        meta = s3.head_object(Bucket=bucket(), Key=key)
    except s3.exceptions.ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] in (403, 404):
            raise ValueError("Audio object is missing or inaccessible") from error
        raise
    if not 0 < meta["ContentLength"] <= limit:
        raise ValueError(f"Audio must contain between 1 and {limit} bytes")
    return meta["ETag"]
