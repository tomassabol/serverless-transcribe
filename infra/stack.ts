import { ContainerImageBuild } from '@cdklabs/deploy-time-build';
import { CfnOutput, Duration, Size, Stack, StackProps } from 'aws-cdk-lib';
import { Platform } from 'aws-cdk-lib/aws-ecr-assets';
import { Architecture, DockerImageFunction } from 'aws-cdk-lib/aws-lambda';
import { SqsEventSource } from 'aws-cdk-lib/aws-lambda-event-sources';
import { LogGroup, RetentionDays } from 'aws-cdk-lib/aws-logs';
import { Construct } from 'constructs';
import { createApi } from './http';
import { createStorage } from './storage';
import { workerSettings } from './worker-settings';

export class TranscribeStack extends Stack {
  constructor(scope: Construct, id: string, props: StackProps) {
    super(scope, id, props);
    const { media, jobs, queue, failed } = createStorage(this);
    const image = new ContainerImageBuild(this, 'Runtime', {
      directory: 'service',
      platform: Platform.LINUX_ARM64,
      exclude: ['**/__pycache__', '**/*.pyc'],
    });
    const environment = {
      BUCKET: media.bucketName,
      JOB_TABLE: jobs.tableName,
      QUEUE_URL: queue.queueUrl,
    };
    const logGroup = (name: string) => new LogGroup(this, name, {
      retention: RetentionDays.TWO_WEEKS,
    });

    const logs = logGroup('WorkerLogs');
    const { memory, threads } = workerSettings(this);
    const worker = new DockerImageFunction(this, 'Worker', {
      code: image.toLambdaDockerImageCode({ cmd: ['worker.bootstrap.handle'] }),
      architecture: Architecture.ARM_64,
      description: `Serverless Transcribe worker with ${threads} ONNX threads at ${memory} MB`,
      memorySize: memory,
      ephemeralStorageSize: Size.mebibytes(2176),
      timeout: Duration.minutes(30),
      logGroup: logs,
      environment: {
        ...environment,
        ORT_THREADS: String(threads),
        ORT_SPIN_US: '0',
      },
    });
    media.grantRead(worker, 'audio/*');
    media.grantPut(worker, 'transcripts/*');
    media.grantReadWrite(worker, 'scratch/*');
    jobs.grantReadWriteData(worker);
    queue.grantSendMessages(worker);
    worker.addEventSource(new SqsEventSource(queue, { batchSize: 1, maxConcurrency: 5 }));

    const handler = new DockerImageFunction(this, 'JobsApi', {
      code: image.toLambdaDockerImageCode({ cmd: ['api.handler.handle'] }),
      architecture: Architecture.ARM_64,
      memorySize: 512,
      timeout: Duration.seconds(29),
      logGroup: logGroup('ApiLogs'),
      environment: { ...environment, WORKER: worker.functionName },
    });
    jobs.grantReadWriteData(handler);
    queue.grantSendMessages(handler);
    worker.grantInvoke(handler);
    media.grantRead(handler, 'audio/*');
    handler.addEventSource(new SqsEventSource(failed, { batchSize: 1 }));

    const api = createApi(this, handler);
    new CfnOutput(this, 'Endpoint', { value: api.apiEndpoint });
    new CfnOutput(this, 'Bucket', { value: media.bucketName });
    new CfnOutput(this, 'ApiName', { value: handler.functionName });
    new CfnOutput(this, 'WorkerMemoryMB', { value: String(memory) });
    new CfnOutput(this, 'InferenceThreads', { value: String(threads) });
    new CfnOutput(this, 'WorkerName', { value: worker.functionName });
    new CfnOutput(this, 'WorkerLogGroup', { value: logs.logGroupName });
  }
}
