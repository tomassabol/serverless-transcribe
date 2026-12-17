import { App } from 'aws-cdk-lib';
import { TranscribeStack } from './stack';

const app = new App();
new TranscribeStack(app, 'ServerlessTranscribe', {
  env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: 'eu-west-1' },
});
