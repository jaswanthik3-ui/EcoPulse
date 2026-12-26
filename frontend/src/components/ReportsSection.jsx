import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  BarChart3,
  CheckCircle2,
  Download,
  FileText,
  Leaf,
  Loader2,
  Sparkles,
  Target,
} from 'lucide-react';
import {
  exportAccountExcel,
  exportUsageCsv,
  fetchAnalytics,
  fetchGoals,
  fetchLatestRecommendations,
  fetchReportHistory,
  generateAccountPdf,
  generatePdfReport,
} from '../api/client.js';

const RANGE_OPTIONS = [
  { key: '7d', label: 'Last 7 Days' },
  { key: '30d', label: 'Last 30 Days' },
  { key: '90d', label: 'Last 90 Days' },
  { key: 'custom', label: 'Custom Date Range' },
];

const getTodayDate = () => {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

const getDaysAgoDate = (daysAgo) => {
  const date = new Date();
  date.setDate(date.getDate() - daysAgo);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

const parseBlobError = async (error, fallback) => {
  const data = error?.response?.data;
  if (data && typeof data === 'object' && typeof data.detail === 'string') {
    return data.detail;
  }
  if (data instanceof Blob && typeof data.text === 'function') {
    try {
      const text = await data.text();
      const parsed = JSON.parse(text);
      if (typeof parsed?.detail === 'string' && parsed.detail.trim()) {
        return parsed.detail;
      }
      if (Array.isArray(parsed?.detail) && parsed.detail.length > 0) {
        return parsed.detail.map((item) => item?.msg || 'Invalid input').join('; ');
      }
    } catch {
      // Fall through to default message.
    }
  }
  if (Array.isArray(data?.detail) && data.detail.length > 0) {
    return data.detail.map((item) => item?.msg || 'Invalid input').join('; ');
  }
  return fallback;
};

const extractFilename = (headers, fallback) => {
  const custom = headers?.['x-report-filename'];
  if (custom) return String(custom);
  const disposition = headers?.['content-disposition'];
  if (disposition) {
    const match = /filename="?([^";]+)"?/i.exec(String(disposition));
    if (match?.[1]) return match[1];
  }
  return fallback;
};

function ReportsSection({ onAuthError }) {
  const [rangeKey, setRangeKey] = useState('30d');
  const [customStart, setCustomStart] = useState(() => getDaysAgoDate(29));
  const [customEnd, setCustomEnd] = useState(() => getTodayDate());
  const [title, setTitle] = useState('Sustainability Report');
  const [description, setDescription] = useState('');
  const [includeRecommendations, setIncludeRecommendations] = useState(true);
  const [includeGoals, setIncludeGoals] = useState(true);
  const [includeCharts, setIncludeCharts] = useState(true);

  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewData, setPreviewData] = useState(null);
  const [hasRecs, setHasRecs] = useState(false);
  const [goalsCount, setGoalsCount] = useState(0);

  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [lastFilename, setLastFilename] = useState('');
  const [reportTab, setReportTab] = useState('builder');
  const [reportHistory, setReportHistory] = useState([]);
  const [csvExporting, setCsvExporting] = useState(false);

  const loadReportHistory = useCallback(() => {
    fetchReportHistory()
      .then((res) => setReportHistory(res?.reports || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadReportHistory();
  }, [loadReportHistory]);

  const handleExportCsv = async () => {
    setCsvExporting(true);
    setError('');
    try {
      const payload = { range: rangeKey };
      if (rangeKey === 'custom') {
        payload.start_date = customStart;
        payload.end_date = customEnd;
      }
      const res = await exportUsageCsv(payload);
      const fname = extractFilename(res.headers, `ecopulse_usage_${rangeKey}.csv`);
      triggerDownload(res.data, fname);
      setSuccess(`CSV exported: ${fname}`);
    } catch {
      setError('Unable to export CSV right now.');
    } finally {
      setCsvExporting(false);
    }
  };

  const loadPreview = useCallback(
    async (nextRange, start, end) => {
      if (nextRange === 'custom' && (!start || !end || start > end)) {
        return;
      }
      setPreviewLoading(true);
      try {
        const params =
          nextRange === 'custom'
            ? { range: 'custom', start_date: start, end_date: end }
            : { range: nextRange };
        const [analyticsRes, goalsRes] = await Promise.all([
          fetchAnalytics(params),
          fetchGoals().catch(() => null),
        ]);
        setPreviewData(analyticsRes);
        setGoalsCount(goalsRes?.summary?.total_goals || 0);

        fetchLatestRecommendations()
          .then(() => setHasRecs(true))
          .catch(() => setHasRecs(false));
      } catch (err) {
        if (err?.response?.status === 401) {
          onAuthError?.();
          return;
        }
        setPreviewData(null);
      } finally {
        setPreviewLoading(false);
      }
    },
    [onAuthError]
  );

  useEffect(() => {
    if (rangeKey !== 'custom') {
      loadPreview(rangeKey, null, null);
    } else if (customStart && customEnd && customStart <= customEnd) {
      loadPreview('custom', customStart, customEnd);
    }
  }, [rangeKey, customStart, customEnd, loadPreview]);

  const validateForm = () => {
    if (!title.trim()) {
      return 'Please enter a report title.';
    }
    if (rangeKey === 'custom') {
      if (!customStart || !customEnd) {
        return 'Please select both a start date and an end date.';
      }
      if (customStart > customEnd) {
        return 'Start date cannot be after end date.';
      }
    }
    return '';
  };

  const triggerDownload = (blob, filename) => {
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => window.URL.revokeObjectURL(url), 1000);
  };

  const handleGenerate = async (e) => {
    e.preventDefault();
    const validationError = validateForm();
    if (validationError) {
      setError(validationError);
      setSuccess('');
      return;
    }

    setError('');
    setSuccess('');
    setGenerating(true);

    try {
      const payload = {
        range: rangeKey,
        title: title.trim(),
        description: description.trim(),
        include_recommendations: includeRecommendations,
        include_goals: includeGoals,
        include_charts: includeCharts,
      };
      if (rangeKey === 'custom') {
        payload.start_date = customStart;
        payload.end_date = customEnd;
      }

      const response = await generatePdfReport(payload);
      const fallbackName = `ecopulse_sustainability_report_${rangeKey}.pdf`;
      const filename = extractFilename(response.headers, fallbackName);
      const pdfBlob =
        response.data instanceof Blob
          ? response.data
          : new Blob([response.data], { type: 'application/pdf' });

      triggerDownload(pdfBlob, filename);
      setLastFilename(filename);
      setSuccess(`Report generated and download started: ${filename}`);
      loadReportHistory();
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      const message = await parseBlobError(
        err,
        'Unable to generate PDF report. Please check your connection and try again.'
      );
      setError(message);
    } finally {
      setGenerating(false);
    }
  };

  const plannedSections = [
    { label: 'Cover Page', active: true },
    { label: 'Executive Summary', active: true },
    { label: 'Carbon Footprint Analysis', active: true },
    {
      label: 'Resource Consumption & Daily Table',
      active: Boolean(previewData?.kpis?.record_count > 0),
    },
    {
      label: 'Sustainability Insights',
      active: Boolean(previewData?.kpis?.record_count > 0),
    },
    {
      label: 'AI Recommendations',
      active: includeRecommendations && hasRecs,
      note:
        includeRecommendations && !hasRecs
          ? 'Will be skipped (no saved recommendations yet)'
          : null,
    },
    {
      label: 'Sustainability Goals',
      active: includeGoals && goalsCount > 0,
      note:
        includeGoals && goalsCount === 0
          ? 'Will be skipped (no goals created yet)'
          : null,
    },
    { label: 'Action Plan', active: true },
  ];

  return (
    <div className="space-y-6">
      {/* Header banner */}
      <section className="rounded-[22px] bg-gradient-to-r from-forest-900 via-forest-800 to-eco-700 p-6 md:p-7 text-white flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 text-emerald-200 text-xs font-semibold uppercase tracking-wider">
            <FileText size={15} />
            PDF &amp; CSV Report Center
          </div>
          <h3 className="text-2xl font-extrabold mt-2">
            Export Your Sustainability Report
          </h3>
          <p className="text-sm text-emerald-50/90 mt-1.5 max-w-2xl">
            Generate a professionally formatted, multi-page PDF report using your actual MongoDB usage records, deterministic Python carbon calculations, optional charts, AI recommendations, and sustainability goals.
          </p>
        </div>

        <div className="inline-flex rounded-xl bg-white/15 p-1 shrink-0 self-start">
          {[
            { id: 'builder', label: 'Generate' },
            { id: 'history', label: `History (${reportHistory.length})` },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setReportTab(t.id)}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                reportTab === t.id ? 'bg-white text-forest-900' : 'text-emerald-100 hover:bg-white/10'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </section>

      {reportTab === 'history' ? (
        <section className="eco-card p-6">
          <h4 className="font-bold text-lg text-slate-900 mb-4">Previous Generated Reports</h4>
          {reportHistory.length === 0 ? (
            <p className="text-sm text-slate-400">No reports generated yet. Create your first PDF report in the Generate tab.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm text-left">
                <thead className="text-xs uppercase text-slate-400 border-b border-eco-100">
                  <tr>
                    <th className="py-3 pr-4">Title</th>
                    <th className="py-3 pr-4">Period</th>
                    <th className="py-3 pr-4">File</th>
                    <th className="py-3 text-right">Size</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {reportHistory.map((rep) => (
                    <tr key={rep.id}>
                      <td className="py-3 pr-4 font-semibold text-slate-800">{rep.title}</td>
                      <td className="py-3 pr-4 text-slate-600">{rep.start_date} to {rep.end_date}</td>
                      <td className="py-3 pr-4 text-xs text-slate-500">{rep.filename}</td>
                      <td className="py-3 text-right text-slate-600">{Math.round((rep.size_bytes || 0) / 1024)} KB</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : (
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {/* Configuration Form */}
        <form
          onSubmit={handleGenerate}
          noValidate
          className="xl:col-span-2 bg-white rounded-2xl border border-slate-100 p-6 shadow-sm space-y-5"
        >
          <div>
            <h4 className="font-bold text-lg text-slate-900">
              Report Configuration
            </h4>
            <p className="text-xs text-slate-500 mt-0.5">
              Customize the reporting period, title, and sections to include.
            </p>
          </div>

          {/* Date range selector */}
          <div>
            <span className="block text-sm font-medium text-slate-700 mb-2">
              Reporting Period
            </span>
            <div className="flex flex-wrap gap-2">
              {RANGE_OPTIONS.map((option) => (
                <button
                  key={option.key}
                  type="button"
                  onClick={() => {
                    setRangeKey(option.key);
                    if (error) setError('');
                  }}
                  className={`rounded-full px-4 py-1.5 text-xs font-semibold transition ${
                    rangeKey === option.key
                      ? 'bg-green-700 text-white'
                      : 'bg-slate-50 border border-slate-200 text-slate-600 hover:bg-slate-100'
                  }`}
                >
                  {option.label}
                </button>
              ))}
            </div>

            {rangeKey === 'custom' && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mt-4">
                <div>
                  <label
                    htmlFor="report-start-date"
                    className="block text-xs font-medium text-slate-600 mb-1"
                  >
                    Start Date
                  </label>
                  <input
                    id="report-start-date"
                    type="date"
                    value={customStart}
                    onChange={(e) => {
                      setCustomStart(e.target.value);
                      if (error) setError('');
                    }}
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm outline-none focus:border-green-500"
                  />
                </div>
                <div>
                  <label
                    htmlFor="report-end-date"
                    className="block text-xs font-medium text-slate-600 mb-1"
                  >
                    End Date
                  </label>
                  <input
                    id="report-end-date"
                    type="date"
                    value={customEnd}
                    onChange={(e) => {
                      setCustomEnd(e.target.value);
                      if (error) setError('');
                    }}
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm outline-none focus:border-green-500"
                  />
                </div>
              </div>
            )}
          </div>

          {/* Title & Description */}
          <div className="space-y-4">
            <div>
              <label
                htmlFor="report-title"
                className="block text-sm font-medium text-slate-700 mb-1.5"
              >
                Report Title
              </label>
              <input
                id="report-title"
                type="text"
                maxLength={120}
                value={title}
                onChange={(e) => {
                  setTitle(e.target.value);
                  if (error) setError('');
                }}
                placeholder="Sustainability Report"
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm outline-none focus:border-green-500"
              />
            </div>

            <div>
              <label
                htmlFor="report-description"
                className="block text-sm font-medium text-slate-700 mb-1.5"
              >
                Report Description <span className="text-slate-400 font-normal">(optional)</span>
              </label>
              <textarea
                id="report-description"
                rows={2}
                maxLength={600}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Add context such as project submission notes or personal focus area"
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm outline-none focus:border-green-500"
              />
            </div>
          </div>

          {/* Section Toggles */}
          <div className="space-y-3 pt-2 border-t border-slate-100">
            <p className="text-sm font-medium text-slate-700">
              Optional Report Sections
            </p>

            {[
              {
                id: 'toggle-charts',
                checked: includeCharts,
                onChange: setIncludeCharts,
                icon: BarChart3,
                label: 'Include charts and visualizations',
                desc: 'Embed vector pie, line, and bar charts for emissions and resource consumption.',
              },
              {
                id: 'toggle-recommendations',
                checked: includeRecommendations,
                onChange: setIncludeRecommendations,
                icon: Sparkles,
                label: 'Include AI recommendations',
                desc: 'Include your latest saved Groq-generated recommendations when available.',
              },
              {
                id: 'toggle-goals',
                checked: includeGoals,
                onChange: setIncludeGoals,
                icon: Target,
                label: 'Include sustainability goals progress',
                desc: 'Include your current goals, completion percentages, statuses, and deadlines.',
              },
            ].map((item) => (
              <label
                key={item.id}
                htmlFor={item.id}
                className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 cursor-pointer hover:bg-slate-50 transition"
              >
                <input
                  id={item.id}
                  type="checkbox"
                  checked={item.checked}
                  onChange={(e) => item.onChange(e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-slate-300 text-green-700 focus:ring-green-600"
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-1.5 text-sm font-semibold text-slate-800">
                    <item.icon size={15} className="text-green-700" />
                    <span>{item.label}</span>
                  </div>
                  <p className="text-xs text-slate-500 mt-0.5">{item.desc}</p>
                </div>
              </label>
            ))}
          </div>

          {/* Alerts */}
          {error && (
            <div
              role="alert"
              data-testid="report-error"
              className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3.5 text-sm text-red-700"
            >
              <AlertCircle size={18} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {success && (
            <div
              role="status"
              data-testid="report-success"
              className="flex items-start gap-2 rounded-xl border border-green-200 bg-green-50 p-3.5 text-sm text-green-800"
            >
              <CheckCircle2 size={18} className="mt-0.5 shrink-0" />
              <div className="min-w-0">
                <p>{success}</p>
                {lastFilename && (
                  <p className="text-xs text-green-700 mt-0.5 break-all">
                    File: {lastFilename}
                  </p>
                )}
              </div>
            </div>
          )}

          <div className="flex flex-col sm:flex-row flex-wrap gap-3">
            <button
              type="submit"
              disabled={generating}
              className="flex-1 eco-btn-primary py-3.5"
            >
              {generating ? (
                <>
                  <Loader2 size={18} className="animate-spin" />
                  Generating PDF Report...
                </>
              ) : (
                <>
                  <Download size={18} />
                  Generate PDF Report
                </>
              )}
            </button>
            <button
              type="button"
              onClick={handleExportCsv}
              disabled={csvExporting}
              className="eco-btn-secondary py-3.5"
            >
              <Download size={16} />
              {csvExporting ? 'Exporting...' : 'Export CSV'}
            </button>
            <button
              type="button"
              onClick={async () => {
                setError('');
                try {
                  const res = await exportAccountExcel();
                  const url = window.URL.createObjectURL(res.data);
                  const a = document.createElement('a');
                  a.href = url;
                  a.download = extractFilename(res.headers, 'ecopulse_emissions.xlsx');
                  a.click();
                  window.URL.revokeObjectURL(url);
                  setSuccess('Excel emission report exported successfully.');
                } catch {
                  setError('Unable to export Excel report right now.');
                }
              }}
              className="eco-btn-secondary py-3.5"
            >
              <Download size={16} />
              Export Excel
            </button>
            <button
              type="button"
              onClick={async () => {
                setError('');
                try {
                  const res = await generateAccountPdf();
                  const url = window.URL.createObjectURL(res.data);
                  const a = document.createElement('a');
                  a.href = url;
                  a.download = extractFilename(res.headers, 'ecopulse_account_report.pdf');
                  a.click();
                  window.URL.revokeObjectURL(url);
                  setSuccess('Account-specific monthly PDF report exported successfully.');
                } catch {
                  setError('Unable to export account PDF report right now.');
                }
              }}
              className="eco-btn-secondary py-3.5"
            >
              <FileText size={16} />
              Monthly Summary PDF
            </button>
          </div>
        </form>

        {/* Live Report Preview / Summary */}
        <aside className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm space-y-5 h-fit">
          <div className="flex items-center gap-2">
            <Leaf className="text-green-700" size={18} />
            <h4 className="font-bold text-base text-slate-900">Report Summary Preview</h4>
          </div>

          {previewLoading ? (
            <div className="py-8 text-center text-slate-400">
              <Loader2 size={24} className="mx-auto mb-2 animate-spin text-green-700" />
              <p className="text-xs">Loading preview from MongoDB...</p>
            </div>
          ) : previewData ? (
            <div className="space-y-3" data-testid="report-preview">
              <div className="rounded-xl bg-green-50 border border-green-100 p-4">
                <p className="text-xs text-green-700 font-semibold uppercase tracking-wide">
                  Total Carbon Footprint
                </p>
                <p className="text-2xl font-bold text-green-900 mt-1">
                  {Number(previewData.kpis?.total_carbon_footprint || 0).toFixed(3)}{' '}
                  <span className="text-xs font-medium text-green-700">kg CO₂e</span>
                </p>
                <p className="text-[11px] text-green-700 mt-1">
                  {previewData.start_date} to {previewData.end_date} ·{' '}
                  {previewData.kpis?.record_count || 0} records
                </p>
              </div>

              <div className="grid grid-cols-3 gap-2 text-center">
                <div className="rounded-xl bg-slate-50 border border-slate-100 p-2.5">
                  <p className="text-[10px] text-slate-500">Electricity</p>
                  <p className="text-xs font-bold text-slate-800 mt-0.5">
                    {Number(previewData.kpis?.total_electricity || 0).toFixed(1)} kWh
                  </p>
                </div>
                <div className="rounded-xl bg-slate-50 border border-slate-100 p-2.5">
                  <p className="text-[10px] text-slate-500">Water</p>
                  <p className="text-xs font-bold text-slate-800 mt-0.5">
                    {Number(previewData.kpis?.total_water || 0).toFixed(1)} L
                  </p>
                </div>
                <div className="rounded-xl bg-slate-50 border border-slate-100 p-2.5">
                  <p className="text-[10px] text-slate-500">Fuel</p>
                  <p className="text-xs font-bold text-slate-800 mt-0.5">
                    {Number(previewData.kpis?.total_fuel || 0).toFixed(1)} L
                  </p>
                </div>
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-400">
              Preview updates automatically for your selected reporting period.
            </p>
          )}

          <div className="pt-3 border-t border-slate-100">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-2.5">
              Included Sections
            </p>
            <ul className="space-y-2">
              {plannedSections.map((sec) => (
                <li key={sec.label} className="flex items-start gap-2 text-xs">
                  <CheckCircle2
                    size={14}
                    className={`mt-0.5 shrink-0 ${
                      sec.active ? 'text-green-600' : 'text-slate-300'
                    }`}
                  />
                  <div>
                    <span
                      className={
                        sec.active ? 'text-slate-700 font-medium' : 'text-slate-400'
                      }
                    >
                      {sec.label}
                    </span>
                    {sec.note && (
                      <p className="text-[10px] text-amber-700">{sec.note}</p>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </aside>
      </div>
      )}
    </div>
  );
}

export default ReportsSection;
