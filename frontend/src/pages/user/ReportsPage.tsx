import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, FileText, Loader2 } from 'lucide-react';
import { api } from '../../services/api';
import { EmptyState, ErrorCard, LoadingCard } from '../../components/StatusBanner';
import type { PredictionItem, StudyArea } from '../../types';

export function ReportsPage() {
  const qc = useQueryClient();
  const [studyAreaId, setStudyAreaId] = useState<number>(1);
  const [predictionId, setPredictionId] = useState<string>('');
  const [format, setFormat] = useState<'pdf' | 'csv' | 'geojson'>('pdf');

  const { data: areas } = useQuery({
    queryKey: ['study-areas'],
    queryFn: async () => (await api.get<StudyArea[]>('/study-areas')).data,
  });

  const { data: predictions } = useQuery({
    queryKey: ['predictions-list'],
    queryFn: async () => (await api.get<PredictionItem[]>('/predictions')).data,
  });

  const { data: reports, isLoading, error } = useQuery({
    queryKey: ['reports-list'],
    queryFn: async () => (await api.get('/reports')).data,
  });

  const genMutation = useMutation({
    mutationFn: async () =>
      (
        await api.post('/reports/generate', {
          study_area_id: studyAreaId,
          prediction_id: predictionId ? Number(predictionId) : null,
          report_format: format,
        })
      ).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['reports-list'] }),
  });

  const handleDownload = async (id: number, title: string, fmt: string) => {
    const res = await api.get(`/reports/${id}/download`, { responseType: 'blob' });
    const url = URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${title.replace(/\s+/g, '_')}.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Research Reports &amp; Exports</h1>
        <p className="text-xs text-slate-500">Generate PDF research reports, CSV hotspot tables, and GeoJSON layers from actual results</p>
      </div>

      <div className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-4">
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Study Area</label>
          <select value={studyAreaId} onChange={(e) => setStudyAreaId(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
            {areas?.map((a) => (
              <option key={a.id} value={a.id}>{a.name}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Prediction (Optional)</label>
          <select value={predictionId} onChange={(e) => setPredictionId(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">Latest Completed</option>
            {predictions?.filter((p) => p.result).map((p) => (
              <option key={p.id} value={p.id}>#{p.id} · {p.result?.model_version}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1 block text-xs font-medium text-slate-700">Export Format</label>
          <select value={format} onChange={(e) => setFormat(e.target.value as 'pdf' | 'csv' | 'geojson')} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="pdf">PDF Research Report</option>
            <option value="csv">CSV Data Table</option>
            <option value="geojson">GeoJSON Hotspots</option>
          </select>
        </div>

        <div className="flex items-end">
          <button
            onClick={() => genMutation.mutate()}
            disabled={genMutation.isPending}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-teal-600 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-700 disabled:opacity-60"
          >
            {genMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileText className="h-4 w-4" />}
            Generate Report
          </button>
        </div>
      </div>

      {isLoading ? (
        <LoadingCard label="Loading generated reports..." />
      ) : error ? (
        <ErrorCard message="Failed to load reports." />
      ) : !reports || reports.length === 0 ? (
        <EmptyState title="No Reports Generated" description="Generate a PDF, CSV, or GeoJSON report above." />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-bold text-slate-900">Generated Reports</h2>
          <div className="divide-y divide-slate-100">
            {reports.map((r: { id: number; title: string; report_format: string; created_at: string }) => (
              <div key={r.id} className="flex items-center justify-between py-3 text-sm">
                <div>
                  <div className="font-semibold text-slate-900">{r.title}</div>
                  <div className="text-xs text-slate-500">
                    Format: {r.report_format.toUpperCase()} · {new Date(r.created_at).toLocaleString()}
                  </div>
                </div>
                <button
                  onClick={() => handleDownload(r.id, r.title, r.report_format)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  <Download className="h-3.5 w-3.5" />
                  Download
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
