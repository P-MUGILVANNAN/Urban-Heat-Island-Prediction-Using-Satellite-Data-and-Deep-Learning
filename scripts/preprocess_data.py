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
from ml.preprocessing.pipeline import preprocess_landsat_manifest

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Preprocess downloaded Landsat & climate datasets.")
    parser.add_argument("--study-area", default="Chennai Metropolitan Area")
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--climate-csv", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--grid-size", type=int, default=256)
    args = parser.parse_args()

    settings = get_settings()
    db = SessionLocal()
    try:
        area = db.query(StudyArea).filter(StudyArea.name == args.study_area).first()
        if not area:
            raise SystemExit(f"Study area '{args.study_area}' not found.")
        bbox = (area.min_lon, area.min_lat, area.max_lon, area.max_lat)
    finally:
        db.close()

    manifest_path = Path(args.manifest) if args.manifest else settings.data_path / "raw" / "chennai" / "landsat" / "landsat_manifest.json"
    climate_dir = settings.data_path / "raw" / "chennai" / "climate"
    climate_csv = Path(args.climate_csv) if args.climate_csv else next(climate_dir.glob("era5_climate_*.csv"), None)
    output_dir = Path(args.output_dir) if args.output_dir else settings.data_path / "processed" / "chennai"

    meta = preprocess_landsat_manifest(
        manifest_path=manifest_path,
        bbox_wgs84=bbox,
        output_dir=output_dir,
        climate_csv_path=climate_csv,
        grid_size=(args.grid_size, args.grid_size),
    )
    logger.info("Preprocessing complete: %d valid scenes.", len(meta["scenes"]))
    logger.info("Quality report:\n%s", json.dumps(meta["quality_report"], indent=2))


if __name__ == "__main__":
    main()
