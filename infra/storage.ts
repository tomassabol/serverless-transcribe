import { Duration, RemovalPolicy } from 'aws-cdk-lib';
import { AttributeType, BillingMode, Table } from 'aws-cdk-lib/aws-dynamodb';
import { BlockPublicAccess, Bucket } from 'aws-cdk-lib/aws-s3';
import { Queue } from 'aws-cdk-lib/aws-sqs';
import { Construct } from 'constructs';

export function createStorage(scope: Construct) {
  const media = new Bucket(scope, 'Media', {
    blockPublicAccess: BlockPublicAccess.BLOCK_ALL,
    enforceSSL: true,
    removalPolicy: RemovalPolicy.RETAIN,
    lifecycleRules: [{ prefix: 'scratch/', expiration: Duration.days(2) }],
  });
  const jobs = new Table(scope, 'Jobs', {
    partitionKey: { name: 'name', type: AttributeType.STRING },
    billingMode: BillingMode.PAY_PER_REQUEST,
    removalPolicy: RemovalPolicy.RETAIN,
  });
  const failed = new Queue(scope, 'Failed', { retentionPeriod: Duration.days(14) });
  const queue = new Queue(scope, 'Pending', {
    visibilityTimeout: Duration.minutes(180),
    deadLetterQueue: { queue: failed, maxReceiveCount: 3 },
  });
  return { media, jobs, queue, failed };
}
