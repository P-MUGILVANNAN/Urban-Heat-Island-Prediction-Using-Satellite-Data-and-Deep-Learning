import { useQuery } from '@tanstack/react-query';
import { api } from '../../services/api';
import { LoadingCard } from '../../components/StatusBanner';

export function SettingsAdminPage() {
  const { data: health, isLoading } = useQuery({
    queryKey: ['system-health'],
    queryFn: async () => (await api.get('/admin/system-health')).data,
  });

  const { data: settingsList } = useQuery({
    queryKey: ['admin-settings'],
    queryFn: async () => (await api.get('/admin/settings')).data,
  });

  if (isLoading) return <LoadingCard label="Loading system health..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">System Settings &amp; Health</h1>
        <p className="text-xs text-slate-500">Database connectivity, compute environment, disk capacity, and data source credentials</p>
      </div>

      {health && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm text-xs space-y-2">
            <h2 className="text-sm font-bold text-slate-900">Compute &amp; Database Health</h2>
            <div>Database Connected: <b>{String(health.database_connected)}</b> ({health.database_dialect})</div>
            <div>PyTorch Version: <b>{health.torch_version}</b></div>
            <div>CUDA GPU Available: <b>{String(health.cuda_available)}</b></div>
            <div>Disk Free: <b>{health.disk_free_gb} GB</b> / {health.disk_total_gb} GB</div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm text-xs space-y-2">
            <h2 className="text-sm font-bold text-slate-900">Data Source Credentials</h2>
            <div>Public STAC &amp; Open-Meteo ERA5: <b>Available</b></div>
            <div>USGS EarthExplorer M2M: <b>{health.data_sources?.usgs_earthexplorer_configured ? 'Configured' : 'Not Configured'}</b></div>
            <div>Copernicus Data Space: <b>{health.data_sources?.copernicus_dataspace_configured ? 'Configured' : 'Not Configured'}</b></div>
            <div>Copernicus CDS API: <b>{health.data_sources?.copernicus_cds_configured ? 'Configured' : 'Not Configured'}</b></div>
          </div>
        </div>
      )}

      {settingsList && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-bold text-slate-900">Configured System Parameters</h2>
          <div className="space-y-3 text-xs">
            {settingsList.map((s: { key: string; description?: string; value_json: Record<string, unknown> }) => (
              <div key={s.key} className="rounded-lg border border-slate-100 bg-slate-50 p-3">
                <div className="font-mono font-bold text-slate-800">{s.key}</div>
                <div className="text-slate-500">{s.description}</div>
                <pre className="mt-2 overflow-x-auto rounded bg-white p-2 text-[11px] text-slate-700">
                  {JSON.stringify(s.value_json, null, 2)}
                </pre>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
