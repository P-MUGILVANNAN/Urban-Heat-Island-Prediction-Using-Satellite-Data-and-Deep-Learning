import { useQuery } from '@tanstack/react-query';
import { api } from '../../services/api';
import { EmptyState, LoadingCard } from '../../components/StatusBanner';
import type { PredictionItem } from '../../types';

export function PredictionsAdminPage() {
  const { data: predictions, isLoading } = useQuery({
    queryKey: ['admin-predictions'],
    queryFn: async () => (await api.get<PredictionItem[]>('/predictions')).data,
  });

  if (isLoading) return <LoadingCard label="Loading prediction requests..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Prediction Requests Management</h1>
        <p className="text-xs text-slate-500">Monitor all user and system LST prediction requests</p>
      </div>
      {!predictions || predictions.length === 0 ? (
        <EmptyState title="No Predictions" description="No prediction requests have been submitted yet." />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-3">ID</th>
                  <th className="py-2 pr-3">Study Area</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Model</th>
                  <th className="py-2 pr-3">Mean LST</th>
                  <th className="py-2">Hotspots</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {predictions.map((p) => (
                  <tr key={p.id}>
                    <td className="py-2.5 pr-3 font-mono">#{p.id}</td>
                    <td className="py-2.5 pr-3">{p.study_area_name}</td>
                    <td className="py-2.5 pr-3">{p.status}</td>
                    <td className="py-2.5 pr-3">{p.result?.model_version ?? '-'}</td>
                    <td className="py-2.5 pr-3">{p.result ? `${p.result.mean_lst_c}°C` : '-'}</td>
                    <td className="py-2.5">{p.result?.hotspot_count ?? 0}</td>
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
