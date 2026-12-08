import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Play } from 'lucide-react';
import { api } from '../../services/api';
import { LoadingCard } from '../../components/StatusBanner';
import type { ModelComparisonRow } from '../../types';

export function EvaluationPage() {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ['model-comparison'],
    queryFn: async () => (await api.get<{ models: ModelComparisonRow[] }>('/models/comparison')).data,
  });

  const evalMut = useMutation({
    mutationFn: async () => (await api.post('/models/evaluate', {})).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['model-comparison'] }),
  });

  const deployMut = useMutation({
    mutationFn: async (configId: number) => (await api.post(`/models/${configId}/deploy`)).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['model-comparison'] }),
  });

  if (isLoading) return <LoadingCard label="Loading model evaluation..." />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Model Evaluation &amp; Deployment</h1>
          <p className="text-xs text-slate-500">Evaluate trained checkpoints on held-out test blocks and deploy the best model</p>
        </div>
        <button
          onClick={() => evalMut.mutate()}
          disabled={evalMut.isPending}
          className="inline-flex items-center gap-1.5 rounded-lg bg-blue-700 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-800"
        >
          <Play className="h-3.5 w-3.5" /> Run Held-Out Test Evaluation
        </button>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3">Model</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">MAE (°C)</th>
                <th className="py-2 pr-3">RMSE (°C)</th>
                <th className="py-2 pr-3">R² Score</th>
                <th className="py-2">Deploy</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data?.models?.map((m) => (
                <tr key={m.model_config_id}>
                  <td className="py-3 pr-3 font-semibold">{m.model_name}</td>
                  <td className="py-3 pr-3">{m.status}</td>
                  <td className="py-3 pr-3">{m.mae ?? m.status}</td>
                  <td className="py-3 pr-3 font-semibold">{m.rmse ?? m.status}</td>
                  <td className="py-3 pr-3">{m.r2_score ?? m.status}</td>
                  <td className="py-3">
                    {m.is_deployed ? (
                      <span className="inline-flex items-center gap-1 rounded bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                        <CheckCircle2 className="h-3 w-3" /> Deployed
                      </span>
                    ) : (
                      <button
                        onClick={() => deployMut.mutate(m.model_config_id)}
                        disabled={m.status !== 'Evaluated'}
                        className="rounded border border-slate-300 px-2.5 py-1 text-[11px] font-medium hover:bg-slate-50 disabled:opacity-40"
                      >
                        Set Deployed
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
