"""Combine several seasons into multi-year statistics.

For each pixel, threshold and measure (days at/below, longest streak) it computes,
across the seasons FIRST..LAST:
  p25, median, p75    the middle half of winters ("typical range")
  spread              p75 - p25 (how variable winters are; stands in for std. dev.)
  worst               the most days / longest streak in any one winter
  winters_reached     how many winters had at least one night at/below the threshold
For coldest night: p25, median, p75, spread, worst (= lowest).

Seasons not yet processed are computed first (needs their data downloaded).

Usage:
    python summarize_years.py 2016 2025     # winters 2016-17 through 2025-26
"""
import sys

import numpy as np
import rioxarray  # noqa: F401
import xarray as xr

import config
from season_metrics import load_states, run_season, season_label


def range_label(first, last):
    return f"{season_label(first)}_to_{season_label(last)}"


def stale(path):
    """True if a saved per-season file was made with a different threshold list."""
    import rasterio
    with rasterio.open(path) as f:
        return f.count != len(config.THRESHOLDS_F)


def load_stack(first, last):
    """Per-season results as xarray with a 'season' dimension. Computes missing seasons."""
    states = None
    days, runs, cold = [], [], []
    for s in range(first, last + 1):
        lab = season_label(s)
        d = config.OUTPUT_DIR / lab
        files = [d / f"{v}_{lab}.tif" for v in ("days_below", "longest_run", "coldest_night_f")]
        if not all(f.exists() for f in files) or stale(files[0]):
            states = load_states() if states is None else states
            run_season(s, plots=False, states=states)
        da = [xr.open_dataarray(f, engine="rasterio").load() for f in files]
        da = [a.where(a != a.rio.nodata) if a.rio.nodata is not None else a for a in da]
        days.append(da[0]); runs.append(da[1]); cold.append(da[2].squeeze("band", drop=True))
    seasons = xr.Variable("season", list(range(first, last + 1)))
    return xr.concat(days, seasons), xr.concat(runs, seasons), xr.concat(cold, seasons)


def stats(stack, worst="max"):
    q = stack.quantile([0.25, 0.5, 0.75], dim="season")  # linear interpolation, like numpy
    out = dict(p25=q.sel(quantile=0.25, drop=True), median=q.sel(quantile=0.5, drop=True),
               p75=q.sel(quantile=0.75, drop=True))
    out["spread"] = out["p75"] - out["p25"]
    out["worst"] = stack.max("season") if worst == "max" else stack.min("season")
    return out


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    first, last = int(sys.argv[1]), int(sys.argv[2])
    days, runs, cold = load_stack(first, last)
    n = days.sizes["season"]

    out = config.OUTPUT_DIR / range_label(first, last)
    out.mkdir(parents=True, exist_ok=True)
    for name, stack in (("days_below", days), ("longest_run", runs)):
        for stat, da in stats(stack).items():
            da.rio.to_raster(out / f"{name}_{stat}.tif", compress="deflate")
    reached = (days > 0).sum("season").where(days.isel(season=0).notnull())
    reached.rio.to_raster(out / "winters_reached.tif", compress="deflate")
    for stat, da in stats(cold, worst="min").items():
        da.rio.to_raster(out / f"coldest_night_f_{stat}.tif", compress="deflate")
    print(f"Summarized {n} winters -> {out}")
    print("Multi-band files have one band per threshold:", config.THRESHOLDS_F)


if __name__ == "__main__":
    main()
