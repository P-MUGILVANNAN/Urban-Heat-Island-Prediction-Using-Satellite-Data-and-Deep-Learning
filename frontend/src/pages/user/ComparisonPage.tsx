import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../../services/api';
import { EmptyState, ErrorCard, LoadingCard } from '../../components/StatusBanner';
import type { ModelComparisonRow } from '../../types';

export function ComparisonPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['model-comparison'],
    queryFn: async () => (await api.get<{ primary_metric: string; models: ModelComparisonRow[] }>('/models/comparison')).data,
  });

  if (isLoading) return <LoadingCard label="Loading model evaluation metrics..." />;
  if (error) return <ErrorCard message="Failed to load model comparison." />;

  const models = data?.models ?? [];
  const evaluated = models.filter((m) => m.status === 'Evaluated');
  const scatterModel = evaluated.find((m) => m.is_best_overall) ?? evaluated[0];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Model Performance Comparison</h1>
        <p className="text-xs text-slate-500">
          Held-out test set evaluation comparing Baseline, CNN (Spatial Estimation), and CNN-LSTM (Temporal Forecasting). Primary metric: RMSE.
        </p>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-4">Model</th>
                <th className="py-2 pr-4">Task Type</th>
                <th className="py-2 pr-4">Status</th>
                <th className="py-2 pr-4">MAE (°C)</th>
                <th className="py-2 pr-4">RMSE (°C)</th>
                <th className="py-2 pr-4">R² Score</th>
                <th className="py-2">Bias (°C)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {models.map((m) => (
                <tr key={m.model_config_id}>
                  <td className="py-3 pr-4 font-semibold text-slate-900">
                    {m.model_name}{' '}
                    {m.is_best_overall && (
                      <span className="ml-1 rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-bold text-emerald-800">
                        Best
                      </span>
                    )}
                  </td>
                  <td className="py-3 pr-4">{m.task_type.replace('_', ' ')}</td>
                  <td className="py-3 pr-4">{m.status}</td>
                  <td className="py-3 pr-4">{m.mae ?? m.status}</td>
                  <td className="py-3 pr-4 font-semibold">{m.rmse ?? m.status}</td>
                  <td className="py-3 pr-4">{m.r2_score ?? m.status}</td>
                  <td className="py-3">{m.bias_mean_error ?? '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {evaluated.length === 0 ? (
        <EmptyState title="Models Not Evaluated Yet" description="Train and evaluate models in the Admin Dashboard to view actual vs predicted scatter plots and error distributions." />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-bold text-slate-900">MAE &amp; RMSE Comparison (°C)</h2>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={evaluated}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="model_name" tick={{ fontSize: 11 }} />
                  <YAxis unit="°C" tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="mae" name="MAE (°C)" fill="#0d9488" />
                  <Bar dataKey="rmse" name="RMSE (°C)" fill="#2563eb" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {scatterModel?.details_json?.scatter_samples && (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-bold text-slate-900">
                Actual vs Predicted LST ({scatterModel.model_name})
              </h2>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis type="number" dataKey="actual" name="Actual LST" unit="°C" tick={{ fontSize: 11 }} domain={['auto', 'auto']} />
                    <YAxis type="number" dataKey="predicted" name="Predicted LST" unit="°C" tick={{ fontSize: 11 }} domain={['auto', 'auto']} />
                    <Tooltip cursor={{ strokeDasharray: '3 3' }} />
                    <Scatter data={scatterModel.details_json.scatter_samples} fill="#0f766e" />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {scatterModel?.details_json?.residual_histogram && (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-bold text-slate-900">
                Prediction Residual Distribution ({scatterModel.model_name})
              </h2>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={scatterModel.details_json.residual_histogram}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="bin" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="count" name="Pixel Count" fill="#6366f1" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {evaluated.find((m) => m.history_json && m.history_json.length > 1)?.history_json && (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-bold text-slate-900">
                Training vs Validation Loss Curve ({evaluated.find((m) => m.history_json && m.history_json.length > 1)?.model_name})
              </h2>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={evaluated.find((m) => m.history_json && m.history_json.length > 1)?.history_json ?? []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="epoch" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="train_loss" name="Train Loss" stroke="#0d9488" strokeWidth={2} />
                    <Line type="monotone" dataKey="val_loss" name="Val Loss" stroke="#dc2626" strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
