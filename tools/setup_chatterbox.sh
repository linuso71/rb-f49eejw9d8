#!/usr/bin/env bash
# Creates .chatterbox/ : isolated venv with CPU-only PyTorch + Chatterbox TTS (Resemble AI, MIT) for English voices.
set -euo pipefail
cd "$(dirname "$0")/.."
uv venv -q --python 3.11 .chatterbox
export VIRTUAL_ENV="$PWD/.chatterbox"
CPU=https://download.pytorch.org/whl/cpu
uv pip install -q "torch==2.6.0" "torchaudio==2.6.0" --index-url "$CPU"
uv pip install -q chatterbox-tts soundfile "setuptools<81"   # setuptools: perth watermarker needs pkg_resources
# chatterbox may pull GPU builds from PyPI; force the CPU builds back
uv pip install -q --reinstall "torch==2.6.0" "torchaudio==2.6.0" --index-url "$CPU"
.chatterbox/bin/python -W ignore -c "import chatterbox, torch; print('Chatterbox ready, torch', torch.__version__)"
