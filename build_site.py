"""Copy the finished maps and 10-year GeoTIFFs into docs/, the folder GitHub Pages serves.

Usage:
    python build_site.py 2016 2025      # docs/index.html = 10-year map, plus a single-winter map per season
"""
import shutil
import sys

import config
from season_metrics import season_label
from summarize_years import range_label

DOCS = config.PROJECT_DIR / "docs"


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    first, last = int(sys.argv[1]), int(sys.argv[2])
    rng = range_label(first, last)
    src = config.OUTPUT_DIR / rng

    (DOCS / "data").mkdir(parents=True, exist_ok=True)
    shutil.copy(src / f"map_{rng}.html", DOCS / "index.html")
    for tif in sorted(src.glob("*.tif")):
        shutil.copy(tif, DOCS / "data" / tif.name)
    for s in range(first, last + 1):
        single = config.OUTPUT_DIR / season_label(s) / f"map_{season_label(s)}.html"
        if single.exists():
            shutil.copy(single, DOCS / f"{season_label(s)}.html")
    (DOCS / ".nojekyll").touch()   # tell GitHub Pages to serve files as-is
    print(f"docs/ updated from {src}")


if __name__ == "__main__":
    main()
