# Urban Heat Island Prediction Using Satellite Data and Deep Learning

A full-stack scientific research platform for **Land Surface Temperature (LST)** prediction, **Urban Heat Island (UHI)** intensity quantification, **heat hotspot detection**, and **geospatial GIS visualization**, built initially for **Chennai, Tamil Nadu, India** and extensible to any study area.

## Architecture

1. **Input Datasets**: Landsat 8/9 Collection 2 Level-2 (`ST_B10` thermal + `SR_B3/B4/B5/B6` + `QA_PIXEL`), Sentinel-2 L2A (optical/SWIR for NDVI/NDBI), and ERA5 meteorological reanalysis (`air_temp_c`, `relative_humidity_pct`, `wind_speed_ms`, `precipitation_mm`, `solar_radiation_wm2`).
2. **Data Collection**: Public STAC + Open-Meteo ERA5 downloaders (`scripts/download_datasets.py`) plus credential-gated adapters for USGS EarthExplorer, Copernicus Data Space, and Copernicus CDS, and manual GeoTIFF/CSV/GeoJSON upload.
3. **Data Preprocessing**: `QA_PIXEL` cloud/shadow masking, official Landsat C2 L2 Kelvin-to-Celsius scaling, projected CRS grid alignment (`rasterio.warp.reproject`), non-future temporal climate matching, and non-overlapping spatial block splitting.
4. **Feature Extraction**: `NDVI`, `NDBI`, `NDWI`, spectral reflectance, and separated meteorological channels (`ml/features/extractor.py`), normalized strictly using training-split statistics.
5. **Deep Learning & Baseline Models**:
   - **Baseline**: Pixel-wise Random Forest Regressor (`ml/models/baseline.py`)
   - **Model A (CNN)**: Encoder-decoder U-Net-style `SpatialLSTCNN` (`ml/models/cnn.py`)
   - **Model B (CNN-LSTM)**: Spatio-temporal `TemporalLSTCNNLSTM` (`ml/models/cnn_lstm.py`)
6. **Temperature Prediction & Explainability**: Georeferenced GeoTIFF + EPSG:4326 RGBA heatmap overlays, Surface UHI Intensity (`Urban Mean LST - Reference LST`), Grad-CAM spatial attribution, and Random Forest feature importances.
7. **Hotspot Identification**: Connected-component spatial clustering of local temperature anomalies (`Low`, `Moderate`, `High`, `Severe`), area in km², and GeoJSON polygon export.
8. **Interactive Dashboards**:
   - **User Dashboard (`/app/*`)**: Overview, Satellite Explorer, Temperature Prediction, Interactive Leaflet GIS Heatmap, Environmental Analysis, Model Comparison, PDF/CSV/GeoJSON Reports, Profile.
   - **Admin Dashboard (`/admin/*`)**: Operations Overview, Dataset Management, Feature Processing, Model Training, Model Evaluation & Deployment, Prediction Management, Hotspot Analysis, User Management, System Settings.

## Quick Start (Local Development)

### 1. Environment & Database
```bash
cp .env.example .env
python -m pip install -r backend/requirements.txt
python scripts/seed_database.py
```

For production PostgreSQL + PostGIS:
```bash
docker compose up -d db
```
Update `DATABASE_URL` in `.env` to `postgresql+psycopg2://uhi_user:uhi_password@localhost:5432/uhi_db`.

### 2. Download, Preprocess & Extract Real Chennai Data
```bash
python scripts/download_datasets.py --limit 4
python scripts/preprocess_data.py
python scripts/extract_features.py
```

### 3. Train & Evaluate Models
```bash
python scripts/train_cnn.py --epochs 25 --lr 0.005
python scripts/train_cnn_lstm.py --epochs 25 --lr 0.005
python scripts/evaluate_models.py
```

### 4. Run Backend & Frontend
```bash
# Terminal 1: Backend API (http://localhost:8000/docs)
python -m uvicorn backend.app.main:app --reload --port 8000

# Terminal 2: Frontend (http://localhost:5173)
cd frontend
npm install
npm run dev
```

### 5. Default Seeded Accounts (Development)
- **Admin**: `admin@uhi-research.org` / `Admin@UHI2026!`
- **Researcher**: `researcher@uhi-research.org` / `Research@UHI2026!`

## Running Tests
```bash
# Backend, ML & Authentic Chennai E2E tests
python -m pytest tests/ -v

# Frontend unit tests
cd frontend && npm test
```
