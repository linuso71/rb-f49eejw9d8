#!/usr/bin/env bash
# Creates .parler/ : an isolated venv with CPU-only PyTorch + Indic Parler-TTS (used by tools/parler_worker.py).
set -euo pipefail
cd "$(dirname "$0")/.."
uv venv -q --python 3.12 .parler
export VIRTUAL_ENV="$PWD/.parler"
CPU=https://download.pytorch.org/whl/cpu
uv pip install -q torch torchaudio --index-url "$CPU"
uv pip install -q "git+https://github.com/huggingface/parler-tts.git" soundfile
# parler-tts may pull GPU builds from PyPI; force the matching CPU builds back
V=$(.parler/bin/python -c "import torch;print(torch.__version__.split('+')[0])")
uv pip install -q --reinstall "torch==$V" torchaudio --index-url "$CPU"
uv pip install -q -U protobuf
.parler/bin/python -W ignore -c "import parler_tts, torch; print('Indic Parler ready, torch', torch.__version__)"
