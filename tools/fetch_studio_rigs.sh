#!/usr/bin/env bash
# Free character files of Blender Studio (CC-BY 4.0, (c) Blender Foundation | cloud.blender.org) -> out/_assets/blender_studio/
set -euo pipefail
cd "$(dirname "$0")/.."
D=out/_assets/blender_studio
get() {   # url file sha256
  mkdir -p "$(dirname "$D/$2")"
  [ -f "$D/$2" ] || curl -fsSL --retry 3 -o "$D/$2" "$1"
  echo "$3  $D/$2" | sha256sum -c --quiet
}
U=https://studio.blender.org/download-source/files
get $U/ec/a3/eca33a5611bd4ac174e6e03c4e5f4c7d-4.blend rain/rain_v3.4.blend b146bdfe74ead7d80468325a4fb410eb785b6a7c880ad39a69eafb52bf32784d
get $U/5f/5fe2b56638e96ce325e47b916524ded5/5fe2b56638e96ce325e47b916524ded5.blend jay/jay.blend 18383a3d25d68c6a91208e4240f2e4dfe67592739078f18b21cf257be91a8458
get $U/f0/18/f018ab9b9af1b33ce5ce1ae13fa7582b-6.zip snow/snow.zip debdba956af9d1897a57a26228f577723275116d753368718d9384a44aa45796
[ -d "$D/snow/Snow v4.3" ] || unzip -q "$D/snow/snow.zip" -d "$D/snow"
