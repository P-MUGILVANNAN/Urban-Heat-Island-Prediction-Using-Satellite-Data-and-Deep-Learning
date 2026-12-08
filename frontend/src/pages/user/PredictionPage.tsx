import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, Loader2, Play } from 'lucide-react';
import { api } from '../../services/api';
import { EmptyState, ErrorCard, LoadingCard } from '../../components/StatusBanner';
import type { PredictionItem, StudyArea } from '../../types';

export function PredictionPage() {
  const qc = useQueryClient();
  const [studyAreaId, setStudyAreaId] = useState<number>(1);
  const [modelConfigId, setModelConfigId] = useState<number>(2);
  const [obsDate, setObsDate] = useState<string>('');
  const [horizonDays, setHorizonDays] = useState<number>(0);

  const { data: areas } = useQuery({
    queryKey: ['study-areas'],
    queryFn: async () => (await api.get<StudyArea[]>('/study-areas')).data,
  });

  const { data: models } = useQuery({
    queryKey: ['models-list'],
    queryFn: async () => (await api.get('/models')).data,
  });

  const { data: predictions, isLoading, error } = useQuery({
    queryKey: ['predictions-list'],
    queryFn: async () => (await api.get<PredictionItem[]>('/predictions')).data,
  });

  const createPred = useMutation({
    mutationFn: async () =>
      (
        await api.post('/predictions', {
          study_area_id: studyAreaId,
          model_config_id: modelConfigId,
          observation_date: obsDate || null,
          horizon_days: horizonDays,
        })
      ).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['predictions-list'] });
      qc.invalidateQueries({ queryKey: ['user-overview'] });
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    createPred.mutate();
  };

  const handleDownloadRaster = async (predId: number) => {
    const res = await api.get(`/predictions/${predId}/download`, { responseType: 'blob' });
    const url = URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = url;
    a.download = `predicted_lst_${predId}.tif`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Land Surface Temperature Prediction</h1>
        <p className="text-xs text-slate-500">Run trained CNN, CNN-LSTM, or Baseline inference and detect Urban Heat Hotspots</p>
      </div>

      <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-5">
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Study Area</label>
          <select
            value={studyAreaId}
            onChange={(e) => setStudyAreaId(Number(e.target.value))}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            {areas?.map((a) => (
              <option key={a.id} value={a.id}>{a.name}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Trained Model</label>
          <select
            value={modelConfigId}
            onChange={(e) => setModelConfigId(Number(e.target.value))}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            {models?.map((m: { id: number; name: string; latest_run?: { status: string } | null }) => (
              <option key={m.id} value={m.id}>
                {m.name} {m.latest_run?.status === 'completed' ? '✓' : '(Not Trained)'}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Observation Date (Optional)</label>
          <input
            type="date"
            value={obsDate}
            onChange={(e) => setObsDate(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Horizon (Days)</label>
          <input
            type="number"
            min={0}
            max={30}
            value={horizonDays}
            onChange={(e) => setHorizonDays(Number(e.target.value))}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <div className="flex items-end">
          <button
            type="submit"
            disabled={createPred.isPending}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-teal-600 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-700 disabled:opacity-60"
          >
            {createPred.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
            Run Prediction
          </button>
        </div>
      </form>

      {createPred.error && (
        <ErrorCard
          message={
            (createPred.error as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
            'Prediction request failed.'
          }
        />
      )}

      {isLoading ? (
        <LoadingCard label="Loading prediction history..." />
      ) : error ? (
        <ErrorCard message="Failed to load prediction history." />
      ) : !predictions || predictions.length === 0 ? (
        <EmptyState title="No Predictions Yet" description="Submit a prediction request above using a trained model to generate LST maps and hotspots." />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-bold text-slate-900">Prediction History</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-3">ID</th>
                  <th className="py-2 pr-3">Study Area</th>
                  <th className="py-2 pr-3">Model Version</th>
                  <th className="py-2 pr-3">Date</th>
                  <th className="py-2 pr-3">Mean / Min / Max LST</th>
                  <th className="py-2 pr-3">UHI Intensity</th>
                  <th className="py-2 pr-3">Hotspots</th>
                  <th className="py-2">Export</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {predictions.map((p) => (
                  <tr key={p.id}>
                    <td className="py-2.5 pr-3 font-mono">#{p.id}</td>
                    <td className="py-2.5 pr-3">{p.study_area_name}</td>
                    <td className="py-2.5 pr-3 font-medium">{p.result?.model_version || '-'}</td>
                    <td className="py-2.5 pr-3">{p.observation_date.slice(0, 10)}</td>
                    <td className="py-2.5 pr-3">
                      {p.result
                        ? `${p.result.mean_lst_c}°C (${p.result.min_lst_c}–${p.result.max_lst_c}°C)`
                        : p.status}
                    </td>
                    <td className="py-2.5 pr-3 font-semibold text-orange-600">
                      {p.result?.uhi_intensity_c != null ? `+${p.result.uhi_intensity_c} °C` : '-'}
                    </td>
                    <td className="py-2.5 pr-3">{p.result?.hotspot_count ?? 0}</td>
                    <td className="py-2.5">
                      {p.result && (
                        <button
                          onClick={() => handleDownloadRaster(p.id)}
                          className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Download className="h-3 w-3" /> GeoTIFF
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
