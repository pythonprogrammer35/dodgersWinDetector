#!/usr/bin/env bash
# Build the frontend and publish it to S3 + CloudFront.
#
#   npm run deploy
#
# Override any of these with environment variables, e.g.
#   VITE_API_BASE_URL=https://xxxx.execute-api.us-east-1.amazonaws.com npm run deploy
set -euo pipefail

AWS_PROFILE="${AWS_PROFILE:-dodger}"
BUCKET="${BUCKET:-dodgerwin-frontend-189750306283}"
DISTRIBUTION_ID="${DISTRIBUTION_ID:-EVAYYPJYOOF1P}"
export AWS_PROFILE

cd "$(dirname "$0")/.."

npm run build

# Hashed assets never change, so cache them for a year; index.html must always be revalidated.
aws s3 sync dist/ "s3://$BUCKET" --delete --exclude index.html \
  --cache-control "public,max-age=31536000,immutable"
aws s3 cp dist/index.html "s3://$BUCKET/index.html" --cache-control "no-cache"

aws cloudfront create-invalidation --distribution-id "$DISTRIBUTION_ID" --paths "/*" \
  --query 'Invalidation.Id' --output text

echo "Deployed: https://d3t48h47f4urny.cloudfront.net"
