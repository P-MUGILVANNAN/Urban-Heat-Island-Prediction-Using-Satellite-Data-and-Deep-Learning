import argparse
import json
import logging
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.core.config import get_settings
from backend.app.core.database import SessionLocal
from backend.app.models import StudyArea
from ml.datasets.downloader import (
    check_restricted_credentials,
    download_era5_open_meteo,
    download_landsat_stac,
    download_sentinel2_stac,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download real satellite and climate datasets for a study area.")
    parser.add_argument("--study-area", default="Chennai Metropolitan Area", help="Study area name in DB")
    parser.add_argument("--source", choices=["landsat", "sentinel2", "era5", "all"], default="all")
    parser.add_argument("--start-date", default="2024-01-01")
    parser.add_argument("--end-date", default="2025-12-31")
    parser.add_argument("--max-cloud", type=float, default=20.0)
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()

    settings = get_settings()
    creds = check_restricted_credentials(settings)
    logger.info("Credential status: %s", json.dumps(creds))

    db = SessionLocal()
    try:
        area = db.query(StudyArea).filter(StudyArea.name == args.study_area).first()
        if not area:
            raise SystemExit(f"Study area '{args.study_area}' not found in database. Run scripts/seed_database.py first.")
        bbox = (area.min_lon, area.min_lat, area.max_lon, area.max_lat)
        center_lat, center_lon = area.center_lat, area.center_lon
    finally:
        db.close()

    base_out = Path(args.output_dir) if args.output_dir else settings.data_path / "raw" / "chennai"
    results = {}

    if args.source in ("landsat", "all"):
        logger.info("Downloading Landsat 8/9 C2 L2 scenes for %s...", args.study_area)
        results["landsat"] = download_landsat_stac(
            bbox_wgs84=bbox,
            start_date=args.start_date,
            end_date=args.end_date,
            output_dir=base_out / "landsat",
            max_cloud_cover=args.max_cloud,
            limit=args.limit,
        )

    if args.source in ("sentinel2", "all"):
        logger.info("Downloading Sentinel-2 L2A scenes for %s...", args.study_area)
        results["sentinel2"] = download_sentinel2_stac(
            bbox_wgs84=bbox,
            start_date=args.start_date,
            end_date=args.end_date,
            output_dir=base_out / "sentinel2",
            max_cloud_cover=args.max_cloud,
            limit=min(args.limit, 2),
        )

    if args.source in ("era5", "all"):
        logger.info("Downloading ERA5 climate observations for %s...", args.study_area)
        results["era5"] = download_era5_open_meteo(
            latitude=center_lat,
            longitude=center_lon,
            start_date=args.start_date,
            end_date=args.end_date,
            output_dir=base_out / "climate",
        )

    logger.info("Dataset download complete. Summary:\n%s", json.dumps({k: v.get("scene_count", v.get("row_count")) for k, v in results.items()}, indent=2))


if __name__ == "__main__":
    main()
