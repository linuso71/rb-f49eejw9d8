"""Landscape (16:9) slide-deck videos: narrated PPT-style screens for YouTube long-form.

  uv run deck.py scripts/deck/goal-system.en.json            # full video -> out/<job>/final.mp4
  uv run deck.py scripts/deck/goal-system.en.json --stills   # every slide's finished look as PNG, no voice
  uv run deck.py scripts/deck/goal-system.en.json --only 5-9 # only slides 5..9 (quick test)
"""
import argparse
from pathlib import Path

from src import deck

ap = argparse.ArgumentParser()
ap.add_argument("script")
ap.add_argument("--stills", action="store_true")
ap.add_argument("--only", help="slide range, e.g. 3-7")
ap.add_argument("--out", help="output folder (default out/<date>-deck-...)")
a = ap.parse_args()
only = tuple(int(x) for x in a.only.split("-")) if a.only else None
if only and len(only) == 1:
    only = (only[0], only[0])
deck.make(Path(a.script), stills=a.stills, only=only, out_dir=Path(a.out) if a.out else None)
