"""Shared settings for the project. Change things here, not in the scripts."""
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"
TMIN_DIR = DATA_DIR / "tmin_pnw"          # cropped daily Tmin GeoTIFFs, one per day
BOUNDARY_DIR = DATA_DIR / "boundaries"    # state outlines (for masking + map borders)
OUTPUT_DIR = PROJECT_DIR / "output"

# PRISM's server sends an incomplete certificate chain; this bundle adds the
# missing intermediate certificate so HTTPS downloads verify correctly.
CA_INTERMEDIATE = PROJECT_DIR / "certs" / "ssl_com_intermediate.pem"
CA_BUNDLE = PROJECT_DIR / "certs" / "ca_bundle.pem"   # rebuilt on each download run

# PRISM daily data, 4 km grid. "us" = the lower-48 grid (the only option).
PRISM_URL = "https://services.nacse.org/prism/data/get/us/4km/tmin/{date}"

# Box around Oregon + Washington (degrees). A little padding so nothing on the
# border gets cut off; the exact state outlines are applied later as a mask.
BBOX = dict(west=-124.9, east=-116.4, south=41.9, north=49.1)
STATES = ["Oregon", "Washington"]

# A "season" runs Sep 1 -> May 31 and is named by the year it starts in:
# season 2025 = Sep 2025 through May 2026 ("2025-26").
SEASON_START = (9, 1)
SEASON_END = (5, 31)

# Thresholds in °F. A day counts if its low is AT OR BELOW the threshold.
THRESHOLDS_F = [40, 35, 32, 30, 28, 25, 20, 15, 10, 5, 0]


def f_to_c(f):
    return (f - 32) * 5 / 9
