#!/usr/bin/env bash
# Deploy lambda_api.py as the DodgerWin-WinPrediction Lambda behind an HTTP API.
# Safe to re-run: the first run creates everything, later runs only update the code.
#
#   ./deploy_lambda.sh
#
# Prints the API URL at the end; the frontend uses it as VITE_API_BASE_URL.
set -euo pipefail

export AWS_PROFILE="${AWS_PROFILE:-dodger}"
export AWS_REGION="${AWS_REGION:-us-east-1}"
FUNCTION=DodgerWin-WinPrediction
ROLE=DodgerWin-WinPrediction-role
API_NAME=DodgerWin-WinPrediction-API
MODEL_ID="${BEDROCK_MODEL_ID:-amazon.nova-micro-v1:0}"
RUNTIME=python3.13
ORIGINS='["https://d3t48h47f4urny.cloudfront.net","http://localhost:5173"]'

cd "$(dirname "$0")"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUILD=$(mktemp -d)
trap 'rm -rf "$BUILD"' EXIT

echo "== Packaging"
pip install -q --target "$BUILD/pkg" --python-version 3.13 --only-binary=:all: \
  --platform manylinux2014_x86_64 "httpx>=0.28,<1" tzdata
cp kalshi_core.py mlb_core.py preview.py lambda_api.py "$BUILD/pkg/"
python3 - "$BUILD/pkg" "$BUILD/function.zip" <<'EOF'
import pathlib, sys, zipfile
src, out = pathlib.Path(sys.argv[1]), sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(src.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            z.write(f, f.relative_to(src))
EOF

echo "== IAM role"
if ! aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROLE" --output text --query Role.Arn \
    --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
  aws iam attach-role-policy --role-name "$ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  sleep 10  # new roles take a moment before Lambda can use them
fi
# Only the one model, so a bug can't run up a bill on a pricier one.
aws iam put-role-policy --role-name "$ROLE" --policy-name bedrock-invoke --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [{\"Effect\": \"Allow\", \"Action\": \"bedrock:InvokeModel\",
    \"Resource\": \"arn:aws:bedrock:$AWS_REGION::foundation-model/$MODEL_ID\"}]
}"
ROLE_ARN="arn:aws:iam::$ACCOUNT:role/$ROLE"

echo "== Lambda function"
ENV="Variables={BEDROCK_MODEL_ID=$MODEL_ID}"
if aws lambda get-function --function-name "$FUNCTION" >/dev/null 2>&1; then
  aws lambda update-function-code --function-name "$FUNCTION" \
    --zip-file "fileb://$BUILD/function.zip" --query LastModified --output text
  aws lambda wait function-updated-v2 --function-name "$FUNCTION"
  aws lambda update-function-configuration --function-name "$FUNCTION" \
    --environment "$ENV" --query LastModified --output text
else
  for attempt in 1 2 3 4 5; do  # retry while the new role propagates
    aws lambda create-function --function-name "$FUNCTION" --runtime "$RUNTIME" \
      --handler lambda_api.handler --role "$ROLE_ARN" --timeout 20 --memory-size 256 \
      --architectures x86_64 --environment "$ENV" \
      --zip-file "fileb://$BUILD/function.zip" --query FunctionArn --output text && break
    sleep 5
  done
fi
aws lambda wait function-active-v2 --function-name "$FUNCTION"
FUNCTION_ARN=$(aws lambda get-function --function-name "$FUNCTION" --query Configuration.FunctionArn --output text)

echo "== HTTP API"
API_ID=$(aws apigatewayv2 get-apis --query "Items[?Name=='$API_NAME'].ApiId | [0]" --output text)
if [ "$API_ID" = "None" ]; then
  API_ID=$(aws apigatewayv2 create-api --name "$API_NAME" --protocol-type HTTP \
    --target "$FUNCTION_ARN" --query ApiId --output text)
  aws lambda add-permission --function-name "$FUNCTION" --statement-id apigateway-invoke \
    --action lambda:InvokeFunction --principal apigateway.amazonaws.com \
    --source-arn "arn:aws:execute-api:$AWS_REGION:$ACCOUNT:$API_ID/*" >/dev/null
fi
aws apigatewayv2 update-api --api-id "$API_ID" --cors-configuration \
  "{\"AllowOrigins\":$ORIGINS,\"AllowMethods\":[\"GET\"],\"AllowHeaders\":[\"content-type\"],\"MaxAge\":3600}" >/dev/null
# Cap traffic so a runaway client can't run up Lambda or Bedrock costs.
aws apigatewayv2 update-stage --api-id "$API_ID" --stage-name '$default' \
  --default-route-settings ThrottlingBurstLimit=20,ThrottlingRateLimit=10 >/dev/null

URL=$(aws apigatewayv2 get-api --api-id "$API_ID" --query ApiEndpoint --output text)
echo
echo "API: $URL"
echo "Frontend: cd ../frontend && VITE_API_BASE_URL=$URL npm run deploy"
