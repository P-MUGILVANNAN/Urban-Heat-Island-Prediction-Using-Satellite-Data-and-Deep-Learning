import argparse
import json
import logging
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.core.config import get_settings
from ml.evaluation.evaluator import evaluate_checkpoint

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate all trained UHI models on held-out test split.")
    parser.add_argument("--dataset-npz", default=None)
    parser.add_argument("--models-dir", default=None)
    args = parser.parse_args()

    settings = get_settings()
    npz_path = Path(args.dataset_npz) if args.dataset_npz else settings.data_path / "features" / "chennai" / "feature_dataset.npz"
    models_dir = Path(args.models_dir) if args.models_dir else settings.artifacts_path / "models"

    candidates = [
        ("random_forest", models_dir / "baseline" / "baseline_rf.joblib"),
        ("cnn", models_dir / "cnn" / "cnn_best.pt"),
        ("cnn_lstm", models_dir / "cnn_lstm" / "cnn_lstm_best.pt"),
    ]
    results = {}
    for arch, ckpt in candidates:
        if ckpt.exists():
            metrics = evaluate_checkpoint(arch, ckpt, npz_path)
            results[arch] = {k: v for k, v in metrics.items() if k != "details"}
        else:
            results[arch] = "Not Trained"

    logger.info("Evaluation Comparison:\n%s", json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
