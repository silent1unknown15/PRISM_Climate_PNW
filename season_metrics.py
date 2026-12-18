"""Compute cold metrics for ONE season and draw maps.

For each grid cell and each threshold (°F):
  days_below    = number of days with low at or below the threshold (Sep-May)
  longest_run   = longest streak of consecutive days at or below the threshold
Also: coldest_night = the season's lowest Tmin (what USDA zones are built on).

Usage:
    python season_metrics.py 2025
    python season_metrics.py 2025 --point 45.52 -122.68    # also print values for one spot
"""
import argparse
import warnings
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
import rioxarray  # noqa: F401
import xarray as xr

import config
from download_prism import season_dates

STATES_URL = "https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_state_20m.zip"


def load_states():
    """Oregon + Washington outlines (US Census), downloaded once."""
    config.BOUNDARY_DIR.mkdir(parents=True, exist_ok=True)
    zpath = config.BOUNDARY_DIR / "us_states.zip"
    if not zpath.exists():
        zpath.write_bytes(requests.get(STATES_URL, timeout=120).content)
    states = gpd.read_file(zpath)
    return states[states["NAME"].isin(config.STATES)]


def load_season(season):
    """Stack the season's daily files into one (time, y, x) array, in °C."""
    files, times = [], []
    for d in season_dates(season):
        f = config.TMIN_DIR / f"tmin_{d:%Y%m%d}.tif"
        if f.exists():
            files.append(f)
            times.append(pd.Timestamp(d))
    expected = len(list(season_dates(season)))
    if len(files) < expected:
        print(f"WARNING: {expected - len(files)} days missing for this season; "
              f"run download_prism.py {season} again.")
    days = [xr.open_dataarray(f, engine="rasterio").squeeze("band", drop=True) for f in files]
    tmin = xr.concat(days, dim=pd.Index(times, name="time"))
    return tmin.where(tmin > -1000)  # PRISM marks "no data" with -9999


def longest_run(cold):
    """cold: boolean array (time, y, x). Returns the longest run of True per cell.

    Walks through the days one at a time keeping, for every cell, the length of
    the current streak and the best streak so far.
    """
    current = np.zeros(cold.shape[1:], dtype=np.int16)
    best = np.zeros_like(current)
    for day in cold:
        current = np.where(day, current + 1, 0)
        best = np.maximum(best, current)
    return best


def compute(tmin):
    vals = tmin.values
    valid = ~np.isnan(vals).all(axis=0)
    days_below, runs = [], []
    for t_f in config.THRESHOLDS_F:
        cold = vals <= config.f_to_c(t_f)  # NaN compares as False
        days_below.append(cold.sum(axis=0))
        runs.append(longest_run(cold))

    with np.errstate(invalid="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # ocean cells are all-NaN
        coldest_f = np.nanmin(vals, axis=0) * 9 / 5 + 32

    coords = dict(threshold_f=config.THRESHOLDS_F, y=tmin.y, x=tmin.x)
    dims = ("threshold_f", "y", "x")
    ds = xr.Dataset(
        dict(
            days_below=(dims, np.stack(days_below).astype("float32")),
            longest_run=(dims, np.stack(runs).astype("float32")),
            coldest_night_f=(("y", "x"), coldest_f),
        ),
        coords=coords,
    )
    ds = ds.where(valid)  # ocean / outside PRISM grid -> blank
    return ds.rio.write_crs(tmin.rio.crs)


def mask_to_states(ds, states):
    return ds.rio.clip(states.to_crs(ds.rio.crs).geometry, drop=True)


def plot_metric(ds, var, title, path, states):
    n = len(config.THRESHOLDS_F)
    ncols = min(5, n); nrows = -(-n // ncols)   # grid sized to the number of thresholds
    fig, axes = plt.subplots(nrows, ncols, figsize=(4.4 * ncols, 4.5 * nrows),
                             constrained_layout=True, squeeze=False)
    for ax in axes.flat[n:]:
        ax.set_visible(False)
    vmax = float(ds[var].max())
    for ax, t in zip(axes.flat, config.THRESHOLDS_F):
        im = ds[var].sel(threshold_f=t).plot(
            ax=ax, cmap="Blues", vmin=0, vmax=vmax, add_colorbar=False)
        states.boundary.plot(ax=ax, color="k", linewidth=0.6)
        ax.set_title(f"≤ {t}°F")
        ax.set_xlabel(""); ax.set_ylabel(""); ax.set_aspect("equal")
    fig.colorbar(im, ax=axes, shrink=0.8, label="days")
    fig.suptitle(title, fontsize=16)
    fig.savefig(path, dpi=120)
    plt.close(fig)


def plot_coldest(ds, title, path, states):
    fig, ax = plt.subplots(figsize=(10, 8), constrained_layout=True)
    ds["coldest_night_f"].plot(ax=ax, cmap="coolwarm", cbar_kwargs=dict(label="°F"))
    states.boundary.plot(ax=ax, color="k", linewidth=0.6)
    ax.set_title(title); ax.set_aspect("equal")
    fig.savefig(path, dpi=120)
    plt.close(fig)


def season_label(season):
    return f"{season}-{str(season + 1)[2:]}"


def run_season(season, plots=True, states=None):
    """Compute one season's metrics and save GeoTIFFs (and PNG maps if plots=True)."""
    label = season_label(season)
    states = load_states() if states is None else states
    tmin = load_season(season)
    print(f"{label}: loaded {tmin.sizes['time']} days on a {tmin.sizes['y']} x {tmin.sizes['x']} grid")

    ds = mask_to_states(compute(tmin), states)

    out = config.OUTPUT_DIR / label
    out.mkdir(parents=True, exist_ok=True)
    # GeoTIFFs open in QGIS; the multi-band files have one band per threshold (warmest first)
    for var in ["days_below", "longest_run", "coldest_night_f"]:
        ds[var].rio.to_raster(out / f"{var}_{label}.tif", compress="deflate")
    if plots:
        plot_metric(ds, "days_below", f"Days with low at/below threshold, Sep–May {label}",
                    out / "days_below.png", states)
        plot_metric(ds, "longest_run", f"Longest consecutive streak at/below threshold, Sep–May {label}",
                    out / "longest_run.png", states)
        plot_coldest(ds, f"Coldest night (°F), Sep–May {label}", out / "coldest_night.png", states)
    print(f"{label}: saved to {out}")
    return ds


def main():
    p = argparse.ArgumentParser()
    p.add_argument("season", type=int)
    p.add_argument("--point", nargs=2, type=float, metavar=("LAT", "LON"))
    args = p.parse_args()
    ds = run_season(args.season)

    if args.point:
        lat, lon = args.point
        cell = ds.sel(y=lat, x=lon, method="nearest")
        print(f"\nNearest grid cell to ({lat}, {lon}): ({float(cell.y):.3f}, {float(cell.x):.3f})")
        print(f"  coldest night: {float(cell.coldest_night_f):.1f}°F")
        print(f"  {'threshold':>9} {'days':>5} {'streak':>6}")
        for t in config.THRESHOLDS_F:
            c = cell.sel(threshold_f=t)
            print(f"  {t:>8}°F {int(c.days_below):>5} {int(c.longest_run):>6}")


if __name__ == "__main__":
    main()
