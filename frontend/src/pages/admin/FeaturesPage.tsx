import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Layers } from 'lucide-react';
import { api } from '../../services/api';
import { LoadingCard } from '../../components/StatusBanner';
import type { DatasetItem } from '../../types';

export function FeaturesPage() {
  const qc = useQueryClient();
  const { data: datasets, isLoading } = useQuery({
    queryKey: ['datasets'],
    queryFn: async () => (await api.get<DatasetItem[]>('/datasets')).data,
  });

  const { data: jobs } = useQuery({
    queryKey: ['admin-jobs'],
    queryFn: async () => (await api.get('/admin/jobs')).data,
    refetchInterval: 4000,
  });

  const extractMut = useMutation({
    mutationFn: async (datasetId: number) =>
      (await api.post('/features/extract', { dataset_id: datasetId, patch_size: 64 })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin-jobs'] }),
  });

  if (isLoading) return <LoadingCard label="Loading feature processing..." />;

  const satDatasets = datasets?.filter((d) => d.dataset_type === 'satellite') ?? [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Feature Extraction Processing</h1>
        <p className="text-xs text-slate-500">Compute NDVI, NDBI, NDWI, LST targets, and non-overlapping spatial train/val/test tensors</p>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="mb-3 text-sm font-bold text-slate-900">Preprocessed Satellite Datasets</h2>
        <div className="space-y-2">
          {satDatasets.map((d) => (
            <div key={d.id} className="flex items-center justify-between rounded-lg border border-slate-200 p-3 text-xs">
              <div>
                <div className="font-semibold text-slate-900">{d.name} (#{d.id})</div>
                <div className="text-slate-500">Status: {d.status} · Scenes: {d.scene_count}</div>
              </div>
              <button
                onClick={() => extractMut.mutate(d.id)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-teal-600 px-3 py-1.5 font-semibold text-white hover:bg-teal-700"
              >
                <Layers className="h-3.5 w-3.5" /> Extract Features
              </button>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="mb-3 text-sm font-bold text-slate-900">Feature Extraction Jobs</h2>
        <div className="space-y-2 text-xs">
          {jobs?.feature_jobs?.map((j: { id: number; dataset_id: number; status: string; progress_pct: number; error_message?: string }) => (
            <div key={j.id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
              <span>Job #{j.id} (Dataset #{j.dataset_id})</span>
              <span className="font-semibold">{j.status} ({j.progress_pct}%) {j.error_message ? `— ${j.error_message}` : ''}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
