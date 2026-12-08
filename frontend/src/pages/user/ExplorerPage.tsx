import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../../services/api';
import { EmptyState, ErrorCard, LoadingCard } from '../../components/StatusBanner';
import type { DatasetItem, StudyArea } from '../../types';

export function ExplorerPage() {
  const [areaId, setAreaId] = useState<number | undefined>(undefined);
  const [selectedDatasetId, setSelectedDatasetId] = useState<number | null>(null);

  const { data: areas } = useQuery({
    queryKey: ['study-areas'],
    queryFn: async () => (await api.get<StudyArea[]>('/study-areas')).data,
  });

  const { data: datasets, isLoading, error } = useQuery({
    queryKey: ['datasets', areaId],
    queryFn: async () => (await api.get<DatasetItem[]>('/datasets', { params: { study_area_id: areaId } })).data,
  });

  const activeDsId = selectedDatasetId ?? datasets?.find((d) => d.dataset_type === 'satellite')?.id ?? null;

  const { data: dsDetail } = useQuery({
    queryKey: ['dataset-detail', activeDsId],
    enabled: activeDsId != null,
    queryFn: async () => (await api.get(`/datasets/${activeDsId}`)).data,
  });

  const { data: features } = useQuery({
    queryKey: ['features-detail', activeDsId],
    enabled: activeDsId != null,
    retry: false,
    queryFn: async () => (await api.get(`/features/${activeDsId}`)).data,
  });

  if (isLoading) return <LoadingCard label="Loading satellite datasets..." />;
  if (error) return <ErrorCard message="Failed to load satellite datasets." />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Satellite Data Explorer</h1>
          <p className="text-xs text-slate-500">Inspect imported Landsat 8/9, Sentinel-2, and ERA5 datasets and extracted features</p>
        </div>
        {areas && (
          <select
            value={areaId ?? ''}
            onChange={(e) => setAreaId(e.target.value ? Number(e.target.value) : undefined)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">All Study Areas</option>
            {areas.map((a) => (
              <option key={a.id} value={a.id}>{a.name}</option>
            ))}
          </select>
        )}
      </div>

      {!datasets || datasets.length === 0 ? (
        <EmptyState title="No Datasets Available" description="No satellite or weather datasets have been imported yet." />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="space-y-3">
            <h2 className="text-sm font-bold text-slate-800">Available Datasets</h2>
            {datasets.map((d) => (
              <button
                key={d.id}
                onClick={() => setSelectedDatasetId(d.id)}
                className={`w-full rounded-xl border p-4 text-left transition ${
                  activeDsId === d.id
                    ? 'border-teal-500 bg-teal-50/50'
                    : 'border-slate-200 bg-white hover:border-slate-300'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-slate-900">{d.name}</span>
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">{d.status}</span>
                </div>
                <div className="mt-1 text-xs text-slate-500">
                  Source: {d.source} · Type: {d.dataset_type} · Scenes: {d.scene_count}
                </div>
              </button>
            ))}
          </div>

          <div className="space-y-6 lg:col-span-2">
            {dsDetail?.scenes && dsDetail.scenes.length > 0 ? (
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="mb-3 text-sm font-bold text-slate-900">Satellite Scenes Metadata</h2>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 text-slate-500">
                      <tr>
                        <th className="py-2 pr-3">Scene ID</th>
                        <th className="py-2 pr-3">Satellite</th>
                        <th className="py-2 pr-3">Acquisition Date</th>
                        <th className="py-2 pr-3">Cloud %</th>
                        <th className="py-2">CRS / Res</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {dsDetail.scenes.map((s: { id: number; scene_id: string; satellite: string; acquisition_date: string; cloud_cover_pct?: number; crs: string; spatial_resolution_m: number }) => (
                        <tr key={s.id}>
                          <td className="py-2 pr-3 font-mono text-[11px] text-slate-800">{s.scene_id}</td>
                          <td className="py-2 pr-3">{s.satellite}</td>
                          <td className="py-2 pr-3">{new Date(s.acquisition_date).toLocaleDateString()}</td>
                          <td className="py-2 pr-3">{s.cloud_cover_pct?.toFixed(1)}%</td>
                          <td className="py-2">{s.crs} ({s.spatial_resolution_m}m)</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : (
              <EmptyState title="No Satellite Scenes" description="Select a satellite dataset to inspect individual scenes." />
            )}

            {features?.stats_json?.scenes && (
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="mb-3 text-sm font-bold text-slate-900">Extracted Feature Statistics</h2>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 text-slate-500">
                      <tr>
                        <th className="py-2 pr-3">Date</th>
                        <th className="py-2 pr-3">Mean NDVI</th>
                        <th className="py-2 pr-3">Mean NDBI</th>
                        <th className="py-2 pr-3">Mean LST</th>
                        <th className="py-2">NDVI-LST Corr</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {features.stats_json.scenes.map((sc: { scene_id: string; acquisition_date: string; stats: { ndvi_mean: number; ndbi_mean: number; lst_mean_c: number; corr_ndvi_lst: number } }) => (
                        <tr key={sc.scene_id}>
                          <td className="py-2 pr-3">{sc.acquisition_date.slice(0, 10)}</td>
                          <td className="py-2 pr-3">{sc.stats.ndvi_mean}</td>
                          <td className="py-2 pr-3">{sc.stats.ndbi_mean}</td>
                          <td className="py-2 pr-3 font-semibold">{sc.stats.lst_mean_c} °C</td>
                          <td className="py-2">{sc.stats.corr_ndvi_lst}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
