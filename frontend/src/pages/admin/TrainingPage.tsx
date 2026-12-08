import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Play, Square } from 'lucide-react';
import { api } from '../../services/api';
import { LoadingCard } from '../../components/StatusBanner';

export function TrainingPage() {
  const qc = useQueryClient();
  const [modelConfigId, setModelConfigId] = useState(2);
  const [featureSetId, setFeatureSetId] = useState(1);
  const [epochs, setEpochs] = useState(20);
  const [batchSize, setBatchSize] = useState(8);
  const [lr, setLr] = useState(0.005);
  const [seqLen, setSeqLen] = useState(3);

  const { data: models, isLoading } = useQuery({
    queryKey: ['models-list'],
    queryFn: async () => (await api.get('/models')).data,
  });

  const { data: jobs } = useQuery({
    queryKey: ['admin-jobs'],
    queryFn: async () => (await api.get('/admin/jobs')).data,
    refetchInterval: 3000,
  });

  const trainMut = useMutation({
    mutationFn: async () =>
      (await api.post('/models/train', {
        model_config_id: modelConfigId,
        feature_set_id: featureSetId,
        epochs,
        batch_size: batchSize,
        learning_rate: lr,
        sequence_length: seqLen,
      })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin-jobs'] }),
  });

  const cancelMut = useMutation({
    mutationFn: async (runId: number) => (await api.post(`/models/training/${runId}/cancel`)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin-jobs'] }),
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    trainMut.mutate();
  };

  if (isLoading) return <LoadingCard label="Loading model configurations..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Model Training Pipeline</h1>
        <p className="text-xs text-slate-500">Configure hyperparameters and run background training for Baseline, CNN, and CNN-LSTM</p>
      </div>

      <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-6">
        <div className="md:col-span-2">
          <label className="mb-1 block text-xs font-medium text-slate-700">Architecture</label>
          <select value={modelConfigId} onChange={(e) => setModelConfigId(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs">
            {models?.map((m: { id: number; name: string; architecture: string }) => (
              <option key={m.id} value={m.id}>{m.name} ({m.architecture})</option>
            ))}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Feature Set ID</label>
          <input type="number" min={1} value={featureSetId} onChange={(e) => setFeatureSetId(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs" />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Epochs</label>
          <input type="number" min={1} max={200} value={epochs} onChange={(e) => setEpochs(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs" />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Learning Rate</label>
          <input type="number" step="0.001" value={lr} onChange={(e) => setLr(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs" />
        </div>
        <div className="flex items-end">
          <button type="submit" disabled={trainMut.isPending} className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-blue-700 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-800">
            <Play className="h-3.5 w-3.5" /> Start Training
          </button>
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Batch Size</label>
          <input type="number" min={1} max={64} value={batchSize} onChange={(e) => setBatchSize(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs" />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Seq Len (LSTM)</label>
          <input type="number" min={1} max={12} value={seqLen} onChange={(e) => setSeqLen(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs" />
        </div>
      </form>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="mb-3 text-sm font-bold text-slate-900">Training Runs</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3">Run ID</th>
                <th className="py-2 pr-3">Model</th>
                <th className="py-2 pr-3">Version</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">Epoch</th>
                <th className="py-2 pr-3">Best Val Loss</th>
                <th className="py-2">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {jobs?.training_runs?.map((r: { id: number; model_name: string; version: string; status: string; current_epoch: number; total_epochs: number; best_val_loss?: number }) => (
                <tr key={r.id}>
                  <td className="py-2.5 pr-3 font-mono">#{r.id}</td>
                  <td className="py-2.5 pr-3 font-semibold">{r.model_name}</td>
                  <td className="py-2.5 pr-3 font-mono">{r.version}</td>
                  <td className="py-2.5 pr-3">{r.status}</td>
                  <td className="py-2.5 pr-3">{r.current_epoch}/{r.total_epochs}</td>
                  <td className="py-2.5 pr-3">{r.best_val_loss ?? '-'}</td>
                  <td className="py-2.5">
                    {r.status === 'running' && (
                      <button onClick={() => cancelMut.mutate(r.id)} className="inline-flex items-center gap-1 rounded bg-red-50 px-2 py-1 text-[11px] font-semibold text-red-700">
                        <Square className="h-3 w-3" /> Stop
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
