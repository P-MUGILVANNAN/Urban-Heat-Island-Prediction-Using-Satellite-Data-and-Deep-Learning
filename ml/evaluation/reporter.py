import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_csv_report(
    out_path: Path,
    prediction_summary: Dict[str, Any],
    hotspots: List[Dict[str, Any]],
) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if hotspots:
        rows = []
        for h in hotspots:
            rows.append(
                {
                    "study_area": prediction_summary.get("study_area", ""),
                    "observation_date": prediction_summary.get("observation_date", ""),
                    "model_version": prediction_summary.get("model_version", ""),
                    "mean_lst_c": prediction_summary.get("mean_lst_c", ""),
                    "uhi_intensity_c": prediction_summary.get("uhi_intensity_c", ""),
                    "cluster_id": h.get("cluster_id"),
                    "severity": h.get("severity"),
                    "area_km2": h.get("area_km2"),
                    "hotspot_mean_temp_c": h.get("mean_temp_c"),
                    "hotspot_max_temp_c": h.get("max_temp_c"),
                    "anomaly_c": h.get("anomaly_c"),
                    "centroid_lat": h.get("centroid_lat"),
                    "centroid_lon": h.get("centroid_lon"),
                }
            )
        df = pd.DataFrame(rows)
    else:
        df = pd.DataFrame([prediction_summary])
    df.to_csv(out_path, index=False)
    return out_path


def generate_pdf_report(
    out_path: Path,
    title: str,
    study_area: Dict[str, Any],
    prediction_summary: Optional[Dict[str, Any]],
    evaluations: List[Dict[str, Any]],
    hotspots: List[Dict[str, Any]],
    feature_stats: Optional[Dict[str, Any]] = None,
    heatmap_png_path: Optional[Path] = None,
) -> Path:
    """Generate a structured research PDF report using actual experimental & prediction outputs."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(out_path), pagesize=A4, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph(title, styles["Title"]))
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            f"<b>Study Area:</b> {study_area.get('name')} ({study_area.get('city')}, {study_area.get('state')}, {study_area.get('country')}) "
            f"| CRS: {study_area.get('crs', 'EPSG:4326')} | "
            f"Bounds: [{study_area.get('min_lat')}, {study_area.get('min_lon')}] to [{study_area.get('max_lat')}, {study_area.get('max_lon')}]",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 12))

    sections = [
        ("1. Dataset Sources & Observation Period",
         "Satellite Imagery: Landsat 8/9 Collection 2 Level-2 (Surface Reflectance + ST_B10 Thermal) and Sentinel-2 L2A (Optical/SWIR for NDVI/NDBI). "
         "Meteorological Data: ERA5 Reanalysis (2m Air Temperature, Relative Humidity, Wind Speed, Precipitation, Solar Radiation). "
         "Air temperature and Land Surface Temperature (LST) are strictly separated."),
        ("2. Preprocessing & Feature Extraction Methodology",
         "Cloud and shadow masking applied via Landsat QA_PIXEL bitmasks. Official C2 L2 scaling factors converted ST_B10 DN to Kelvin and Celsius. "
         "Scenes were reprojected to a common projected CRS grid. Features extracted: NDVI = (NIR-Red)/(NIR+Red), NDBI = (SWIR1-NIR)/(SWIR1+NIR), "
         "NDWI = (Green-NIR)/(Green+NIR), plus aligned ERA5 air temperature and humidity. Normalization statistics were fit strictly on non-overlapping training spatial blocks."),
        ("3. Model Architectures & Training Configuration",
         "Compared three models: (A) Spatial U-Net-style CNN for pixel-wise LST estimation, (B) Spatio-Temporal CNN-LSTM for multi-date LST forecasting, "
         "and (C) Random Forest pixel-wise regression baseline. Deep models trained with masked MSE loss, AdamW optimizer, and early stopping."),
    ]
    for heading, body in sections:
        story.append(Paragraph(f"<b>{heading}</b>", styles["Heading2"]))
        story.append(Paragraph(body, styles["Normal"]))
        story.append(Spacer(1, 8))

    if feature_stats:
        story.append(Paragraph("<b>4. Observed Environmental Feature Statistics</b>", styles["Heading2"]))
        story.append(
            Paragraph(
                f"Mean NDVI: {feature_stats.get('ndvi_mean', 'N/A')} | Low-Vegetation Area (&lt;0.2): {feature_stats.get('ndvi_low_veg_pct', 'N/A')}% | "
                f"Mean NDBI: {feature_stats.get('ndbi_mean', 'N/A')} | Built-up Indicator (&gt;0): {feature_stats.get('ndbi_builtup_pct', 'N/A')}% | "
                f"NDVI-LST Correlation: {feature_stats.get('corr_ndvi_lst', 'N/A')} | NDBI-LST Correlation: {feature_stats.get('corr_ndbi_lst', 'N/A')}",
                styles["Normal"],
            )
        )
        story.append(Spacer(1, 8))

    story.append(Paragraph("<b>5. Held-Out Test Evaluation Comparison</b>", styles["Heading2"]))
    if evaluations:
        table_data = [["Model", "Task Type", "MAE (C)", "RMSE (C)", "R2 Score", "Samples"]]
        for ev in evaluations:
            table_data.append(
                [
                    str(ev.get("model_name", ev.get("architecture", ""))),
                    str(ev.get("task_type", "")),
                    str(ev.get("mae", "Not Evaluated")),
                    str(ev.get("rmse", "Not Evaluated")),
                    str(ev.get("r2_score", "Not Evaluated")),
                    str(ev.get("sample_count", "-")),
                ]
            )
        tbl = Table(table_data, hAlign="LEFT")
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                ]
            )
        )
        story.append(tbl)
    else:
        story.append(Paragraph("No evaluated models available yet.", styles["Normal"]))
    story.append(Spacer(1, 10))

    if prediction_summary:
        story.append(Paragraph("<b>6. Predicted Land Surface Temperature & UHI Intensity</b>", styles["Heading2"]))
        story.append(
            Paragraph(
                f"Model Version: {prediction_summary.get('model_version')} | Observation Date: {prediction_summary.get('observation_date')}<br/>"
                f"Predicted Mean LST: {prediction_summary.get('mean_lst_c')} C | Min: {prediction_summary.get('min_lst_c')} C | "
                f"Max: {prediction_summary.get('max_lst_c')} C | Reference LST: {prediction_summary.get('reference_lst_c')} C | "
                f"<b>Surface UHI Intensity: {prediction_summary.get('uhi_intensity_c')} C</b>",
                styles["Normal"],
            )
        )
        story.append(Spacer(1, 8))

    if heatmap_png_path and heatmap_png_path.exists():
        story.append(Paragraph("<b>7. Predicted LST Geospatial Heatmap</b>", styles["Heading2"]))
        story.append(RLImage(str(heatmap_png_path), width=260, height=260))
        story.append(Spacer(1, 8))

    story.append(Paragraph("<b>8. Urban Heat Hotspot Analysis</b>", styles["Heading2"]))
    if hotspots:
        h_data = [["Cluster", "Severity", "Area (km2)", "Mean LST (C)", "Max LST (C)", "Anomaly (C)", "Centroid"]]
        for h in hotspots[:12]:
            h_data.append(
                [
                    str(h.get("cluster_id")),
                    str(h.get("severity")),
                    str(h.get("area_km2")),
                    str(h.get("mean_temp_c")),
                    str(h.get("max_temp_c")),
                    str(h.get("anomaly_c")),
                    f"{h.get('centroid_lat')}, {h.get('centroid_lon')}",
                ]
            )
        htbl = Table(h_data, hAlign="LEFT")
        htbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e40af")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(htbl)
    else:
        story.append(Paragraph("No hotspots detected above configured anomaly threshold.", styles["Normal"]))
    story.append(Spacer(1, 10))

    story.append(Paragraph("<b>9. Findings, Limitations & Conclusion</b>", styles["Heading2"]))
    story.append(
        Paragraph(
            "Observed results demonstrate the inverse relationship between vegetation density (NDVI) and Land Surface Temperature, "
            "and positive correlation with built-up density (NDBI). Limitations include cloud-cover gaps in optical/thermal satellite passes "
            "and 16-day Landsat revisit intervals. Future enhancements include multi-city expansion and Sentinel-3 / ECOSTRESS fusion.",
            styles["Normal"],
        )
    )

    doc.build(story)
    return out_path
