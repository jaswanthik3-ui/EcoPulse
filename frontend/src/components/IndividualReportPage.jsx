import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  Car,
  CheckCircle2,
  Download,
  Droplets,
  FileSpreadsheet,
  FileText,
  Gauge,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Zap,
} from 'lucide-react';
import {
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import {
  exportSingleDocumentExcel,
  exportSingleDocumentPdf,
  fetchDocumentDetail,
  generateDocumentRecommendations,
} from '../api/client.js';

const COLORS = ['#f59e0b', '#0ea5e9', '#8b5cf6'];

const fmt = (val, unit = '') => {
  if (val === null || val === undefined) return 'Data Not Provided';
  const num = Number(val);
  if (!Number.isFinite(num)) return 'Data Not Provided';
  return `${num.toLocaleString(undefined, { maximumFractionDigits: 3 })}${unit ? ` ${unit}` : ''}`;
};

const statusLabelFor = (calc, accountType) => {
  if (!calc) return 'Pending Confirmation';
  if (accountType === 'organization') {
    const s = calc.threshold_status;
    if (s === 'HIGH') return 'Above Threshold';
    if (s === 'AT_THRESHOLD') return 'At Threshold';
    if (s === 'LOW') return 'Below Threshold';
    return 'Threshold Not Configured';
  }
  return calc.benchmark_status || 'Insufficient Benchmark Data';
};

const statusStyleFor = (label) => {
  if (label === 'Above Threshold' || label === 'Above Benchmark') return 'bg-rose-50 border-rose-200 text-rose-800';
  if (label === 'At Threshold' || label === 'Within Expected Range') return 'bg-amber-50 border-amber-200 text-amber-800';
  if (label === 'Below Threshold' || label === 'Below Benchmark') return 'bg-emerald-50 border-emerald-200 text-emerald-800';
  return 'bg-slate-50 border-slate-200 text-slate-700';
};

function IndividualReportPage({ documentId, onBack, onAuthError }) {
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [recLoading, setRecLoading] = useState(false);
  const [recError, setRecError] = useState('');
  const [exporting, setExporting] = useState('');

  const load = useCallback(async () => {
    if (!documentId) return;
    setLoading(true);
    setError('');
    try {
      const res = await fetchDocumentDetail(documentId);
      setDetail(res);
    } catch (err) {
      if (err?.response?.status === 401 && onAuthError) {
        onAuthError();
        return;
      }
      setError(err?.response?.data?.detail || 'Unable to load individual report analysis.');
    } finally {
      setLoading(false);
    }
  }, [documentId, onAuthError]);

  useEffect(() => {
    load();
  }, [load]);

  const handleGenerateRecs = async () => {
    setRecLoading(true);
    setRecError('');
    try {
      const rec = await generateDocumentRecommendations(documentId);
      setDetail((prev) => (prev ? { ...prev, recommendations: rec } : prev));
    } catch (err) {
      setRecError(err?.response?.data?.detail || 'Unable to generate AI recommendations right now.');
    } finally {
      setRecLoading(false);
    }
  };

  const handleExport = async (kind) => {
    setExporting(kind);
    try {
      const res = kind === 'pdf'
        ? await exportSingleDocumentPdf(documentId)
        : await exportSingleDocumentExcel(documentId);
      const url = window.URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = res.headers?.['x-report-filename'] || `ecopulse_report.${kind === 'pdf' ? 'pdf' : 'xlsx'}`;
      a.click();
      window.URL.revokeObjectURL(url);
    } catch {
      setError(`Unable to export ${kind.toUpperCase()} for this report.`);
    } finally {
      setExporting('');
    }
  };

  if (loading) {
    return (
      <div className="eco-card p-14 text-center">
        <Loader2 size={28} className="animate-spin mx-auto text-eco-600 mb-2" />
        <p className="text-sm text-slate-500">Loading individual report analysis...</p>
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div className="eco-card p-8 space-y-4">
        <div className="flex items-start gap-2 text-rose-700 text-sm">
          <AlertCircle size={18} className="shrink-0 mt-0.5" />
          <span>{error || 'Report not found.'}</span>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={onBack} className="eco-btn-secondary text-xs">
            <ArrowLeft size={14} /> Back to Uploads
          </button>
          <button type="button" onClick={load} className="eco-btn-primary text-xs">
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      </div>
    );
  }

  const { document: doc, calculation: calc, recommendations: recDoc } = detail;
  const isOrg = doc.account_type === 'organization';
  const statusText = statusLabelFor(calc, doc.account_type);
  const pct = calc?.contribution_pct || {};

  const pieData = calc
    ? [
        calc.electricity_emissions_kg != null && { name: 'Electricity', value: calc.electricity_emissions_kg },
        calc.water_emissions_kg != null && { name: 'Water', value: calc.water_emissions_kg },
        calc.fuel_emissions_kg != null && { name: `Fuel (${calc.fuel_type || 'fuel'})`, value: calc.fuel_emissions_kg },
      ].filter(Boolean)
    : [];

  return (
    <div className="space-y-5" data-testid="individual-report-page">
      {/* Top Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button type="button" onClick={onBack} className="eco-btn-secondary py-2 px-3 text-xs">
          <ArrowLeft size={14} /> Back to Upload Center
        </button>
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={exporting !== ''} onClick={() => handleExport('pdf')} className="eco-btn-secondary py-2 px-3 text-xs">
            <FileText size={14} /> {exporting === 'pdf' ? 'Exporting...' : 'Download PDF'}
          </button>
          <button type="button" disabled={exporting !== ''} onClick={() => handleExport('excel')} className="eco-btn-secondary py-2 px-3 text-xs">
            <FileSpreadsheet size={14} /> {exporting === 'excel' ? 'Exporting...' : 'Download Excel'}
          </button>
        </div>
      </div>

      {/* Report Header Card */}
      <div className="rounded-[24px] bg-gradient-to-br from-forest-900 via-forest-800 to-eco-700 p-6 text-white shadow-soft flex flex-col lg:flex-row lg:items-center justify-between gap-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2 mb-2">
            <span className="rounded-full bg-white/15 px-3 py-0.5 text-[11px] font-semibold">
              {doc.document_role === 'supporting_document' ? 'Supporting Document (Excluded from Totals)' : 'Primary Report'}
            </span>
            <span className="rounded-full bg-emerald-400/25 px-3 py-0.5 text-[11px] font-semibold capitalize">
              {doc.reporting_frequency || 'monthly'}
            </span>
          </div>
          <h2 className="text-2xl font-extrabold truncate" data-testid="report-filename">{doc.filename}</h2>
          <p className="text-sm text-emerald-100 mt-1">
            Reporting Period: <strong>{doc.reporting_label || doc.reporting_period || 'Unspecified'}</strong>
            {doc.start_date && doc.end_date && (
              <span> ({doc.start_date} to {doc.end_date})</span>
            )}
          </p>
          <p className="text-[11px] text-emerald-200/80 mt-1">
            Document ID: {doc.id} · Extraction: {doc.extraction_method} · Status: {doc.validation_status}
          </p>
        </div>

        <div className={`rounded-2xl border p-4 min-w-[230px] ${statusStyleFor(statusText)}`}>
          <p className="text-[10px] font-bold uppercase tracking-wider opacity-80">
            {isOrg ? 'Threshold Status' : 'Household Benchmark'}
          </p>
          <p className="text-lg font-extrabold mt-0.5 flex items-center gap-1.5" data-testid="individual-status">
            {statusText.startsWith('Above') ? <AlertTriangle size={18} /> : statusText.startsWith('Below') ? <ShieldCheck size={18} /> : <Gauge size={18} />}
            {statusText}
          </p>
          <p className="text-xs font-bold mt-1">
            {calc ? `${fmt(calc.total_emissions_kg, 'kg CO₂e')}` : 'Not calculated yet'}
          </p>
          {calc?.threshold_kg_co2e != null && (
            <p className="text-[11px] opacity-85">Threshold: {fmt(calc.threshold_kg_co2e, 'kg CO₂e')}</p>
          )}
        </div>
      </div>

      {!calc ? (
        <div className="eco-card p-6 text-center space-y-2">
          <AlertTriangle size={28} className="mx-auto text-amber-500" />
          <h3 className="font-bold text-slate-900">Awaiting Confirmation &amp; Calculation</h3>
          <p className="text-sm text-slate-500">
            Return to the Upload Center and click <strong>Review &amp; Confirm</strong> to calculate deterministic CO₂e emissions for this file.
          </p>
        </div>
      ) : (
        <>
          {/* Source KPI Grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            <div className="eco-card p-4">
              <p className="text-xs font-semibold text-slate-500">Total CO₂e Emissions</p>
              <p className="text-2xl font-extrabold text-forest-900 mt-1" data-testid="individual-total-co2e">
                {fmt(calc.total_emissions_kg, 'kg')}
              </p>
              <p className="text-[11px] text-slate-400 mt-0.5">Factor {calc.factor_version}</p>
            </div>
            <div className="eco-card p-4">
              <p className="text-xs font-semibold text-slate-500 flex items-center gap-1"><Zap size={13} className="text-amber-500" /> Electricity</p>
              <p className="text-lg font-extrabold text-slate-900 mt-1" data-testid="individual-electricity">
                {calc.electricity_emissions_kg != null ? `${fmt(calc.electricity_emissions_kg, 'kg CO₂e')}` : 'Data Not Provided'}
              </p>
              <p className="text-[11px] text-slate-500">
                {calc.electricity_kwh != null ? `${fmt(calc.electricity_kwh, 'kWh')} (${pct.electricity ?? 0}%)` : 'Unavailable'}
              </p>
            </div>
            <div className="eco-card p-4">
              <p className="text-xs font-semibold text-slate-500 flex items-center gap-1"><Droplets size={13} className="text-sky-500" /> Water</p>
              <p className="text-lg font-extrabold text-slate-900 mt-1" data-testid="individual-water">
                {calc.water_emissions_kg != null ? `${fmt(calc.water_emissions_kg, 'kg CO₂e')}` : 'Data Not Provided'}
              </p>
              <p className="text-[11px] text-slate-500">
                {calc.water_litres != null ? `${fmt(calc.water_litres, 'Litres')} (${pct.water ?? 0}%)` : 'Unavailable'}
              </p>
            </div>
            <div className="eco-card p-4">
              <p className="text-xs font-semibold text-slate-500 flex items-center gap-1"><Car size={13} className="text-purple-500" /> Fuel ({calc.fuel_type || 'N/A'})</p>
              <p className="text-lg font-extrabold text-slate-900 mt-1" data-testid="individual-fuel">
                {calc.fuel_emissions_kg != null ? `${fmt(calc.fuel_emissions_kg, 'kg CO₂e')}` : 'Data Not Provided'}
              </p>
              <p className="text-[11px] text-slate-500">
                {calc.fuel_litres != null ? `${fmt(calc.fuel_litres, 'Litres')} (${pct.fuel ?? 0}%)` : 'Unavailable'}
              </p>
            </div>
          </div>

          {/* Chart & Factors Row */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="eco-card p-5">
              <h3 className="font-bold text-sm text-slate-900 mb-3">Source-wise Contribution</h3>
              {pieData.length === 0 ? (
                <p className="text-xs text-slate-400 py-10 text-center">No measurable emission sources found.</p>
              ) : (
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={pieData} dataKey="value" nameKey="name" innerRadius={46} outerRadius={78} paddingAngle={3}>
                        {pieData.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                      </Pie>
                      <Tooltip />
                      <Legend />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="eco-card p-5 space-y-3">
              <h3 className="font-bold text-sm text-slate-900">Calculation Audit &amp; Factors Applied</h3>
              <p className="text-xs text-slate-600">
                Deterministic backend calculation using versioned emission factor registry <strong>{calc.factor_version}</strong>.
              </p>
              <div className="space-y-1.5">
                {Object.entries(calc.factors_used || {}).map(([k, v]) => (
                  <div key={k} className="flex justify-between rounded-lg bg-eco-50/70 px-3 py-2 text-xs">
                    <span className="capitalize font-semibold text-slate-700">{k}</span>
                    <span className="font-mono text-forest-900">{v} kg CO₂e / unit</span>
                  </div>
                ))}
              </div>
              {calc.normalized_metrics?.per_person_emissions_kg != null && (
                <div className="rounded-lg border border-eco-200 bg-white px-3 py-2 text-xs flex justify-between">
                  <span className="font-semibold text-slate-600">Per-person emissions</span>
                  <span className="font-bold text-forest-900">{fmt(calc.normalized_metrics.per_person_emissions_kg, 'kg CO₂e')}</span>
                </div>
              )}
              {calc.normalized_metrics?.co2_per_occupant != null && isOrg && (
                <div className="rounded-lg border border-eco-200 bg-white px-3 py-2 text-xs flex justify-between">
                  <span className="font-semibold text-slate-600">Per occupant intensity</span>
                  <span className="font-bold text-forest-900">{fmt(calc.normalized_metrics.co2_per_occupant, 'kg CO₂e')}</span>
                </div>
              )}
              {doc.document_role !== 'supporting_document' && (
                <p className="text-[11px] text-emerald-700 flex items-center gap-1 pt-1">
                  <CheckCircle2 size={13} /> Reconciled directly with dashboard totals for {calc.reporting_period}.
                </p>
              )}
            </div>
          </div>

          {/* AI Recommendations for this exact report */}
          <div className="eco-card p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="font-bold text-base text-slate-900 flex items-center gap-1.5">
                  <Sparkles size={17} className="text-eco-600" /> AI Sustainability Recommendations (This Report)
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Grounded strictly in the confirmed values and period of this uploaded report.
                </p>
              </div>
              <button type="button" disabled={recLoading} onClick={handleGenerateRecs} className="eco-btn-primary py-2 px-4 text-xs">
                {recLoading ? <><Loader2 size={14} className="animate-spin" /> Generating...</> : recDoc ? 'Refresh Recommendations' : 'Generate Recommendations'}
              </button>
            </div>

            {recError && <div className="rounded-xl bg-rose-50 border border-rose-200 p-3 text-xs text-rose-700">{recError}</div>}

            {!recDoc ? (
              <p className="text-xs text-slate-400 py-4">Click &quot;Generate Recommendations&quot; to get AI advice tailored specifically to this report.</p>
            ) : (
              <div className="space-y-3">
                <p className="text-xs text-slate-700 bg-eco-50 border border-eco-100 rounded-xl p-3">{recDoc.summary}</p>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {(recDoc.recommendations || []).map((r, i) => (
                    <div key={i} className="rounded-xl border border-slate-100 bg-slate-50/70 p-3.5 space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-bold text-slate-900">{r.title}</span>
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          r.priority === 'High' ? 'bg-rose-100 text-rose-800' : r.priority === 'Low' ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'
                        }`}>
                          {r.priority}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-600">{r.description}</p>
                      <p className="text-[10px] text-eco-700 font-semibold">{r.expected_benefit}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export default IndividualReportPage;
