#!/usr/bin/env bash
# Checks what this Learner Lab allows for the website and writes the right
# frontend_mode into infra/terraform.tfvars.
set -uo pipefail
cd "$(dirname "$0")/.."
TFVARS=infra/terraform.tfvars
MODE=cloudfront

echo "1/2 CloudFront Origin Access Identity..."
OAI=$(aws cloudfront create-cloud-front-origin-access-identity \
  --cloud-front-origin-access-identity-config CallerReference="probe-$(date +%s)",Comment=smartswap-probe \
  --query CloudFrontOriginAccessIdentity.Id --output text 2>/tmp/oai.err)
if [ -n "$OAI" ] && [ "$OAI" != "None" ]; then
  ETAG=$(aws cloudfront get-cloud-front-origin-access-identity --id "$OAI" --query ETag --output text)
  aws cloudfront delete-cloud-front-origin-access-identity --id "$OAI" --if-match "$ETAG"
  echo "    allowed"
else
  echo "    NOT allowed: $(head -c 200 /tmp/oai.err)"; MODE=s3-website
fi

echo "2/2 CloudFront CreateDistribution (invalid request on purpose, nothing is created)..."
aws cloudfront create-distribution --distribution-config '{"CallerReference":"smartswap-probe","Comment":"probe","Enabled":false,"Origins":{"Quantity":1,"Items":[{"Id":"o1","DomainName":"probe.invalid","S3OriginConfig":{"OriginAccessIdentity":""}}]},"DefaultCacheBehavior":{"TargetOriginId":"does-not-exist","ViewerProtocolPolicy":"allow-all","CachePolicyId":"658327ea-f89d-4fab-a63d-7e88639e58f6"}}' >/tmp/cf.out 2>/tmp/cf.err
if grep -qi "AccessDenied\|not authorized" /tmp/cf.err; then
  echo "    NOT allowed"; MODE=s3-website
else
  echo "    allowed ($(grep -o '([A-Za-z]*)' /tmp/cf.err | head -1) is the expected validation error)"
fi

touch "$TFVARS"
sed -i '/^frontend_mode/d' "$TFVARS"
echo "frontend_mode = \"$MODE\"" >> "$TFVARS"
echo
echo "=> Website mode: $MODE   (saved in $TFVARS)"
cat "$TFVARS"
