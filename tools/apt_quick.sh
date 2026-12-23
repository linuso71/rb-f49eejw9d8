#!/usr/bin/env bash
# Install system packages on a GitHub machine without hanging: a stalled mirror normally costs 15-20 minutes.
# Everything is downloaded first with a time limit and retries; only then installed, so a retry never stops an install halfway.
set -uo pipefail
OPT=(-o Acquire::Retries=2 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 -o DPkg::Lock::Timeout=60)
for try in 1 2 3 4; do
  sudo timeout -k 5 60 apt-get "${OPT[@]}" update -qq
  if sudo timeout -k 5 100 apt-get "${OPT[@]}" install -y -qq --download-only "$@" > /dev/null; then
    sudo DEBIAN_FRONTEND=noninteractive apt-get "${OPT[@]}" install -y -qq "$@" > /dev/null && exit 0
  fi
  echo "packages: try $try stalled or failed, again"
  if [ "$try" = 2 ]; then      # the usual (Azure) mirror is still bad: use Ubuntu's own
    sudo sed -i 's#http://azure.archive.ubuntu.com#http://archive.ubuntu.com#g' /etc/apt/apt-mirrors.txt /etc/apt/sources.list /etc/apt/sources.list.d/* 2>/dev/null
  fi
  sleep 3
done
echo "packages could not be installed"; exit 1
