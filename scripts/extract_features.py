import argparse
import json
import logging
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.core.config import get_settings
from ml.features.extractor import extract_features_from_preprocessed

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract NDVI, NDBI, NDWI, and ML feature tensors.")
    parser.add_argument("--preprocessed-meta", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--patch-size", type=int, default=64)
    args = parser.parse_args()

    settings = get_settings()
    meta_path = Path(args.preprocessed_meta) if args.preprocessed_meta else settings.data_path / "processed" / "chennai" / "preprocessed_metadata.json"
    out_dir = Path(args.output_dir) if args.output_dir else settings.data_path / "features" / "chennai"

    result = extract_features_from_preprocessed(
        preprocessed_meta_path=meta_path,
        output_dir=out_dir,
        patch_size=args.patch_size,
    )
    logger.info("Feature extraction complete: %d scenes, split=%s", result["scene_count"], json.dumps(result["split_metadata"]))


if __name__ == "__main__":
    main()
