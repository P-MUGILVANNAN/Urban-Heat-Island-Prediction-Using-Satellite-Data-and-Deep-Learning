export interface User {
  id: number;
  email: string;
  username: string;
  full_name: string;
  role: 'admin' | 'user' | string;
  is_active: boolean;
  created_at: string;
  last_login_at?: string | null;
}

export interface StudyArea {
  id: number;
  name: string;
  city: string;
  state: string;
  country: string;
  crs: string;
  min_lat: number;
  max_lat: number;
  min_lon: number;
  max_lon: number;
  center_lat: number;
  center_lon: number;
  area_km2?: number | null;
  description?: string | null;
  is_active: boolean;
}

export interface DatasetItem {
  id: number;
  study_area_id: number;
  name: string;
  source: string;
  dataset_type: string;
  version: string;
  file_path: string;
  status: string;
  scene_count: number;
  observation_start?: string | null;
  observation_end?: string | null;
  metadata_json?: Record<string, unknown> | null;
  created_at: string;
}

export interface ModelComparisonRow {
  model_config_id: number;
  model_name: string;
  architecture: string;
  task_type: string;
  status: 'Evaluated' | 'Not Trained' | 'Not Evaluated';
  mae: number | null;
  rmse: number | null;
  r2_score: number | null;
  bias_mean_error: number | null;
  sample_count?: number;
  is_best_overall: boolean;
  is_deployed: boolean;
  version?: string;
  details_json?: {
    scatter_samples?: Array<{ actual: number; predicted: number }>;
    residual_histogram?: Array<{ bin: string; count: number }>;
    feature_importances?: Record<string, number>;
  } | null;
  history_json?: Array<{ epoch: number; train_loss: number; val_loss: number }> | null;
}

export interface PredictionItem {
  id: number;
  study_area_id: number;
  study_area_name: string;
  model_config_id: number;
  observation_date: string;
  horizon_days: number;
  status: string;
  created_at: string;
  result?: {
    id: number;
    model_version: string;
    mean_lst_c: number;
    min_lst_c: number;
    max_lst_c: number;
    uhi_intensity_c?: number | null;
    hotspot_count: number;
    bounds_json: { south: number; west: number; north: number; east: number };
    metadata_json?: { legend_min_c?: number; legend_max_c?: number; observation_date?: string };
  } | null;
}

export interface HotspotItem {
  id: number;
  cluster_id: number;
  severity: 'Low' | 'Moderate' | 'High' | 'Severe';
  area_km2: number;
  mean_temp_c: number;
  max_temp_c: number;
  anomaly_c: number;
  centroid_lat: number;
  centroid_lon: number;
}
