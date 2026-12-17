import { HttpApi, HttpMethod } from 'aws-cdk-lib/aws-apigatewayv2';
import { HttpIamAuthorizer } from 'aws-cdk-lib/aws-apigatewayv2-authorizers';
import { HttpLambdaIntegration } from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import { IFunction } from 'aws-cdk-lib/aws-lambda';
import { Construct } from 'constructs';

export function createApi(scope: Construct, handler: IFunction) {
  const api = new HttpApi(scope, 'Api', { defaultAuthorizer: new HttpIamAuthorizer() });
  api.addRoutes({
    path: '/',
    methods: [HttpMethod.POST],
    integration: new HttpLambdaIntegration('Json', handler),
  });
  api.addRoutes({
    path: '/service/Transcribe/operation/{operation}',
    methods: [HttpMethod.POST],
    integration: new HttpLambdaIntegration('Cbor', handler),
  });
  return api;
}
