import asyncio
from pathlib import Path
import httpx
import pytest

from backend.app.core.database import Base, SessionLocal, engine
from backend.app.main import app
from scripts.seed_database import seed_database


@pytest.mark.asyncio
async def test_full_authentic_chennai_e2e_workflow():
    """
    End-to-end integration test using real downloaded Chennai Landsat 8/9 C2 L2
    and ERA5 climate datasets.
    """
    manifest = Path("data/raw/chennai/landsat/landsat_manifest.json")
    climate_csv = next(Path("data/raw/chennai/climate").glob("era5_climate_*.csv"), None)
    assert manifest.exists(), "Real Chennai Landsat manifest must exist"
    assert climate_csv and climate_csv.exists(), "Real Chennai ERA5 climate CSV must exist"

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        admin_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@uhi-research.org", "password": "Admin@UHI2026!"},
        )
        admin_token = admin_login.json()["access_token"]

        user_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "researcher@uhi-research.org", "password": "Research@UHI2026!"},
        )
        user_token = user_login.json()["access_token"]

        admin_hdr = {"Authorization": f"Bearer {admin_token}"}
        user_hdr = {"Authorization": f"Bearer {user_token}"}

        # 1. Import real Landsat & ERA5 datasets
        imp_sat = await client.post(
            "/api/v1/datasets/import",
            headers=admin_hdr,
            json={
                "study_area_id": 1,
                "name": "Chennai Landsat 8/9 C2 L2 E2E",
                "source": "landsat_8_9",
                "dataset_type": "satellite",
                "manifest_or_file_path": str(manifest),
            },
        )
        assert imp_sat.status_code == 201, imp_sat.text
        sat_ds_id = imp_sat.json()["id"]

        imp_clim = await client.post(
            "/api/v1/datasets/import",
            headers=admin_hdr,
            json={
                "study_area_id": 1,
                "name": "Chennai ERA5 Climate E2E",
                "source": "era5_land",
                "dataset_type": "weather",
                "manifest_or_file_path": str(climate_csv),
            },
        )
        assert imp_clim.status_code == 201, imp_clim.text

        # 2. Run preprocessing
        prep = await client.post(
            "/api/v1/preprocessing/start",
            headers=admin_hdr,
            json={"dataset_id": sat_ds_id, "grid_size": 256},
        )
        assert prep.status_code == 202
        prep_id = prep.json()["id"]
        for _ in range(30):
            st = (await client.get(f"/api/v1/preprocessing/jobs/{prep_id}", headers=admin_hdr)).json()
            if st["status"] in ("completed", "failed"):
                break
            await asyncio.sleep(0.5)
        assert st["status"] == "completed", st.get("error_message")

        # 3. Extract features (NDVI, NDBI, NDWI, LST, spatial blocks)
        feat = await client.post(
            "/api/v1/features/extract",
            headers=admin_hdr,
            json={"dataset_id": sat_ds_id, "patch_size": 64},
        )
        assert feat.status_code == 202
        feat_info = None
        for _ in range(30):
            resp = await client.get(f"/api/v1/features/{sat_ds_id}", headers=user_hdr)
            if resp.status_code == 200:
                feat_info = resp.json()
                break
            await asyncio.sleep(0.5)
        assert feat_info is not None
        fs_id = feat_info["id"]

        # 4. Train Baseline & CNN (quick 5 epochs for E2E verification)
        tr_rf = await client.post(
            "/api/v1/models/train",
            headers=admin_hdr,
            json={"model_config_id": 1, "feature_set_id": fs_id, "epochs": 1},
        )
        assert tr_rf.status_code == 202
        rf_run_id = tr_rf.json()["id"]

        tr_cnn = await client.post(
            "/api/v1/models/train",
            headers=admin_hdr,
            json={"model_config_id": 2, "feature_set_id": fs_id, "epochs": 5, "learning_rate": 0.005},
        )
        assert tr_cnn.status_code == 202
        cnn_run_id = tr_cnn.json()["id"]

        tr_lstm = await client.post(
            "/api/v1/models/train",
            headers=admin_hdr,
            json={"model_config_id": 3, "feature_set_id": fs_id, "epochs": 5, "learning_rate": 0.005, "sequence_length": 3},
        )
        assert tr_lstm.status_code == 202
        lstm_run_id = tr_lstm.json()["id"]

        for run_id in (rf_run_id, cnn_run_id, lstm_run_id):
            for _ in range(60):
                r_st = (await client.get(f"/api/v1/models/training/{run_id}", headers=admin_hdr)).json()
                if r_st["status"] in ("completed", "failed"):
                    break
                await asyncio.sleep(0.5)
            assert r_st["status"] == "completed", r_st.get("error_message")

        # 5. Evaluate models & verify comparison
        ev = await client.post("/api/v1/models/evaluate", headers=admin_hdr, json={"feature_set_id": fs_id})
        assert ev.status_code == 200
        assert ev.json()["evaluated_count"] >= 2

        comp = await client.get("/api/v1/models/comparison", headers=user_hdr)
        assert comp.status_code == 200
        evaluated_models = [m for m in comp.json()["models"] if m["status"] == "Evaluated"]
        assert len(evaluated_models) >= 2

        # 6. Run real prediction & hotspot detection as normal user
        bad_horizon = await client.post(
            "/api/v1/predictions",
            headers=user_hdr,
            json={"study_area_id": 1, "model_config_id": 2, "horizon_days": 7},
        )
        assert bad_horizon.status_code == 400

        pred = await client.post(
            "/api/v1/predictions",
            headers=user_hdr,
            json={"study_area_id": 1, "model_config_id": 2},
        )
        assert pred.status_code == 201, pred.text
        pred_id = pred.json()["id"]
        assert pred.json()["mean_lst_c"] > 15.0

        # 7. Verify map image, GeoTIFF download, Grad-CAM explainability, point inspection & hotspots
        map_img = await client.get(f"/api/v1/predictions/{pred_id}/map?as_image=true", headers=user_hdr)
        assert map_img.status_code == 200
        assert map_img.headers["content-type"] == "image/png"

        tif_dl = await client.get(f"/api/v1/predictions/{pred_id}/download", headers=user_hdr)
        assert tif_dl.status_code == 200
        assert len(tif_dl.content) > 1000

        explain = await client.get(f"/api/v1/predictions/{pred_id}/explain", headers=user_hdr)
        assert explain.status_code == 200
        assert explain.json()["method"] == "grad_cam_bottleneck"

        pt = await client.get(f"/api/v1/predictions/{pred_id}/map?lat=13.08&lon=80.25", headers=user_hdr)
        assert pt.status_code == 200

        hs = await client.get(f"/api/v1/hotspots/{pred_id}", headers=user_hdr)
        assert hs.status_code == 200
        assert "geojson" in hs.json()

        # 8. Generate PDF & CSV reports
        rep_pdf = await client.post(
            "/api/v1/reports/generate",
            headers=user_hdr,
            json={"study_area_id": 1, "prediction_id": pred_id, "report_format": "pdf"},
        )
        assert rep_pdf.status_code == 201
        dl_pdf = await client.get(rep_pdf.json()["download_url"], headers=user_hdr)
        assert dl_pdf.status_code == 200
        assert len(dl_pdf.content) > 1000
