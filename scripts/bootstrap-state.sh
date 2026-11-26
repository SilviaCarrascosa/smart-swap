#!/usr/bin/env bash
# Creates the S3 bucket for the Terraform state (once per Learner Lab account)
# and writes infra/backend.hcl. Requires AWS credentials of the Learner Lab.
set -euo pipefail
REGION="${AWS_REGION:-us-east-1}"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET="smartswap-tfstate-${ACCOUNT}"
if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION"
  aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
  aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
fi

# App buckets are created here (not by Terraform) because the Learner Lab
# blocks s3:GetBucketObjectLockConfiguration, which Terraform's bucket resource reads.
ENVIRONMENT="${ENVIRONMENT:-dev}"
for kind in data web; do
  B="smartswap-${ENVIRONMENT}-${kind}-${ACCOUNT}"
  if ! aws s3api head-bucket --bucket "$B" 2>/dev/null; then
    aws s3api create-bucket --bucket "$B" --region "$REGION" >/dev/null && echo "Created bucket $B"
  fi
done

cat > "$(dirname "$0")/../infra/backend.hcl" <<HCL
bucket       = "${BUCKET}"
key          = "smart-swap/terraform.tfstate"
region       = "${REGION}"
use_lockfile = true
encrypt      = true
HCL
echo "State bucket: ${BUCKET}  ->  infra/backend.hcl written"
