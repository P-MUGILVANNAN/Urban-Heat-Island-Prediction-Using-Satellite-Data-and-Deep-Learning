import argparse
import json
import logging
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.core.config import get_settings
from ml.training.trainer import train_cnn_lstm_model

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Train Spatio-Temporal CNN-LSTM model for LST forecasting.")
    parser.add_argument("--dataset-npz", default=None)
    parser.add_argument("--checkpoint-dir", default=None)
    parser.add_argument("--sequence-length", type=int, default=3)
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    settings = get_settings()
    npz_path = Path(args.dataset_npz) if args.dataset_npz else settings.data_path / "features" / "chennai" / "feature_dataset.npz"
    ckpt_dir = Path(args.checkpoint_dir) if args.checkpoint_dir else settings.artifacts_path / "models" / "cnn_lstm"

    res = train_cnn_lstm_model(
        dataset_npz_path=npz_path,
        checkpoint_dir=ckpt_dir,
        sequence_length=args.sequence_length,
        epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.lr,
        device_str=args.device,
        seed=args.seed,
    )
    logger.info("CNN-LSTM Training complete: %s", json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
