import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy.orm import Session

from backend.app.core.database import Base, SessionLocal, engine
from backend.app.core.security import hash_password
from backend.app.models import (
    ModelConfiguration,
    Role,
    StudyArea,
    SystemSetting,
    User,
)


def seed_database(db: Session) -> None:
    # 1. Roles
    roles_data = [
        {"name": "admin", "description": "System administrator with full dataset, training, evaluation, and user management access."},
        {"name": "user", "description": "Researcher / end-user with access to predictions, GIS maps, environmental analysis, and reports."},
    ]
    role_map = {}
    for r in roles_data:
        role = db.query(Role).filter(Role.name == r["name"]).first()
        if not role:
            role = Role(**r)
            db.add(role)
            db.flush()
        role_map[r["name"]] = role

    # 2. Default Admin & Researcher Accounts (credentials configurable via env)
    admin_email = os.getenv("SEED_ADMIN_EMAIL", "admin@uhi-research.org")
    admin_password = os.getenv("SEED_ADMIN_PASSWORD", "Admin@UHI2026!")
    if not db.query(User).filter(User.email == admin_email).first():
        db.add(
            User(
                email=admin_email,
                username="admin",
                full_name="UHI System Administrator",
                hashed_password=hash_password(admin_password),
                role_id=role_map["admin"].id,
                is_active=True,
                is_verified=True,
            )
        )

    user_email = os.getenv("SEED_USER_EMAIL", "researcher@uhi-research.org")
    user_password = os.getenv("SEED_USER_PASSWORD", "Research@UHI2026!")
    if not db.query(User).filter(User.email == user_email).first():
        db.add(
            User(
                email=user_email,
                username="researcher",
                full_name="Climate Researcher",
                hashed_password=hash_password(user_password),
                role_id=role_map["user"].id,
                is_active=True,
                is_verified=True,
            )
        )

    # 3. Study Area: Chennai, Tamil Nadu, India (stored in DB, not hardcoded in processing)
    chennai_name = "Chennai Metropolitan Area"
    if not db.query(StudyArea).filter(StudyArea.name == chennai_name).first():
        # Bounding box covering Greater Chennai (12.83N - 13.23N, 80.10E - 80.32E)
        min_lat, max_lat = 12.83, 13.23
        min_lon, max_lon = 80.10, 80.32
        wkt_poly = (
            f"POLYGON(({min_lon} {min_lat}, {max_lon} {min_lat}, "
            f"{max_lon} {max_lat}, {min_lon} {max_lat}, {min_lon} {min_lat}))"
        )
        db.add(
            StudyArea(
                name=chennai_name,
                city="Chennai",
                state="Tamil Nadu",
                country="India",
                crs="EPSG:4326",
                min_lat=min_lat,
                max_lat=max_lat,
                min_lon=min_lon,
                max_lon=max_lon,
                center_lat=(min_lat + max_lat) / 2.0,
                center_lon=(min_lon + max_lon) / 2.0,
                area_km2=1189.0,
                boundary_geom=wkt_poly,
                reference_bbox={
                    "description": "Peri-urban vegetated/agricultural reference zone west of Chennai (Sriperumbudur/Chembarambakkam belt)",
                    "min_lat": 12.92,
                    "max_lat": 13.02,
                    "min_lon": 79.96,
                    "max_lon": 80.06,
                },
                description="Primary research study area for Urban Heat Island analysis in Chennai, Tamil Nadu, India.",
                is_active=True,
            )
        )

    # 4. Default Model Configurations
    model_configs = [
        {
            "name": "Baseline-RandomForest",
            "architecture": "random_forest",
            "task_type": "spatial_estimation",
            "in_channels": 6,
            "sequence_length": 1,
            "prediction_horizon_days": 0,
            "hyperparameters_json": {"n_estimators": 100, "max_depth": 16, "random_state": 42},
            "is_deployed": False,
        },
        {
            "name": "CNN-Spatial-LST",
            "architecture": "cnn",
            "task_type": "spatial_estimation",
            "in_channels": 6,
            "sequence_length": 1,
            "prediction_horizon_days": 0,
            "hyperparameters_json": {"base_channels": 32, "learning_rate": 0.001, "batch_size": 8, "epochs": 25},
            "is_deployed": False,
        },
        {
            "name": "CNN-LSTM-Temporal",
            "architecture": "cnn_lstm",
            "task_type": "temporal_forecasting",
            "in_channels": 6,
            "sequence_length": 3,
            "prediction_horizon_days": 16,
            "hyperparameters_json": {"hidden_dim": 64, "lstm_layers": 1, "learning_rate": 0.001, "batch_size": 4, "epochs": 25},
            "is_deployed": False,
        },
    ]
    for mc in model_configs:
        if not db.query(ModelConfiguration).filter(ModelConfiguration.name == mc["name"]).first():
            db.add(ModelConfiguration(**mc))

    # 5. Default System Settings
    settings_data = [
        {
            "key": "hotspot_thresholds",
            "value_json": {
                "method": "quantile_and_anomaly",
                "low_anomaly_c": 1.0,
                "moderate_anomaly_c": 2.0,
                "high_anomaly_c": 3.5,
                "severe_anomaly_c": 5.0,
                "min_cluster_area_km2": 0.05,
            },
            "description": "Data-derived local temperature anomaly thresholds relative to study-area mean/reference LST.",
        },
        {
            "key": "evaluation_primary_metric",
            "value_json": {"metric": "rmse", "lower_is_better": True},
            "description": "Primary metric used to select the best evaluated model.",
        },
    ]
    for s in settings_data:
        if not db.query(SystemSetting).filter(SystemSetting.key == s["key"]).first():
            db.add(SystemSetting(**s))

    db.commit()


def main() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
        print("Database initialized and seeded successfully.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
