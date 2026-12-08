import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { GeoJSON, ImageOverlay, MapContainer, Rectangle, TileLayer, useMapEvents } from 'react-leaflet';
import { Download, Maximize2, Minimize2 } from 'lucide-react';
import { api } from '../../services/api';
import { EmptyState, LoadingCard } from '../../components/StatusBanner';
import type { DatasetItem, PredictionItem, StudyArea } from '../../types';

function ClickInspector({ onInspect }: { onInspect: (lat: number, lon: number) => void }) {
  useMapEvents({
    click(e) {
      onInspect(e.latlng.lat, e.latlng.lng);
    },
  });
  return null;
}

export function HeatmapPage() {
  const [selectedPredId, setSelectedPredId] = useState<number | null>(null);
  const [showLst, setShowLst] = useState(true);
  const [showHotspots, setShowHotspots] = useState(true);
  const [showNdvi, setShowNdvi] = useState(false);
  const [showNdbi, setShowNdbi] = useState(false);
  const [opacity, setOpacity] = useState(0.75);
  const [fullscreen, setFullscreen] = useState(false);
  const [inspectedPoint, setInspectedPoint] = useState<{ lat: number; lon: number; lst_c: number | null; note?: string } | null>(null);
  const [lstImageBlobUrl, setLstImageBlobUrl] = useState<string | null>(null);
  const [ndviBlobUrl, setNdviBlobUrl] = useState<string | null>(null);
  const [ndbiBlobUrl, setNdbiBlobUrl] = useState<string | null>(null);

  const { data: areas } = useQuery({
    queryKey: ['study-areas'],
    queryFn: async () => (await api.get<StudyArea[]>('/study-areas')).data,
  });

  const { data: predictions, isLoading } = useQuery({
    queryKey: ['predictions-list'],
    queryFn: async () => (await api.get<PredictionItem[]>('/predictions')).data,
  });

  const { data: datasets } = useQuery({
    queryKey: ['datasets'],
    queryFn: async () => (await api.get<DatasetItem[]>('/datasets')).data,
  });

  const activePred = predictions?.find((p) => p.id === selectedPredId) ?? predictions?.find((p) => p.status === 'completed' && p.result);
  const satDataset = datasets?.find((d) => d.dataset_type === 'satellite');

  const { data: hotspotsData } = useQuery({
    queryKey: ['prediction-hotspots', activePred?.id],
    enabled: activePred != null,
    queryFn: async () => (await api.get(`/hotspots/${activePred!.id}`)).data,
  });

  const { data: ndviMeta } = useQuery({
    queryKey: ['ndvi-meta', satDataset?.id],
    enabled: satDataset != null && showNdvi,
    queryFn: async () => (await api.get(`/features/${satDataset!.id}/ndvi`)).data,
  });

  const { data: ndbiMeta } = useQuery({
    queryKey: ['ndbi-meta', satDataset?.id],
    enabled: satDataset != null && showNdbi,
    queryFn: async () => (await api.get(`/features/${satDataset!.id}/ndbi`)).data,
  });

  useEffect(() => {
    let revokeUrl: string | null = null;
    if (!activePred?.id) return;
    api
      .get(`/predictions/${activePred.id}/map?as_image=true`, { responseType: 'blob' })
      .then((res) => {
        const url = URL.createObjectURL(res.data);
        revokeUrl = url;
        setLstImageBlobUrl(url);
      })
      .catch(() => setLstImageBlobUrl(null));
    return () => {
      if (revokeUrl) URL.revokeObjectURL(revokeUrl);
    };
  }, [activePred?.id]);

  useEffect(() => {
    let revokeUrl: string | null = null;
    if (!showNdvi || !satDataset?.id) return;
    api
      .get(`/features/${satDataset.id}/ndvi?as_image=true`, { responseType: 'blob' })
      .then((res) => {
        const url = URL.createObjectURL(res.data);
        revokeUrl = url;
        setNdviBlobUrl(url);
      })
      .catch(() => setNdviBlobUrl(null));
    return () => {
      if (revokeUrl) URL.revokeObjectURL(revokeUrl);
    };
  }, [showNdvi, satDataset?.id]);

  useEffect(() => {
    let revokeUrl: string | null = null;
    if (!showNdbi || !satDataset?.id) return;
    api
      .get(`/features/${satDataset.id}/ndbi?as_image=true`, { responseType: 'blob' })
      .then((res) => {
        const url = URL.createObjectURL(res.data);
        revokeUrl = url;
        setNdbiBlobUrl(url);
      })
      .catch(() => setNdbiBlobUrl(null));
    return () => {
      if (revokeUrl) URL.revokeObjectURL(revokeUrl);
    };
  }, [showNdbi, satDataset?.id]);

  const handleInspect = async (lat: number, lon: number) => {
    if (!activePred) return;
    try {
      const res = await api.get(`/predictions/${activePred.id}/map`, { params: { lat, lon } });
      setInspectedPoint(res.data);
    } catch {
      // ignore
    }
  };

  if (isLoading) return <LoadingCard label="Loading geospatial layers..." />;

  const area = areas?.[0];
  const center: [number, number] = area ? [area.center_lat, area.center_lon] : [13.03, 80.21];
  const bounds = activePred?.result?.bounds_json;
  const legendMin = activePred?.result?.metadata_json?.legend_min_c ?? activePred?.result?.min_lst_c ?? 24;
  const legendMax = activePred?.result?.metadata_json?.legend_max_c ?? activePred?.result?.max_lst_c ?? 44;

  return (
    <div className={fullscreen ? 'fixed inset-0 z-50 flex flex-col bg-white p-4' : 'space-y-4'}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Urban Heat Island Geospatial Map</h1>
          <p className="text-xs text-slate-500">Click anywhere on the map to inspect predicted Land Surface Temperature (°C)</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {predictions && predictions.length > 0 && (
            <select
              value={activePred?.id ?? ''}
              onChange={(e) => setSelectedPredId(Number(e.target.value))}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium"
            >
              {predictions.filter((p) => p.result).map((p) => (
                <option key={p.id} value={p.id}>
                  #{p.id} · {p.result?.model_version} ({p.observation_date.slice(0, 10)})
                </option>
              ))}
            </select>
          )}
          <button
            onClick={() => setFullscreen(!fullscreen)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            {fullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
            {fullscreen ? 'Exit Fullscreen' : 'Fullscreen'}
          </button>
          {lstImageBlobUrl && activePred && (
            <a
              href={lstImageBlobUrl}
              download={`uhi_heatmap_pred_${activePred.id}.png`}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              Export PNG
            </a>
          )}
        </div>
      </div>

      {/* Layer Controls */}
      <div className="flex flex-wrap items-center gap-4 rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs">
        <label className="flex items-center gap-1.5 font-medium">
          <input type="checkbox" checked={showLst} onChange={(e) => setShowLst(e.target.checked)} />
          Predicted LST Heatmap
        </label>
        <label className="flex items-center gap-1.5 font-medium">
          <input type="checkbox" checked={showHotspots} onChange={(e) => setShowHotspots(e.target.checked)} />
          Hotspot Polygons ({hotspotsData?.hotspot_count ?? 0})
        </label>
        <label className="flex items-center gap-1.5 font-medium">
          <input type="checkbox" checked={showNdvi} onChange={(e) => setShowNdvi(e.target.checked)} />
          NDVI Vegetation
        </label>
        <label className="flex items-center gap-1.5 font-medium">
          <input type="checkbox" checked={showNdbi} onChange={(e) => setShowNdbi(e.target.checked)} />
          NDBI Built-up
        </label>
        <div className="flex items-center gap-2">
          <span className="text-slate-500">Opacity:</span>
          <input
            type="range"
            min={0.1}
            max={1}
            step={0.05}
            value={opacity}
            onChange={(e) => setOpacity(Number(e.target.value))}
          />
        </div>
      </div>

      {!activePred ? (
        <EmptyState title="No Prediction Map Available" description="Run a temperature prediction first to visualize the georeferenced LST heatmap and hotspots." />
      ) : (
        <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className={fullscreen ? 'h-[calc(100vh-170px)] w-full' : 'h-[540px] w-full'}>
            <MapContainer center={center} zoom={11} className="h-full w-full">
              <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              />
              <ClickInspector onInspect={handleInspect} />

              {area && (
                <Rectangle
                  bounds={[
                    [area.min_lat, area.min_lon],
                    [area.max_lat, area.max_lon],
                  ]}
                  pathOptions={{ color: '#0f766e', weight: 2, fillOpacity: 0 }}
                />
              )}

              {showLst && lstImageBlobUrl && bounds && (
                <ImageOverlay
                  key={`lst-${activePred.id}`}
                  url={lstImageBlobUrl}
                  bounds={[
                    [bounds.south, bounds.west],
                    [bounds.north, bounds.east],
                  ]}
                  opacity={opacity}
                />
              )}

              {showNdvi && ndviBlobUrl && ndviMeta?.bounds && (
                <ImageOverlay
                  url={ndviBlobUrl}
                  bounds={[
                    [ndviMeta.bounds.south, ndviMeta.bounds.west],
                    [ndviMeta.bounds.north, ndviMeta.bounds.east],
                  ]}
                  opacity={opacity}
                />
              )}

              {showNdbi && ndbiBlobUrl && ndbiMeta?.bounds && (
                <ImageOverlay
                  url={ndbiBlobUrl}
                  bounds={[
                    [ndbiMeta.bounds.south, ndbiMeta.bounds.west],
                    [ndbiMeta.bounds.north, ndbiMeta.bounds.east],
                  ]}
                  opacity={opacity}
                />
              )}

              {showHotspots && hotspotsData?.geojson?.features?.length > 0 && (
                <GeoJSON
                  key={`hs-${activePred.id}`}
                  data={hotspotsData.geojson}
                  style={(feat) => {
                    const sev = feat?.properties?.severity;
                    const color =
                      sev === 'Severe' ? '#991b1b' : sev === 'High' ? '#dc2626' : sev === 'Moderate' ? '#f97316' : '#eab308';
                    return { color, weight: 2, fillOpacity: 0.25 };
                  }}
                  onEachFeature={(feat, layer) => {
                    const p = feat.properties;
                    layer.bindPopup(
                      `<b>Hotspot #${p.cluster_id} (${p.severity})</b><br/>Max LST: ${p.max_temp_c}°C<br/>Mean LST: ${p.mean_temp_c}°C<br/>Area: ${p.area_km2} km²`
                    );
                  }}
                />
              )}
            </MapContainer>
          </div>

          {/* Continuous Temperature Legend */}
          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-200 bg-slate-50 px-4 py-2.5 text-xs">
            <div className="flex items-center gap-3">
              <span className="font-semibold text-slate-700">LST Scale (°C):</span>
              <span>{legendMin.toFixed(1)}°C</span>
              <div
                className="h-3 w-44 rounded-full"
                style={{ background: 'linear-gradient(to right, #1d4ed8, #10b981, #facc15, #f97316, #dc2626)' }}
              />
              <span>{legendMax.toFixed(1)}°C</span>
            </div>

            {inspectedPoint && (
              <div className="rounded-md bg-white px-3 py-1 font-medium text-slate-800 shadow-xs">
                Point ({inspectedPoint.lat.toFixed(4)}°N, {inspectedPoint.lon.toFixed(4)}°E):{' '}
                {inspectedPoint.lst_c != null ? (
                  <span className="font-bold text-red-600">{inspectedPoint.lst_c} °C</span>
                ) : (
                  <span className="text-slate-500">{inspectedPoint.note}</span>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
