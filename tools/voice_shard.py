"""Voice one share of a planned video's Indic Parler lines (GitHub split run, see .github/workflows/daily-story.yml).

    uv run python tools/voice_shard.py PLAN_DIR SHARD COUNT

PLAN_DIR/voice_jobs.json comes from `generate.py --plan-only PLAN_DIR`. This machine voices lines SHARD, SHARD+COUNT, ...
(after sorting by length, so every machine gets a fair mix of long and short lines) into out/_cache/voice/. The final
job collects every machine's files there; its normal voice step then finds all lines already made.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config, tts  # noqa: E402


def main(plan: Path, shard: int, count: int) -> None:
    jobs = json.loads((plan / "voice_jobs.json").read_text())
    jobs.sort(key=lambda j: -len(j["text"]))
    mine = jobs[shard::count]
    cache = config.OUT / "_cache" / "voice"
    cache.mkdir(parents=True, exist_ok=True)
    for j in mine:
        j["out"] = str(cache / j["out"])
    print(f"voice share {shard + 1}/{count}: {len(mine)} of {len(jobs)} lines")
    if mine and not tts.parler_batch(mine, cache):
        sys.exit(f"Indic Parler failed: {tts.parler_batch.error}")
    missing = [j["out"] for j in mine if not Path(j["out"]).exists()]
    if missing:
        sys.exit(f"{len(missing)} lines produced no audio")
    print(f"done: {len(mine)} lines in {cache}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]))
