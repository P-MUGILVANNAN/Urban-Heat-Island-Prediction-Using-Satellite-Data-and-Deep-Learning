# Research Methodology & Experimental Documentation

## 1. Research Problem & Objectives
Urban Heat Islands (UHIs) cause elevated Land Surface Temperatures (LST) in densely built-up urban cores compared to vegetated peri-urban surroundings. This system investigates:
1. Spectral-thermal relationships between vegetation (`NDVI`), built-up surfaces (`NDBI`), water (`NDWI`), and `LST`.
2. Spatial LST estimation using a fully convolutional encoder-decoder (`SpatialLSTCNN`).
3. Spatio-temporal LST forecasting using a hybrid `TemporalLSTCNNLSTM`.
4. Quantitative comparison against a pixel-wise Random Forest baseline on held-out non-overlapping spatial blocks.
5. Automated urban heat hotspot clustering and Surface UHI Intensity quantification.
6. Interactive GIS decision-support visualization and explainability (Grad-CAM + feature importance).

## 2. Dataset Descriptions & Physical Separation
- **Landsat 8/9 Collection 2 Level-2**:
  - Surface Reflectance (`SR_B3` Green, `SR_B4` Red, `SR_B5` NIR, `SR_B6` SWIR1): `SR = DN * 0.0000275 - 0.2`.
  - Surface Temperature (`ST_B10`): `LST_K = DN * 0.00341802 + 149.0`, `LST_C = LST_K - 273.15`.
  - `QA_PIXEL` bitmask excludes Fill, Dilated Cloud, Cirrus, Cloud, Cloud Shadow, and Snow.
- **Sentinel-2 L2A**: Used exclusively for optical/SWIR vegetation and built-up indices (never directly for thermal LST).
- **ERA5 Reanalysis**: Provides 2m air temperature, relative humidity, wind speed, precipitation, and solar radiation. Air temperature is strictly separated from satellite-derived LST.

## 3. Leakage Prevention
- **Spatial Leakage**: `feature_dataset.npz` partitions the `256x256` study-area grid into non-overlapping `64x64` spatial blocks assigned deterministically to train, validation, and test splits.
- **Temporal Leakage**: `match_climate_to_timestamp` selects only meteorological observations at or before the satellite acquisition timestamp; `CNN-LSTM` forecasts target date $t$ from historical frames $[t-k, \dots, t-1]$.
- **Normalization**: Channel-wise mean and standard deviation are fit strictly on training spatial blocks and saved to `scaler_stats.json`.

## 4. Actual Experimental Results (Chennai Study Area, 4 Landsat Scenes, 2024-01 to 2024-02)
| Model | Task Type | MAE (°C) | RMSE (°C) | R² Score | Test Samples |
|---|---|---|---|---|---|
| Baseline (Random Forest) | Spatial Estimation | 0.5259 | 0.8272 | 0.9518 | 25,063 pixels |
| CNN (`SpatialLSTCNN`) | Spatial Estimation | 0.7978 | 1.0131 | 0.9278 | 25,063 pixels |
| CNN-LSTM (`TemporalLSTCNNLSTM`) | Temporal Forecasting | 1.2294 | 1.4711 | 0.8728 | 6,272 pixels |

## 5. Limitations & Future Work
- **Revisit & Cloud Cover**: Optical/thermal Landsat passes occur every 8–16 days and are affected by tropical monsoon cloud cover.
- **Compute**: Local training ran on CPU (`torch 2.14.1+cpu`); larger multi-year archives benefit from GPU acceleration.
- **Multi-City Expansion**: Study areas are database-driven (`study_areas` table), enabling future cities without code changes.
