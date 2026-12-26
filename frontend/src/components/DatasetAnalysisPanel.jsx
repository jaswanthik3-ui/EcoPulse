import { useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  Car,
  Droplets,
  ExternalLink,
  FileSpreadsheet,
  FileText,
  Gauge,
  Loader2,
  ShieldCheck,
  Sparkles,
  Zap,
} from 'lucide-react';
import {
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  exportDatasetExcel,
  exportDatasetPdf,
  generateDatasetRecommendations,
} from '../api/client.js';

const PIE_COLORS = ['#f59e0b', '#0ea5e9', '#8b5cf6'];

const fmt = (val, unit = '') => {
  if (val === null || val === undefined) return 'Data Not Provided';
  const n = Number(val);
  if (!Number.isFinite(n)) return 'Data Not Provided';
  return `${n.toLocaleString(undefined, { maximumFractionDigits: 3 })}${unit ? ` ${unit}` : ''}`;
};

const statusStyle = (label = '') => {
  const u = label.toUpperCase();
  if (u.startsWith('HIGH') || u.startsWith('ABOVE')) return 'bg-rose-50 border-rose-200 text-rose-800';
  if (u.startsWith('LOW') || u.startsWith('BELOW')) return 'bg-emerald-50 border-emerald-200 text-emerald-800';
  if (u.startsWith('AT ') || u.startsWith('WITHIN')) return 'bg-amber-50 border-amber-200 text-amber-800';
  return 'bg-slate-50 border-slate-200 text-slate-700';
};

function DatasetAnalysisPanel({
  analysis,
  initialRecommendations = null,
  onOpenFullPage,
  onBack,
  isFullPage = false,
}) {
  const [recs, setRecs] = useState(initialRecommendations);
  const [recLoading, setRecLoading] = useState(false);
  const [recError, setRecError] = useState('');
  const [exporting, setExporting] = useState('');

  if (!analysis) return null;

  const pct = analysis.contribution_pct || {};
  const statusLabel = analysis.classification_status || 'THRESHOLD NOT CONFIGURED';
  const pieData = [
    analysis.electricity_emissions_kg != null && { name: 'Electricity', value: analysis.electricity_emissions_kg },
    analysis.water_emissions_kg != null && { name: 'Water', value: analysis.water_emissions_kg },
    analysis.fuel_emissions_kg != null && { name: 'Fuel', value: analysis.fuel_emissions_kg },
  ].filter(Boolean);

  const handleExport = async (kind) => {
    setExporting(kind);
    try {
      const res = kind === 'pdf'
        ? await exportDatasetPdf(analysis.dataset_id)
        : await exportDatasetExcel(analysis.dataset_id);
      const url = window.URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = res.headers?.['x-report-filename'] || `ecopulse_dataset.${kind === 'pdf' ? 'pdf' : 'xlsx'}`;
      a.click();
      window.URL.revokeObjectURL(url);
    } finally {
      setExporting('');
    }
  };

  const handleGenerateRecs = async () => {
    setRecLoading(true);
    setRecError('');
    try {
      const res = await generateDatasetRecommendations(analysis.dataset_id);
      setRecs(res);
    } catch (err) {
      setRecError(err?.response?.data?.detail || 'Unable to generate AI recommendations right now.');
    } finally {
      setRecLoading(false);
    }
  };

  return (
    <section className="eco-card p-6 space-y-5 border-eco-200" data-testid="dataset-analysis-panel">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1 min-w-0">
          {isFullPage && onBack && (
            <button type="button" onClick={onBack} className="eco-btn-secondary py-1.5 px-3 text-xs mb-2">
              <ArrowLeft size={13} /> Back to Dataset Import
            </button>
          )}
          <p className="text-[11px] font-bold uppercase tracking-wider text-eco-700">
            Individual CSV Dataset Carbon Analysis
          </p>
          <h3 className="text-xl font-extrabold text-forest-900 truncate" data-testid="dataset-analysis-filename">
            {analysis.original_filename}
          </h3>
          <p className="text-xs text-slate-500">
            {analysis.record_count} imported records · Period: <strong>{analysis.reporting_label}</strong> ({analysis.start_date} to {analysis.end_date}) · Factor {analysis.factor_version}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!isFullPage && onOpenFullPage && (
            <button type="button" onClick={() => onOpenFullPage(analysis.dataset_id)} className="eco-btn-primary py-2 px-3 text-xs">
              <ExternalLink size={13} /> View Full Analysis
            </button>
          )}
          <button type="button" disabled={exporting !== ''} onClick={() => handleExport('pdf')} className="eco-btn-secondary py-2 px-3 text-xs">
            <FileText size={13} /> {exporting === 'pdf' ? 'Exporting...' : 'Download PDF'}
          </button>
          <button type="button" disabled={exporting !== ''} onClick={() => handleExport('excel')} className="eco-btn-secondary py-2 px-3 text-xs">
            <FileSpreadsheet size={13} /> {exporting === 'excel' ? 'Exporting...' : 'Download Excel'}
          </button>
        </div>
      </div>

      {/* Prominent Total CO2e + High/Low Status Banner */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="md:col-span-2 rounded-2xl bg-gradient-to-br from-forest-900 to-eco-700 p-5 text-white flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-emerald-200">Total Dataset CO₂e Emissions</p>
            <p className="text-3xl font-extrabold mt-1" data-testid="dataset-total-co2e">
              {fmt(analysis.total_emissions_kg)} <span className="text-sm font-medium text-emerald-100">kg CO₂e</span>
            </p>
            <p className="text-xs text-emerald-100 mt-1">
              Avg daily: <strong>{fmt(analysis.average_daily_emissions_kg, 'kg CO₂e/day')}</strong>
              {analysis.highest_emission_day && (
                <span> · Peak: {analysis.highest_emission_day.date} ({fmt(analysis.highest_emission_day.total_emissions_kg, 'kg')})</span>
              )}
              {analysis.lowest_emission_day && (
                <span> · Lowest: {analysis.lowest_emission_day.date} ({fmt(analysis.lowest_emission_day.total_emissions_kg, 'kg')})</span>
              )}
            </p>
          </div>
        </div>

        <div className={`rounded-2xl border p-5 flex flex-col justify-center ${statusStyle(statusLabel)}`}>
          <p className="text-[10px] font-bold uppercase tracking-wider opacity-80">
            {analysis.account_type === 'organization' ? 'Threshold Classification' : 'Household Benchmark Status'}
          </p>
          <p className="text-base font-extrabold mt-1 flex items-center gap-1.5" data-testid="dataset-classification-status">
            {statusLabel.startsWith('HIGH') || statusLabel.startsWith('ABOVE')
              ? <AlertTriangle size={18} />
              : statusLabel.startsWith('LOW') || statusLabel.startsWith('BELOW')
              ? <ShieldCheck size={18} />
              : <Gauge size={18} />}
            {statusLabel}
          </p>
          {analysis.threshold_kg_co2e != null && (
            <p className="text-xs mt-1 opacity-85">
              Threshold: {fmt(analysis.threshold_kg_co2e, 'kg CO₂e')}
              {analysis.threshold_variance_pct != null && ` (${analysis.threshold_variance_pct > 0 ? '+' : ''}${analysis.threshold_variance_pct}%)`}
            </p>
          )}
        </div>
      </div>

      {/* Breakdown Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="rounded-2xl bg-amber-50/70 border border-amber-100 p-4">
          <p className="text-xs font-semibold text-amber-800 flex items-center gap-1.5"><Zap size={14} /> Electricity CO₂e</p>
          <p className="text-xl font-extrabold text-slate-900 mt-1" data-testid="dataset-elec-co2e">
            {analysis.electricity_emissions_kg != null ? fmt(analysis.electricity_emissions_kg, 'kg CO₂e') : 'Data Not Provided'}
          </p>
          <p className="text-xs text-slate-600">
            {analysis.electricity_kwh != null ? `${fmt(analysis.electricity_kwh, 'kWh')} (${pct.electricity ?? 0}%)` : 'Unavailable'}
          </p>
        </div>
        <div className="rounded-2xl bg-sky-50/70 border border-sky-100 p-4">
          <p className="text-xs font-semibold text-sky-800 flex items-center gap-1.5"><Droplets size={14} /> Water CO₂e</p>
          <p className="text-xl font-extrabold text-slate-900 mt-1" data-testid="dataset-water-co2e">
            {analysis.water_emissions_kg != null ? fmt(analysis.water_emissions_kg, 'kg CO₂e') : 'Data Not Provided'}
          </p>
          <p className="text-xs text-slate-600">
            {analysis.water_litres != null ? `${fmt(analysis.water_litres, 'Litres')} (${pct.water ?? 0}%)` : 'Unavailable'}
          </p>
        </div>
        <div className="rounded-2xl bg-purple-50/70 border border-purple-100 p-4">
          <p className="text-xs font-semibold text-purple-800 flex items-center gap-1.5"><Car size={14} /> Fuel CO₂e</p>
          <p className="text-xl font-extrabold text-slate-900 mt-1" data-testid="dataset-fuel-co2e">
            {analysis.fuel_emissions_kg != null ? fmt(analysis.fuel_emissions_kg, 'kg CO₂e') : 'Data Not Provided'}
          </p>
          <p className="text-xs text-slate-600">
            {analysis.fuel_litres != null
              ? `${fmt(analysis.fuel_litres, 'L')} (${pct.fuel ?? 0}%)`
              : 'Unavailable'}
            {analysis.petrol_litres != null && ` · Petrol: ${fmt(analysis.petrol_litres, 'L')}`}
            {analysis.diesel_litres != null && ` · Diesel: ${fmt(analysis.diesel_litres, 'L')}`}
          </p>
        </div>
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 rounded-2xl border border-eco-100 bg-white p-4">
          <h4 className="font-bold text-sm text-slate-900 mb-3">Daily Emissions Trend (kg CO₂e)</h4>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={analysis.daily_trend || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2f2e7" />
                <XAxis dataKey="date" tick={{ fontSize: 10 }} minTickGap={18} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Line type="monotone" dataKey="total_emissions_kg" name="Total CO₂e (kg)" stroke="#168d48" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="rounded-2xl border border-eco-100 bg-white p-4">
          <h4 className="font-bold text-sm text-slate-900 mb-3">Source Contribution</h4>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={pieData} dataKey="value" nameKey="name" innerRadius={42} outerRadius={74} paddingAngle={3}>
                  {pieData.map((_, i) => <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />)}
                </Pie>
                <Tooltip />
                <Legend />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Top 5 Highest-Emission Days + AI Recommendations */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="rounded-2xl border border-eco-100 bg-white p-4">
          <h4 className="font-bold text-sm text-slate-900 mb-2">Top 5 Highest-Emission Days</h4>
          <table className="w-full text-xs text-left">
            <thead>
              <tr className="border-b border-eco-100 text-slate-500">
                <th className="py-1.5">Rank</th>
                <th className="py-1.5">Date</th>
                <th className="py-1.5 text-right">Emissions (kg CO₂e)</th>
              </tr>
            </thead>
            <tbody>
              {(analysis.top_5_highest_days || []).map((d, i) => (
                <tr key={d.date} className="border-b border-slate-50 last:border-0">
                  <td className="py-2 font-bold text-eco-700">#{i + 1}</td>
                  <td className="py-2 text-slate-700">{d.date}</td>
                  <td className="py-2 text-right font-bold text-slate-900">{fmt(d.total_emissions_kg)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="rounded-2xl border border-eco-100 bg-white p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h4 className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
              <Sparkles size={15} className="text-eco-600" /> AI Recommendations
            </h4>
            <button type="button" disabled={recLoading} onClick={handleGenerateRecs} className="eco-btn-primary py-1.5 px-3 text-xs">
              {recLoading ? <><Loader2 size={12} className="animate-spin" /> Generating...</> : recs ? 'Refresh' : 'Generate'}
            </button>
          </div>
          {recError && <p className="text-xs text-rose-700 bg-rose-50 rounded-lg p-2">{recError}</p>}
          {!recs ? (
            <p className="text-xs text-slate-400">Generate Groq AI sustainability actions grounded in this dataset&apos;s exact CO₂e calculation.</p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
              <p className="text-xs text-slate-700 bg-eco-50 rounded-lg p-2.5">{recs.summary}</p>
              {(recs.recommendations || []).slice(0, 4).map((r, i) => (
                <div key={i} className="rounded-lg border border-slate-100 p-2.5 text-xs">
                  <p className="font-bold text-slate-900">[{r.priority}] {r.title}</p>
                  <p className="text-slate-600 mt-0.5">{r.expected_benefit}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

export default DatasetAnalysisPanel;
