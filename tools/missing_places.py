"""Places the code can't draw yet: every AI backdrop in the picture library (assets/library), most used first.

    uv run python tools/missing_places.py            # plain list
    uv run python tools/missing_places.py --md       # markdown (the GitHub run summary uses this on Mondays)

Each backdrop was made because a story needed a place none of the code-drawn places fit (see PLACES in
src/storyreel.py). The ones used most are the best next places to draw in code (src/sets.py).
"""
import json
import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "assets" / "library" / "pictures"


def rows():
    out = []
    for f in DIR.glob("*.json"):
        try:
            m = json.loads(f.read_text())
        except ValueError:
            continue
        if m.get("kind") == "backdrop":
            out.append((1 + int(m.get("used", 0)), m.get("last") or m.get("added", ""), f.stem, m.get("desc", "")))
    return sorted(out, key=lambda r: (-r[0], r[1]), reverse=False)


if __name__ == "__main__":
    md = "--md" in sys.argv
    rs = rows()
    if md:
        print("### Missing places (AI backdrops: draw the top ones in code next)\n")
        print("| uses | last used | id | place |\n|---:|---|---|---|")
        for n, last, pid, desc in rs:
            print(f"| {n} | {last} | `{pid}` | {desc[:90]} |")
        if not rs:
            print("| – | – | – | none yet: every story fitted a code-drawn place |")
    else:
        for n, last, pid, desc in rs:
            print(f"{n:3d}  {last:10s}  {pid:34s}  {desc[:80]}")
        if not rs:
            print("none yet: every story fitted a code-drawn place")
