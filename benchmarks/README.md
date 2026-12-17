# Transcription benchmarks

[Service README](../README.md) · [Worker measurements](results/worker-tuning.json) · [Run the benchmarks](#run-in-aws) · [Experiment archive](#experiment-archive)

The default Python worker uses 3,072 MB and two ONNX threads. On December 16, 2026 in Ireland, it used 153.483 billed seconds for 2,053.38 seconds of audio. The live batch ran on CPU part `0xd40` with one cold job and five warm jobs. The estimated worker cost was $0.010778 per audio hour, 3.2% below the [unoptimized graph baseline](results/graph-optimization.json).

The regional latency test used a 24-second clip. It measured 14 cold and 46 warm invocations. All 11 cold calls on `0xd40` finished under five seconds at the worker. The three on `0xd0c` took a median of 7.03 seconds. Across both CPU types the cold median was 4.65 seconds at the worker and 5.30 seconds at the driver. Only one cold round trip finished in under five seconds.

## Choosing the default

The [short-clip sweep](sweep.py) ran 240 invocations across 16 combinations. At both 3,072 and 3,538 MB, two threads had the lowest median warm GB-seconds on each CPU type. The temporary workers started more slowly than the deployed worker. None of the 16 settings reached a five-second median cold call in that sweep.

We also measured nine full batch runs on fresh workers. Each processed the same six files in order with one cold call and five warm calls. These direct invocations include S3 and DynamoDB and bypass the API and queue. Lambda assigned the CPU type. Compare rows within a CPU group.

| CPU part | MB | Threads | Billed time | Worker cost / audio hour | Word error rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| `0xd40` | 3,072 | 2 | 157.685 s | $0.011074 | 11.46% |
| `0xd40` | 3,538 | 2 | 137.957 s | $0.011156 | 11.46% |
| `0xd40` | 3,538 | 3 | 140.234 s | $0.011340 | 11.46% |
| `0xd0c` | 3,072 | 2 | 263.795 s | $0.018525 | 11.65% |
| `0xd0c` | 3,072 | 3 | 313.516 s | $0.022017 | 11.65% |
| `0xd0c` | 3,538 | 2 | 237.440 s | $0.019200 | 11.65% |
| `0xd0c` | 4,096 | 2 | 234.926 s | $0.021989 | 11.65% |
| `0xd0c` | 4,096 | 3 | 212.596 s | $0.019899 | 11.65% |
| `0xd0c` | 5,307 | 3 | 180.408 s | $0.021874 | 11.65% |

At 3,072 MB, two threads gave the lowest observed batch cost on both CPU types. On `0xd40`, moving to 3,538 MB saved 19.7 seconds over six files but came in just above the cost ceiling. The difference is small enough that another run could reverse the order. No tested configuration on `0xd0c` met the cost ceiling. Both latency and cost depend on CPU assignment and image cache state.

### Pricing assumptions

The [Ireland Lambda price list](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSLambda/current/eu-west-1/index.json) gives $0.0000133334 per GB-second for on-demand ARM compute and $0.000000034 per GB-second for paid temporary storage. We multiplied billed seconds, including initialization, by the memory and disk rates and divided by audio hours. Each worker uses 1.625 GiB of paid temporary disk. Estimates exclude free tiers, discounts, invocation fees, the API Lambda, API Gateway, SQS, DynamoDB, logs, builds, media I/O and persistent storage.

## Recordings and scoring

The [fixture builder](prepare.py) reads the [Google FLEURS test split](https://huggingface.co/datasets/google/fleurs/tree/70bb2e84b976b7e960aa89f1c648e09c59f894dd) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It keeps the first recording of each sentence ID in archive order, separately for US English, Danish and Slovak. Sentences 1–30 form the original set and 31–60 form the holdout. The holdout was reserved for deployed evaluation. The split separates sentence IDs within each language. It does not guarantee different speakers.

Each file concatenates 30 recordings, with a half-second pause between them, into a 16 kHz mono FLAC. The results JSON includes audio SHA-256 digests and edit counts. No recordings or transcripts are checked in.

The [scorer](score.py) case-folds NFC text, splits on punctuation and whitespace, preserves accents and leaves numbers as written. WER divides insertions, deletions and substitutions by reference words. CER operates on characters after removing spaces. Pooled scores sum edit counts across files before division. File boundaries stay intact. These scores do not evaluate casing, punctuation or timestamp alignment.

## Run in AWS

**These commands incur AWS infrastructure charges.** Each set submits three jobs to your own API. The benchmark runner has no managed transcription path. Run from the repository root with the Python environment activated.

```sh
npm run benchmark
FLEURS_HOLDOUT=1 npm run benchmark
python -m benchmarks.score --both
python scripts/cost.py --minutes 30 > benchmarks/data/bills.jsonl
```

The cost script reads the worker's CloudWatch logs. Use an idle stack, allow time for log delivery and keep only the six bills for this run. The job collection time window can be adjusted with `--minutes`. Do not commit raw logs or request IDs.

For side-by-side runs, use `python -m benchmarks.run --label baseline` on one deployment and `python -m benchmarks.run --label candidate` on the other. Compare with `python -m benchmarks.score baseline candidate`. The default label is `worker`. Labels change output filenames only. The runner deletes successful test jobs and S3 objects after saving transcripts locally. Interrupted runs may require cleanup.

## Cold and warm calls

`python -m benchmarks.cold` sends the original 24-second English FLAC inline to the deployed worker in four bursts of eight concurrent requests. It uses the SDK's Lambda Invoke operation with the stack's `WorkerName` output. This bypasses API Gateway and SQS. A slow upload link may serialize requests. To reproduce the published measurements from inside Ireland, run the following command against each deployment.

```sh
python -m benchmarks.cold --regional --count 15 > benchmarks/data/probes.jsonl
python -m benchmarks.summary < benchmarks/data/probes.jsonl
```

The regional option creates and removes a temporary ARM64 driver Lambda with the API execution role. It needs `iam:PassRole` and permissions to create, inspect, invoke and delete functions. This test invokes the deployed worker **60 times** and can cause it to scale out. Use an idle stack. Keep the fixture local and run with `FLEURS_HOLDOUT` unset. The test only sends the public clip. No recognized text is saved in probe results.

A positive Lambda REPORT initialization or restore marks a cold invocation. The summarizer also recognizes first-time model load or read-ahead messages because Lambda may repeat initialization inside the invocation. This rule assumes every probe contains speech. Worker latency is the reported duration plus any explicit initialization and restore time. Read-ahead, model load and the billed subset of restore time are already included. The driver's `clientMs` spans the Invoke request and reading the response.

## Check the cost and latency targets

Run the regional command above after the six batch jobs. The [budget check](budget.py) verifies the set of six durations, a consistent memory allocation, and at least one cold observation. It uses the `readAhead` run in [the graph optimization comparison](results/graph-optimization.json) as the cost ceiling. Check the recording hashes and thread settings separately.

```sh
python -m benchmarks.budget benchmarks/data/bills.jsonl benchmarks/data/probes.jsonl
```

The benchmark uses two independent targets. A run meets the cost target if its estimated compute and paid temporary storage cost per audio hour is at most $0.01113573. The cold target requires median worker time below 5,000 ms on the 24-second probe. The client round trip is recorded separately.

### Compare memory and thread counts

The [sweep](sweep.py) creates 16 temporary ARM64 functions from the deployed image digest and uses the worker role and log group. Each receives three bursts of five direct invocations from the development machine. Four configurations can run concurrently. This uses 240 paid worker invocations and requires permission to pass the role and create, inspect, invoke and delete functions. No queue is attached to these functions.

```sh
python -m benchmarks.sweep > benchmarks/data/sweep.jsonl
python -m benchmarks.tuning < benchmarks/data/sweep.jsonl
```

The [worker data](results/worker-tuning.json) keeps these measurements separate from the regional probes. The sweep used a 240-second timeout for 24-second speech clips. The helper now uses 900 seconds so it can also run multi-minute batch tests. The initial short-timeout batch attempts triggered checkpointing and were excluded. The nine complete trials each used a fresh worker, six sequential SQS-shaped events and unique temporary job records. These trials include S3 and DynamoDB, bypassing HTTP and SQS. CPU assignment and image cache state varied. Compare within each CPU type. Each pooled score covers 3,716 reference words.

## Run the Python reference locally

From the repository root, activate a Python 3.13 environment and install the development dependencies. The following commands download public audio, the pinned Parakeet model and Silero. They use no AWS resources.

```sh
pip install -r requirements-dev.txt
python -m benchmarks.prepare
python -m benchmarks.models parakeet
python -m benchmarks.local --model models/parakeet --vad models/vad
```

The local runner reads complete files and skips Lambda read-ahead. To reproduce the build-time optimization, prepare a separate copy of the model on the target architecture with the same ONNX Runtime version. The optimizer replaces both graphs in that copy. Leave the installer directory intact for checksum verification.

```sh
cp -R models/parakeet models/prepared
PYTHONPATH=service python -c "from pathlib import Path; from optimize import prepare; prepare(Path('models/prepared'))"
```

Use `--model models/prepared` for the prepared copy. Local CPU and thread settings can change both latency and quantized predictions.

The [model installer](models.py) also accepts `legacy`, `olicorne` and `canary`. It checks SHA-256 digests and skips verified files. For another compatible export, point `--model` to a directory with its config, vocabulary, INT8 graphs and NeMo 128-feature preprocessor. Use `--canary` for text-only Canary or `--short-boundaries` to isolate the effect of segmentation. Each run replaces the local results under `benchmarks/data/`.

### Isolate recognition time

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m benchmarks.inference --model models/prepared
```

[The inference benchmark](inference.py) decodes the probe and detects speech once. It times model construction, the first recognition pass and five warm passes separately. Each pass covers 20.168 seconds of detected speech. Use `--threads` and `--runs` to change the default three threads and five warm passes.

## Local model selection

The December 16, 2026 screen used the original three recordings on a Mac with two ONNX intra-op threads. Each recording contained 30 sentences. The table shows local word error rates and pooled character error rate (CER). The deployed ARM64 results are in the [service README](../README.md#benchmarks). Quantized results can vary across CPUs.

| INT8 model and speech boundaries | English | Danish | Slovak | Pooled WER | CER |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Earlier Parakeet](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/tree/36f28a2de19134f6ff12d6fe9da639041b92ae7f), short padding | 8.62% | 27.25% | 14.86% | 17.00% | 7.32% |
| Earlier Parakeet, default padding | 8.15% | 25.88% | 14.02% | 16.11% | 6.70% |
| [Updated Parakeet](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/tree/743e48668fed59e6a048e6dfb00776385f4b9ee9), short padding | 7.23% | 18.57% | 9.68% | 11.91% | 4.57% |
| **Updated Parakeet, default padding** | **6.46%** | **17.96%** | **9.18%** | **11.28%** | **4.00%** |
| [Olicorne Parakeet](https://huggingface.co/Olicorne/parakeet-tdt-0.6b-v3-optimized-onnx/tree/f005869a3306b471d234799717199cc0dfcf297e), default padding | 6.00% | 18.42% | 9.02% | 11.23% | 4.13% |
| [Canary 1B v2](https://huggingface.co/istupakov/canary-1b-v2-onnx/tree/fc7194ccbff20892af9c2b2cd34ce7e6fe0bcf6e), default padding, text only | 6.62% | 14.92% | 8.01% | 9.92% | 4.21% |

The short setting uses 550 ms of silence and 240 ms of padding per side. The default uses 800 ms and 360 ms. The two Parakeet exports with these boundaries differed by one word error out of 1,906 reference words. The selected export had the lowest character error rate, uses the existing timestamp decoder and packages about 666 MB of encoder and decoder weights.

[Canary](https://huggingface.co/nvidia/canary-1b-v2) produced the fewest word errors. It received explicit source and target languages. The [ONNX export](https://huggingface.co/istupakov/canary-1b-v2-onnx#token-timestamps) needs another 722 MB alignment graph for token timestamps, bringing total INT8 model weights to about 1.77 GB. The screen only measured Canary text. [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) was reviewed but excluded from timing and accuracy tests because the pinned ONNX adapter returns text without the token times used by this service.

## Experiment archive

Each file records a separate experiment. Earlier experiments include saved Amazon Transcribe comparisons. The runner sends new jobs only to the deployed stack. Use `python -m benchmarks.score --both --saved-amazon` to read archived scores offline when the FLAC hashes match.

| Data | What was measured |
| --- | --- |
| [Worker tuning](results/worker-tuning.json) | Memory, thread counts, CPU variation and the default worker |
| [Graph optimization](results/graph-optimization.json) | Loading the original graphs (`readAhead`) versus graphs optimized at build time (`preparedGraphs`), including a comparison at equal memory |
| [Image read-ahead](results/image-read-ahead.json) | Python with bundled weights, the S3 encoder cache and Java with SnapStart |
| [SnapStart](results/snapstart.json) | Java snapshot restoration and Python cold starts |
| [Encoder cache](results/encoder-cache.json) | Storing the encoder in S3 versus bundling it in the Lambda image |
| [Model selection](results/model-selection.json) | Local model screen, revised speech boundaries and holdout accuracy |
| [Speech detection](results/speech-detection.json) | Initial worker and speech detection on the original recordings |

For historical logs, `scripts/cost.py --s3-cache` uses the 3 GiB disk profile and `--included-disk` uses 512 MiB. The default profile uses 2,176 MiB.
