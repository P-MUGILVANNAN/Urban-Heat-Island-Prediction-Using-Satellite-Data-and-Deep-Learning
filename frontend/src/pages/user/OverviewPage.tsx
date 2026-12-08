import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Flame, MapPin, Satellite, Thermometer } from 'lucide-react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../../services/api';
import { EmptyState, ErrorCard, LoadingCard } from '../../components/StatusBanner';
import type { StudyArea } from '../../types';

export function OverviewPage() {
  const [selectedAreaId, setSelectedAreaId] = useState<number | undefined>(undefined);

  const { data: areas } = useQuery({
    queryKey: ['study-areas'],
    queryFn: async () => (await api.get<StudyArea[]>('/study-areas')).data,
  });

  const { data: overview, isLoading, error } = useQuery({
    queryKey: ['user-overview', selectedAreaId],
    queryFn: async () => (await api.get('/dashboard/overview', { params: { study_area_id: selectedAreaId } })).data,
  });

  if (isLoading) return <LoadingCard label="Loading Chennai study area overview..." />;
  if (error) return <ErrorCard message="Failed to load dashboard overview from backend." />;
  if (!overview?.study_area) {
    return <EmptyState title="No Study Area Configured" description="Ask an administrator to configure a study area and import satellite datasets." />;
  }

  const temp = overview.temperature_summary || {};
  const obs = overview.latest_observation;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Research Dashboard Overview</h1>
          <p className="text-xs text-slate-500">Real-time satellite observations, Land Surface Temperature (LST), and UHI hotspots</p>
        </div>
        {areas && areas.length > 0 && (
          <select
            value={selectedAreaId ?? overview.study_area.id}
            onChange={(e) => setSelectedAreaId(Number(e.target.value))}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700"
          >
            {areas.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.city})
              </option>
            ))}
          </select>
        )}
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Selected Study Area</span>
            <MapPin className="h-4 w-4 text-teal-600" />
          </div>
          <div className="mt-2 text-lg font-bold text-slate-900">{overview.study_area.city}, {overview.study_area.state}</div>
          <div className="mt-1 text-xs text-slate-500">
            {overview.study_area.min_lat.toFixed(2)}°N–{overview.study_area.max_lat.toFixed(2)}°N, {overview.study_area.min_lon.toFixed(2)}°E–{overview.study_area.max_lon.toFixed(2)}°E
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Mean Surface Temp (LST)</span>
            <Thermometer className="h-4 w-4 text-orange-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-slate-900">
            {temp.mean_lst_c != null ? `${temp.mean_lst_c} °C` : 'No Data'}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {temp.min_lst_c != null ? `Min ${temp.min_lst_c}°C · Max ${temp.max_lst_c}°C` : 'Run preprocessing or prediction'}
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Detected Heat Hotspots</span>
            <Flame className="h-4 w-4 text-red-500" />
          </div>
          <div className="mt-2 text-2xl font-bold text-slate-900">{overview.detected_hotspots ?? 0}</div>
          <div className="mt-1 text-xs text-slate-500">
            {temp.uhi_intensity_c != null ? `Surface UHI Intensity: +${temp.uhi_intensity_c} °C` : 'Pending prediction'}
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Latest Satellite Pass</span>
            <Satellite className="h-4 w-4 text-blue-600" />
          </div>
          <div className="mt-2 text-sm font-bold text-slate-900">
            {obs ? new Date(obs.acquisition_date).toLocaleDateString() : 'Not Imported'}
          </div>
          <div className="mt-1 truncate text-xs text-slate-500">
            {obs ? `${obs.satellite} · Cloud ${obs.cloud_cover_pct?.toFixed(1)}%` : 'No satellite scenes in DB'}
          </div>
        </div>
      </div>

      {/* Climate Trend Chart */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="mb-1 text-sm font-bold text-slate-900">ERA5 Historical Air Temperature Trend (2m)</h2>
        <p className="mb-4 text-xs text-slate-500">
          Meteorological air temperature is tracked separately from satellite Land Surface Temperature (LST).
        </p>
        {overview.climate_trend && overview.climate_trend.length > 0 ? (
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={overview.climate_trend}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis unit="°C" tick={{ fontSize: 11 }} />
                <Tooltip />
                <Line type="monotone" dataKey="air_temp_c" name="Air Temp (°C)" stroke="#0d9488" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <EmptyState title="No Climate Records Imported" description="Import ERA5 meteorological records in Admin Dataset Management to view air temperature trends." />
        )}
      </div>
    </div>
  );
}
