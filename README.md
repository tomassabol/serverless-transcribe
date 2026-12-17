# Serverless Transcribe

Turn audio files into punctuated text, word timestamps and speech segments in your own AWS account. A Python worker runs [NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) on AWS Lambda Graviton. The model ships in the container image. Audio stays in your account, and the worker makes no calls to Amazon Transcribe or an external inference API.

Use **batch jobs** for recordings up to four hours or **synchronous requests** for clips up to 30 seconds. The IAM-authenticated API supports five Amazon Transcribe operations through a [boto3 adapter](scripts/client.py).

[Quick start](#quick-start) · [API](#api) · [Feature support](#amazon-transcribe-feature-support) · [Benchmarks](#benchmarks) · [Operations](#operations)

![Batch transcription in AWS. The client exchanges files with S3 and sends requests through API Gateway. The job Lambda queues work in SQS. A Graviton worker writes transcripts to S3 and updates DynamoDB.](docs/diagrams/batch.png)

[Editable Excalidraw source](docs/diagrams/batch.excalidraw) · [Full-size diagram](docs/diagrams/batch.png)

## Quick start

You'll need Node.js 22, Python 3.13, the AWS CLI and credentials for the account where you want to deploy. The TypeScript CDK app targets **eu-west-1** (Ireland). Deployment and transcription incur AWS charges.

### Deploy the stack

```sh
git clone https://github.com/tomassabol/serverless-transcribe.git
cd serverless-transcribe
npm ci
npm run build
```

If this account hasn't been bootstrapped for CDK in Ireland, run this once.

```sh
npx cdk bootstrap "aws://$(aws sts get-caller-identity --query Account --output text)/eu-west-1"
```

```sh
npm run deploy
```

CodeBuild builds the ARM64 image and publishes it to ECR. You can deploy without local Docker. CDK may warn about a 900-second limit during synthesis. The deployed batch worker uses a [30-minute timeout](https://aws.amazon.com/about-aws/whats-new/2026/11/aws-lambda-30-minute-ondemand-event-functions/).

### Transcribe a recording

Run these commands from the repository root, replacing `meeting.mp3` with your own file.

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install boto3==1.45.1
python scripts/transcribe.py meeting.mp3 --language en-US
```

The [CLI](scripts/transcribe.py) reads the stack outputs, uploads your recording, submits the job and polls until it finishes. It prints the transcript and its S3 URI. Both files stay in the stack bucket.

| S3 path | Contents |
| --- | --- |
| `audio/<job>.<ext>` | Original recording uploaded by the CLI |
| `transcripts/<job>/<run-id>.json` | Transcript, timed words, punctuation and speech segments |
| `scratch/<run-id>/` | Checkpoints for long jobs, set to expire after two days |

For a clip of **up to 30 seconds and 2 MiB**, send the bytes directly and print the text in one request.

```sh
python scripts/transcribe.py clip.wav --sync
```

The synchronous handler has 29 seconds to respond. Use batch mode if a cold start or a slow request could exceed that limit.

## API

Use the [client adapter](scripts/client.py) to sign requests for API Gateway with `execute-api`. Setting a custom endpoint alone leaves boto3's default `transcribe` signing name in place.

This example reads a short local WAV file and prints the words with their estimated start and end times.

```python
from pathlib import Path

from scripts.client import stack_outputs, transcribe_client

client = transcribe_client(stack_outputs()["Endpoint"])
response = client.transcribe_audio(Media={"MediaBytes": Path("clip.wav").read_bytes()})
results = response["TranscriptResponse"]["Results"]

print(results["Transcript"])
for item in results["Items"]:
    if "StartTime" in item:
        print(item["StartTime"], item["EndTime"], item["Content"])
```

### Formats and languages

Batch accepts WAV, FLAC, MP3, MP4, M4A, OGG and WebM. PyAV decodes the first audio stream to 16 kHz mono. Parakeet can transcribe speech in [supported languages](service/api/validation.py) without being told which language to use. The batch API still requires a `LanguageCode` label. The service echoes that label and does not report a detected language.

### Amazon Transcribe feature support

The [API handler](service/api/handler.py) accepts AWS JSON 1.1 at `POST /` and Smithy RPC v2 CBOR at `POST /service/Transcribe/operation/{operation}`. Unsupported fields return a validation error.

Of the 22 features below, **7 are implemented**, **1 is partial** and **14 are missing**. The five API operations support a subset of Amazon Transcribe request fields.

| Amazon Transcribe feature | Status | What the service does today |
| --- | --- | --- |
| `StartTranscriptionJob` | ✅ Implemented | Accepts a completed S3 upload up to 2 GiB and four hours. Requires a unique job name and `LanguageCode`. |
| `GetTranscriptionJob` | ✅ Implemented | Returns job status and, when available, the transcript URI or failure reason. |
| `ListTranscriptionJobs` | ✅ Implemented | Supports `Status`, `JobNameContains`, `MaxResults` and `NextToken`. Follow the token even if filtering leaves a page empty. |
| `DeleteTranscriptionJob` | ✅ Implemented | Removes a completed or failed job record. The recording and transcript stay in S3. |
| `TranscribeAudio` | ✅ Implemented | Accepts up to 30 seconds of audio via `MediaBytes` (2 MiB) or an S3 `MediaFileUri` (10 MiB). |
| S3 input and output | ✅ Implemented | Reads from `audio/` and writes batch transcripts to `transcripts/` in the stack bucket. |
| Word-level timestamps | ✅ Implemented | Returns estimated start and end times for words in both batch and synchronous results. |
| Standard JSON transcript | 🟡 Partial | Batch JSON includes text, timed words, punctuation and speech segments. Word alternatives omit confidence scores. |
| SRT and VTT subtitles | ❌ Missing | Batch jobs produce JSON only. |
| Channel identification | ❌ Missing | The worker mixes channels into one mono track. |
| Automatic language identification | ❌ Missing | Batch jobs return the supplied `LanguageCode`. The API does not accept `IdentifyLanguage`. |
| Vocabulary filtering | ❌ Missing | No word lists for masking, removing or tagging terms. |
| Custom vocabularies | ❌ Missing | No way to supply preferred terms or pronunciations. |
| Speaker diarization | ❌ Missing | Speech segments have timestamps but no speaker labels. |
| Multiple-language identification | ❌ Missing | No language labels for individual speech segments. |
| Confidence scores | ❌ Missing | Neither response format includes word confidence scores. |
| PII redaction | ❌ Missing | Transcripts can contain personal information in plain text. |
| `StartStreamTranscription` | ❌ Missing | Requests require a complete recording. There is no live audio endpoint. |
| Partial result stabilization | ❌ Missing | The API returns final transcripts only. |
| Custom language models | ❌ Missing | All requests use the same Parakeet model. |
| Call Analytics | ❌ Missing | No call analytics jobs or reports. |
| Medical transcription | ❌ Missing | No medical model or medical transcription API. |

### Reading batch results

`GetTranscriptionJob` returns `QUEUED`, `IN_PROGRESS`, `COMPLETED` or `FAILED`. Read `Transcript.TranscriptFileUri` on success or `FailureReason` on failure. A custom `OutputKey` must end in `.json` under `transcripts/` and can overwrite an existing object.

The [batch JSON](service/worker/transcript.py) contains the full text in `results.transcripts[0].transcript`, words and punctuation in `results.items`, and speech regions in `results.audio_segments`.

## Benchmarks

In Ireland, the default worker processed **34 minutes of speech in 2 minutes 42 seconds** across six sequential batch jobs, including queueing and polling. The estimated worker cost was **$0.01078 per audio hour**. This covers Lambda compute and temporary storage. API requests, queues, database operations, persistent storage, logging and builds cost extra.

| Measurement | Result |
| --- | ---: |
| Word error rate across 3,716 reference words | 11.46% |
| English / Danish / Slovak word error rate | 7.00% / 18.33% / 8.78% |
| Median cold worker time, including transcription | 4.65 s |
| Median cold round trip from a regional Lambda | 5.30 s |
| Median warm worker time, including transcription | 1.89 s |

The batch test used 180 Google FLEURS recordings of read speech. The latency test used the first 24 seconds of the English recording and invoked the worker directly. Of 14 cold calls, 11 finished in under five seconds at the worker and one did so including the round trip. CPU assignment affected both speed and cost.

[Benchmark methods and CPU comparisons](benchmarks/README.md) · [Raw measurements](benchmarks/results/worker-tuning.json)

## Operations

### Access

All callers share one job namespace and can submit any recording under `audio/`. Grant `execute-api:Invoke` only to trusted principals. The CLI needs `cloudformation:DescribeStacks`. Batch users also need S3 upload access under `audio/` and read access under `transcripts/`.

### Job processing

The job API records the input ETag in DynamoDB and queues a job reference. The worker checks the ETag before reading the audio. Silero detects speech, Parakeet transcribes it, and the worker writes the result before marking the job complete. SQS dispatches up to five batch jobs concurrently. If less than five minutes remain, the worker can save its progress and queue a continuation. A dead-letter handler marks jobs as failed after retries are exhausted.

### Worker settings

The default is 3,072 MB with two ONNX threads, on demand, without SnapStart or provisioned concurrency. CodeBuild [verifies the model files](service/model.py) and [optimizes the INT8 graphs](service/optimize.py) before packaging them. Warm workers reuse the loaded model.

Override memory and threads independently. Repeat overrides on subsequent deployments to keep them.

```sh
npm run deploy -- -c memory=3538 -c threads=2
```

### Removal

Run `npx cdk destroy ServerlessTranscribe` to remove the stack. The [storage policy](infra/storage.ts) retains the S3 bucket and DynamoDB table. Review those resources separately to avoid ongoing charges.

## Development

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
npm run build
npm test
npm run synth
```

To test a deployed stack, run `python scripts/smoke.py meeting.wav`. It checks the batch lifecycle and deletes its test objects after success. This uses billable AWS resources.

[Infrastructure](infra/) · [API](service/api/) · [Worker](service/worker/) · [Client tools](scripts/) · [Benchmarks](benchmarks/)

## Model credits

[NVIDIA Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) and [the pinned INT8 conversion](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/tree/743e48668fed59e6a048e6dfb00776385f4b9ee9) use [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The build optimizes the graphs and repackages the weights without retraining. [Silero VAD](https://github.com/snakers4/silero-vad) uses the [MIT license](service/SILERO-LICENSE.txt).
