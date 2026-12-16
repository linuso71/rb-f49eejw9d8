#!/usr/bin/env bash
# Creates .parler/ : an isolated venv with CPU-only PyTorch + Indic Parler-TTS (used by tools/parler_worker.py).
set -euo pipefail
cd "$(dirname "$0")/.."
uv venv -q --python 3.12 .parler
export VIRTUAL_ENV="$PWD/.parler"
CPU=https://download.pytorch.org/whl/cpu
# pinned: torch 2.16 removed torch.jit.script, which parler-tts' audio codec (descript-audio-codec) still uses
TORCH=2.15.0
TORCHAUDIO=2.11.1
uv pip install -q "torch==$TORCH" "torchaudio==$TORCHAUDIO" --index-url "$CPU"
uv pip install -q "git+https://github.com/huggingface/parler-tts.git" soundfile
# parler-tts may pull GPU / newer builds from PyPI; force the pinned CPU builds back
uv pip install -q --reinstall "torch==$TORCH" "torchaudio==$TORCHAUDIO" --index-url "$CPU"
uv pip install -q -U protobuf
.parler/bin/python -W ignore -c "import parler_tts, torch; print('Indic Parler ready, torch', torch.__version__)"
