"""Download PRISM daily minimum temperature for one or more seasons,
keeping only the Oregon/Washington area.

PRISM only serves whole-US files, so for each day we:
  download the zip -> crop to the OR/WA box -> save the small piece -> discard the rest.

Usage:
    python download_prism.py 2025            # season Sep 2025 - May 2026
    python download_prism.py 2011 2025       # every season from 2011-12 through 2025-26

Already-downloaded days are skipped, so it is safe to stop and re-run.
"""
import sys
import time
import zipfile
import tempfile
from datetime import date, timedelta
from pathlib import Path

import certifi
import requests
import rioxarray  # noqa: F401  (adds the .rio accessor to xarray)
import xarray as xr

import config


def season_dates(season):
    """All dates from Sep 1 of `season` through May 31 of the next year."""
    d = date(season, *config.SEASON_START)
    end = date(season + 1, *config.SEASON_END)
    while d <= end:
        yield d
        d += timedelta(days=1)


def download_day(d, session):
    out = config.TMIN_DIR / f"tmin_{d:%Y%m%d}.tif"
    if out.exists():
        return "skip"

    url = config.PRISM_URL.format(date=f"{d:%Y%m%d}")
    r = session.get(url, timeout=120)
    r.raise_for_status()
    if not r.content.startswith(b"PK"):  # not a zip -> PRISM sent an error message
        raise RuntimeError(f"{d}: unexpected response: {r.text[:200]}")

    with tempfile.TemporaryDirectory() as tmp:
        zpath = Path(tmp) / "day.zip"
        zpath.write_bytes(r.content)
        with zipfile.ZipFile(zpath) as z:
            z.extractall(tmp)
        # Newer PRISM files are GeoTIFF (.tif); older releases used .bil
        rasters = list(Path(tmp).glob("*.tif")) + list(Path(tmp).glob("*.bil"))
        if not rasters:
            raise RuntimeError(f"{d}: no raster found in zip")

        da = xr.open_dataarray(rasters[0], engine="rasterio").squeeze("band", drop=True)
        b = config.BBOX
        small = da.rio.clip_box(minx=b["west"], miny=b["south"], maxx=b["east"], maxy=b["north"]).load()
        small.rio.to_raster(out, compress="deflate")
    return "ok"


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    first = int(sys.argv[1])
    last = int(sys.argv[2]) if len(sys.argv) == 3 else first

    config.TMIN_DIR.mkdir(parents=True, exist_ok=True)
    # Standard trusted certificates + the intermediate PRISM's server forgets to send
    config.CA_BUNDLE.write_text(
        Path(certifi.where()).read_text() + config.CA_INTERMEDIATE.read_text())
    session = requests.Session()
    session.verify = str(config.CA_BUNDLE)
    session.headers["User-Agent"] = "hardiness-research-script"

    for season in range(first, last + 1):
        days = list(season_dates(season))
        print(f"Season {season}-{str(season + 1)[2:]}: {len(days)} days")
        for i, d in enumerate(days, 1):
            for attempt in range(3):
                try:
                    status = download_day(d, session)
                    break
                except Exception as e:  # network hiccup: wait and retry
                    print(f"  {d} failed ({e}); retrying...")
                    time.sleep(10 * (attempt + 1))
            else:
                print(f"  {d} FAILED after 3 tries; re-run later to fill it in")
                continue
            if status == "ok":
                time.sleep(1)  # be polite to PRISM's server
            if i % 30 == 0 or i == len(days):
                print(f"  {i}/{len(days)} done (through {d})")


if __name__ == "__main__":
    main()
