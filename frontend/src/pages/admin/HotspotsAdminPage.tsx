import { useQuery } from '@tanstack/react-query';
import { api } from '../../services/api';
import { EmptyState, LoadingCard } from '../../components/StatusBanner';
import type { HotspotItem } from '../../types';

export function HotspotsAdminPage() {
  const { data: stats } = useQuery({
    queryKey: ['hotspot-stats'],
    queryFn: async () => (await api.get('/hotspots/statistics')).data,
  });

  const { data: hotspots, isLoading } = useQuery({
    queryKey: ['hotspots-all'],
    queryFn: async () => (await api.get<HotspotItem[]>('/hotspots')).data,
  });

  if (isLoading) return <LoadingCard label="Loading hotspot analysis..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Hotspot Analysis</h1>
        <p className="text-xs text-slate-500">Regional Urban Heat Island hotspot clusters and severity distribution</p>
      </div>

      {stats && (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs text-slate-500">Total Hotspots</div>
            <div className="mt-1 text-2xl font-bold">{stats.total_hotspots}</div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs text-slate-500">Total Hotspot Area</div>
            <div className="mt-1 text-2xl font-bold">{stats.total_area_km2} km²</div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs text-slate-500">Max Hotspot Temp</div>
            <div className="mt-1 text-2xl font-bold text-red-600">{stats.max_temp_c ?? '-'} °C</div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs text-slate-500">Avg Hotspot Temp</div>
            <div className="mt-1 text-2xl font-bold">{stats.avg_temp_c ?? '-'} °C</div>
          </div>
        </div>
      )}

      {!hotspots || hotspots.length === 0 ? (
        <EmptyState title="No Hotspots Detected" description="Run a temperature prediction to detect urban heat hotspot clusters." />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-3">Cluster</th>
                  <th className="py-2 pr-3">Severity</th>
                  <th className="py-2 pr-3">Area (km²)</th>
                  <th className="py-2 pr-3">Mean / Max LST</th>
                  <th className="py-2 pr-3">Anomaly</th>
                  <th className="py-2">Centroid</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {hotspots.map((h) => (
                  <tr key={h.id}>
                    <td className="py-2 pr-3 font-mono">#{h.cluster_id}</td>
                    <td className="py-2 pr-3 font-semibold">{h.severity}</td>
                    <td className="py-2 pr-3">{h.area_km2}</td>
                    <td className="py-2 pr-3">{h.mean_temp_c}°C / {h.max_temp_c}°C</td>
                    <td className="py-2 pr-3">+{h.anomaly_c}°C</td>
                    <td className="py-2 font-mono">{h.centroid_lat}, {h.centroid_lon}</td>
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
