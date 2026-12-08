import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../../services/api';
import { EmptyState, LoadingCard } from '../../components/StatusBanner';
import type { DatasetItem } from '../../types';

export function AnalysisPage() {
  const { data: datasets, isLoading } = useQuery({
    queryKey: ['datasets'],
    queryFn: async () => (await api.get<DatasetItem[]>('/datasets')).data,
  });

  const satDs = datasets?.find((d) => d.dataset_type === 'satellite');
  const { data: features } = useQuery({
    queryKey: ['features-detail', satDs?.id],
    enabled: satDs != null,
    retry: false,
    queryFn: async () => (await api.get(`/features/${satDs!.id}`)).data,
  });

  if (isLoading) return <LoadingCard label="Loading environmental analysis..." />;

  const scenes = features?.stats_json?.scenes ?? [];
  if (scenes.length === 0) {
    return <EmptyState title="No Environmental Feature Data" description="Run feature extraction on a preprocessed satellite dataset to analyze NDVI, NDBI, and LST relationships." />;
  }

  const chartData = scenes.map((s: { acquisition_date: string; stats: { ndvi_mean: number; ndbi_mean: number; lst_mean_c: number; corr_ndvi_lst: number; corr_ndbi_lst: number; ndvi_low_veg_pct: number; ndbi_builtup_pct: number } }) => ({
    date: s.acquisition_date.slice(0, 10),
    ndvi: s.stats.ndvi_mean,
    ndbi: s.stats.ndbi_mean,
    lst: s.stats.lst_mean_c,
    corrNdvi: s.stats.corr_ndvi_lst,
    corrNdbi: s.stats.corr_ndbi_lst,
    lowVegPct: s.stats.ndvi_low_veg_pct,
    builtupPct: s.stats.ndbi_builtup_pct,
  }));

  const latest = chartData[chartData.length - 1];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Environmental &amp; Spectral Analysis</h1>
        <p className="text-xs text-slate-500">Vegetation (NDVI), Built-up (NDBI), and Land Surface Temperature correlations across observations</p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs text-slate-500">Latest Mean NDVI</div>
          <div className="mt-1 text-2xl font-bold text-emerald-700">{latest.ndvi}</div>
          <div className="mt-1 text-[11px] text-slate-500">Low-vegetation (&lt;0.2): {latest.lowVegPct}%</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs text-slate-500">Latest Mean NDBI</div>
          <div className="mt-1 text-2xl font-bold text-orange-600">{latest.ndbi}</div>
          <div className="mt-1 text-[11px] text-slate-500">Built-up indicator (&gt;0): {latest.builtupPct}%</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs text-slate-500">NDVI vs LST Correlation</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">{latest.corrNdvi}</div>
          <div className="mt-1 text-[11px] text-slate-500">Negative = vegetation cooling effect</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs text-slate-500">NDBI vs LST Correlation</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">{latest.corrNdbi}</div>
          <div className="mt-1 text-[11px] text-slate-500">Positive = urban surface warming</div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-bold text-slate-900">Historical Mean LST Trend (°C)</h2>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis unit="°C" tick={{ fontSize: 11 }} />
                <Tooltip />
                <Line type="monotone" dataKey="lst" name="Mean LST (°C)" stroke="#dc2626" strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-bold text-slate-900">NDVI vs NDBI Across Satellite Dates</h2>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="ndvi" name="Mean NDVI" fill="#10b981" />
                <Bar dataKey="ndbi" name="Mean NDBI" fill="#f97316" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
