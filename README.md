# Beyond Hardiness Zones: Cold Duration & Frequency in Oregon and Washington

USDA plant hardiness zones are based on one number: the average of each year's coldest night. That hides how *long* and how *often* it gets cold, which is what decides whether a plant survives. This project uses PRISM daily low temperatures to map, pixel by pixel across Oregon and Washington:

- **Days at or below** 40, 35, 32, 30, 28, 25, 20, 15, 10, 5 and 0 °F each winter (Sep 1 – May 31)
- **Longest streak** of consecutive nights at or below each threshold
- **Coldest night** of each winter (the basis of USDA zones, kept for comparison)

…and summarizes the last 10 winters (2016-17 to 2025-26) with the **median**, **25th / 75th percentile**, **spread** (75th − 25th), **worst winter**, and **number of winters that reached each threshold**.

## Browse the results

- **[Interactive 10-year map](https://silent1unknown15.github.io/PRISM_Climate_PNW/)**: pick a measure, statistic and threshold; hover or click any 4 km pixel for its numbers and a year-by-year chart.
- [Single winter, 2025-26](https://silent1unknown15.github.io/PRISM_Climate_PNW/2025-26.html)
- GeoTIFFs of the 10-year statistics are in [`docs/data/`](docs/data/) (open in QGIS or any GIS software). Multi-band files have one band per threshold, in the order 40, 35, 32, 30, 28, 25, 20, 15, 10, 5, 0 °F.

## Data

- Daily minimum temperature, 4 km grid: [PRISM Climate Group, Oregon State University](https://prism.oregonstate.edu)
- State boundaries: U.S. Census Bureau cartographic boundary files
- Basemaps: Esri

## Run it yourself

Requires [uv](https://docs.astral.sh/uv/) (it installs Python and the libraries).

    uv run python download_prism.py 2016 2025     # download winters 2016-17 .. 2025-26, cropped to OR/WA (~30 MB each)
    uv run python summarize_years.py 2016 2025    # per-winter metrics + 10-year statistics -> output/
    uv run python make_map.py 2016 2025           # interactive map -> output/.../map_*.html
    uv run python make_map.py 2025                # a single winter
    uv run python season_metrics.py 2025 --point 45.52 -122.68   # print one location's numbers
    uv run python build_site.py 2016 2025         # copy maps + GeoTIFFs into docs/ for GitHub Pages

## Files

- `config.py`: thresholds, region, season dates, folders
- `download_prism.py`: downloads each day from PRISM and keeps only the OR/WA area
- `season_metrics.py`: per-winter days below, longest streak and coldest night (GeoTIFF + PNG)
- `summarize_years.py`: multi-year statistics (GeoTIFF)
- `make_map.py`: builds the interactive HTML map (Leaflet)
- `build_site.py`: publishes the maps and GeoTIFFs to `docs/`

## Notes and limitations

- A night counts toward a threshold if its low is **at or below** it.
- Daily data only: the length of time spent below a threshold within a night isn't known.
- 4 km pixels can't capture backyard microclimates; snow cover (which insulates plants) isn't included.
- 10 winters is a short record, so percentiles and the "worst winter" are rough estimates.
- PRISM's download server omits an intermediate HTTPS certificate; `certs/ssl_com_intermediate.pem` supplies it.
- Some libraries are pinned to versions that still support macOS 13.

## License

Code: GNU GPL v3 (see [LICENSE](LICENSE)). PRISM data remain subject to the [PRISM terms of use](https://prism.oregonstate.edu/terms/); please credit the PRISM Climate Group, Oregon State University.
