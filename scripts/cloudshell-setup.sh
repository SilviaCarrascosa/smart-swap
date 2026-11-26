#!/usr/bin/env bash
# Prepares AWS CloudShell (inside the Learner Lab console) to deploy Smart Swap:
# installs Terraform in ~/bin and keeps the big provider files in /tmp
# (CloudShell's home folder is limited to 1 GB).
set -euo pipefail
VERSION=1.10.5
ARCH=$(uname -m); [ "$ARCH" = "aarch64" ] && ARCH=arm64 || ARCH=amd64
mkdir -p ~/bin
if ! ~/bin/terraform version >/dev/null 2>&1; then
  curl -sSLo /tmp/tf.zip "https://releases.hashicorp.com/terraform/${VERSION}/terraform_${VERSION}_linux_${ARCH}.zip"
  unzip -o -q /tmp/tf.zip -d ~/bin && rm /tmp/tf.zip
fi
grep -q 'TF_DATA_DIR' ~/.bashrc || cat >> ~/.bashrc <<'RC'
export PATH="$HOME/bin:$PATH"
export TF_DATA_DIR=/tmp/smartswap-terraform
RC
echo "Terraform $(~/bin/terraform version | head -1 | awk '{print $2}') ready."
echo "Now run:  source ~/.bashrc"
