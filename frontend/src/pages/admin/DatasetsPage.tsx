import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Play, Upload } from 'lucide-react';
import { api } from '../../services/api';
import { ErrorCard, LoadingCard } from '../../components/StatusBanner';
import type { DatasetItem, StudyArea } from '../../types';

export function DatasetsPage() {
  const qc = useQueryClient();
  const [studyAreaId, setStudyAreaId] = useState(1);
  const [name, setName] = useState('Chennai Landsat 8/9 C2 L2');
  const [source, setSource] = useState('landsat_8_9');
  const [datasetType, setDatasetType] = useState('satellite');
  const [manifestPath, setManifestPath] = useState('data/raw/chennai/landsat/landsat_manifest.json');
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [msg, setMsg] = useState('');

  const { data: areas } = useQuery({
    queryKey: ['study-areas'],
    queryFn: async () => (await api.get<StudyArea[]>('/study-areas')).data,
  });

  const { data: datasets, isLoading, error } = useQuery({
    queryKey: ['datasets'],
    queryFn: async () => (await api.get<DatasetItem[]>('/datasets')).data,
  });

  const { data: prepJobs } = useQuery({
    queryKey: ['prep-jobs'],
    queryFn: async () => (await api.get('/preprocessing/jobs')).data,
    refetchInterval: 4000,
  });

  const importMut = useMutation({
    mutationFn: async () =>
      (await api.post('/datasets/import', {
        study_area_id: studyAreaId,
        name,
        source,
        dataset_type: datasetType,
        manifest_or_file_path: manifestPath,
      })).data,
    onSuccess: (d) => {
      setMsg(`Imported dataset #${d.id}: ${d.scenes_imported} scenes, ${d.climate_records_imported} climate rows.`);
      qc.invalidateQueries({ queryKey: ['datasets'] });
    },
  });

  const uploadMut = useMutation({
    mutationFn: async () => {
      if (!uploadFile) throw new Error('Select a file first');
      const fd = new FormData();
      fd.append('study_area_id', String(studyAreaId));
      fd.append('name', name);
      fd.append('source', source);
      fd.append('dataset_type', datasetType);
      fd.append('file', uploadFile);
      return (await api.post('/datasets/upload', fd, { headers: { 'Content-Type': 'multipart/form-data' } })).data;
    },
    onSuccess: (d) => {
      setMsg(`Uploaded dataset #${d.id} (${d.status}).`);
      qc.invalidateQueries({ queryKey: ['datasets'] });
    },
  });

  const prepMut = useMutation({
    mutationFn: async (datasetId: number) =>
      (await api.post('/preprocessing/start', { dataset_id: datasetId, grid_size: 256 })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['prep-jobs'] }),
  });

  const handleImport = (e: React.FormEvent) => {
    e.preventDefault();
    importMut.mutate();
  };

  if (isLoading) return <LoadingCard label="Loading datasets..." />;
  if (error) return <ErrorCard message="Failed to load datasets." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Dataset Management &amp; Preprocessing</h1>
        <p className="text-xs text-slate-500">Import downloaded Landsat/Sentinel/ERA5 manifests, upload files, and launch preprocessing jobs</p>
      </div>

      {msg && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800">{msg}</div>}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <form onSubmit={handleImport} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-bold text-slate-900">Import Local Manifest / Climate CSV</h2>
          <div className="grid grid-cols-2 gap-3">
            <select value={studyAreaId} onChange={(e) => setStudyAreaId(Number(e.target.value))} className="rounded-lg border border-slate-300 px-3 py-2 text-xs">
              {areas?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
            <select value={datasetType} onChange={(e) => setDatasetType(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-xs">
              <option value="satellite">Satellite</option>
              <option value="weather">Weather (ERA5)</option>
              <option value="geographical">Geographical</option>
            </select>
          </div>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Dataset Name" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs" />
          <input value={source} onChange={(e) => setSource(e.target.value)} placeholder="Source (landsat_8_9, era5_land)" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs" />
          <input value={manifestPath} onChange={(e) => setManifestPath(e.target.value)} placeholder="Path to manifest.json or .csv" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs font-mono" />
          <button type="submit" disabled={importMut.isPending} className="rounded-lg bg-blue-700 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-800">
            Import Dataset
          </button>
        </form>

        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-bold text-slate-900">Upload GeoTIFF / CSV / GeoJSON</h2>
          <input type="file" onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)} className="w-full rounded-lg border border-slate-300 p-2 text-xs" />
          <button
            type="button"
            onClick={() => uploadMut.mutate()}
            disabled={!uploadFile || uploadMut.isPending}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-600 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-700 disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" />
            Upload &amp; Validate
          </button>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="mb-3 text-sm font-bold text-slate-900">Registered Datasets</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3">ID</th>
                <th className="py-2 pr-3">Name</th>
                <th className="py-2 pr-3">Source / Type</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {datasets?.map((d) => (
                <tr key={d.id}>
                  <td className="py-2.5 pr-3 font-mono">#{d.id}</td>
                  <td className="py-2.5 pr-3 font-semibold">{d.name}</td>
                  <td className="py-2.5 pr-3">{d.source} ({d.dataset_type})</td>
                  <td className="py-2.5 pr-3">{d.status}</td>
                  <td className="py-2.5">
                    {d.dataset_type === 'satellite' && (
                      <button
                        onClick={() => prepMut.mutate(d.id)}
                        className="inline-flex items-center gap-1 rounded bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700 hover:bg-blue-100"
                      >
                        <Play className="h-3 w-3" /> Start Preprocessing
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {prepJobs && prepJobs.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-bold text-slate-900">Preprocessing Jobs</h2>
          <div className="space-y-2 text-xs">
            {prepJobs.map((j: { id: number; dataset_id: number; status: string; progress_pct: number; error_message?: string }) => (
              <div key={j.id} className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3 py-2">
                <span>Job #{j.id} (Dataset #{j.dataset_id})</span>
                <span className="font-semibold">{j.status} ({j.progress_pct}%)</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
