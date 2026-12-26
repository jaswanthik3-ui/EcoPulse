import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Database,
  Download,
  Eye,
  FileSpreadsheet,
  Loader2,
  ShieldAlert,
  Upload,
} from 'lucide-react';
import { fetchDatasetAnalysis, fetchDatasets, importDataset } from '../api/client.js';
import DatasetAnalysisPanel from './DatasetAnalysisPanel.jsx';
import { EmptyState, KPIStatCard, LoadingSkeleton } from './ui/Primitives.jsx';

function parseCsvText(text) {
  const lines = text.replace(/\r/g, '').split('\n').filter((l) => l.trim().length > 0);
  if (lines.length === 0) return { headers: [], rows: [] };
  const splitLine = (line) => line.split(',').map((cell) => cell.trim().replace(/^"|"$/g, ''));
  const headers = splitLine(lines[0]);
  const rows = lines.slice(1).map(splitLine);
  return { headers, rows };
}

function guessColumn(headers, candidates) {
  const lowered = headers.map((h) => h.toLowerCase());
  for (const c of candidates) {
    const idx = lowered.findIndex((h) => h.includes(c));
    if (idx !== -1) return headers[idx];
  }
  return '';
}

function DatasetImportPage({ onAuthError, onImported }) {
  const [subTab, setSubTab] = useState('upload');
  const [dragActive, setDragActive] = useState(false);
  const [datasetName, setDatasetName] = useState('');
  const [source, setSource] = useState('CSV Upload');
  const [category, setCategory] = useState('mixed');
  const [fileMeta, setFileMeta] = useState(null);
  const [rawHeaders, setRawHeaders] = useState([]);
  const [rawRows, setRawRows] = useState([]);
  const [mapping, setMapping] = useState({
    date: '',
    electricity: '',
    water: '',
    fuel: '',
    fuel_type: '',
    plastic_kg: '',
    food_waste_kg: '',
    notes: '',
  });
  const [validation, setValidation] = useState(null);
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState(null);
  const [fullAnalysisView, setFullAnalysisView] = useState(null); // { analysis, recommendations }
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [duplicateConflict, setDuplicateConflict] = useState('');
  const [error, setError] = useState('');

  // Reporting period confirmed by user before importing
  const [reportingFrequency, setReportingFrequency] = useState('custom');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [periodSuggested, setPeriodSuggested] = useState(false);

  const [historyLoading, setHistoryLoading] = useState(true);
  const [importsHistory, setImportsHistory] = useState([]);
  const [quality, setQuality] = useState(null);

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    try {
      const data = await fetchDatasets();
      setImportsHistory(data?.imports || []);
      setQuality(data?.quality || null);
    } catch (err) {
      if (err?.response?.status === 401) onAuthError?.();
    } finally {
      setHistoryLoading(false);
    }
  }, [onAuthError]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const handleFiles = async (fileList) => {
    const file = fileList?.[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.csv')) {
      setError('Please upload a valid .csv file.');
      return;
    }
    setError('');
    setImportResult(null);
    setValidation(null);
    const text = await file.text();
    const { headers, rows } = parseCsvText(text);
    if (headers.length === 0 || rows.length === 0) {
      setError('The selected CSV file is empty or missing data rows.');
      return;
    }
    setFileMeta({ name: file.name, size: file.size, rowCount: rows.length });
    if (!datasetName) setDatasetName(file.name.replace(/\.csv$/i, ''));
    setRawHeaders(headers);
    setRawRows(rows);
    const guessedDate = guessColumn(headers, ['date', 'day', 'timestamp']);
    setMapping({
      date: guessedDate,
      electricity: guessColumn(headers, ['electric', 'kwh', 'power', 'energy']),
      water: guessColumn(headers, ['water', 'litre', 'liter']),
      fuel: guessColumn(headers, ['fuel', 'petrol', 'diesel']),
      fuel_type: guessColumn(headers, ['fuel_type', 'type']),
      plastic_kg: guessColumn(headers, ['plastic']),
      food_waste_kg: guessColumn(headers, ['food']),
      notes: guessColumn(headers, ['note', 'activity', 'comment']),
    });
    // Auto-derive suggested reporting period from CSV dates
    const dIdx = guessedDate ? headers.indexOf(guessedDate) : -1;
    if (dIdx >= 0) {
      const isoDates = rows.map((r) => (r[dIdx] || '').trim()).filter((v) => /^\d{4}-\d{2}-\d{2}$/.test(v)).sort();
      if (isoDates.length > 0) {
        const minD = isoDates[0];
        const maxD = isoDates[isoDates.length - 1];
        setStartDate(minD);
        setEndDate(maxD);
        if (minD.slice(0, 7) === maxD.slice(0, 7)) setReportingFrequency('monthly');
        else setReportingFrequency('custom');
        setPeriodSuggested(true);
      }
    }
    setDuplicateConflict('');
  };

  const buildMappedRows = () => {
    const idxOf = (col) => (col ? rawHeaders.indexOf(col) : -1);
    const dIdx = idxOf(mapping.date);
    const eIdx = idxOf(mapping.electricity);
    const wIdx = idxOf(mapping.water);
    const fIdx = idxOf(mapping.fuel);
    const ftIdx = idxOf(mapping.fuel_type);
    const pIdx = idxOf(mapping.plastic_kg);
    const fwIdx = idxOf(mapping.food_waste_kg);
    const nIdx = idxOf(mapping.notes);

    return rawRows.map((cells) => ({
      date: dIdx >= 0 ? (cells[dIdx] || '').trim() : '',
      electricity: eIdx >= 0 ? Number(cells[eIdx] || 0) : 0,
      water: wIdx >= 0 ? Number(cells[wIdx] || 0) : 0,
      fuel: fIdx >= 0 ? Number(cells[fIdx] || 0) : 0,
      fuel_type: ftIdx >= 0 && cells[ftIdx] ? cells[ftIdx].trim().toLowerCase() : 'petrol',
      plastic_kg: pIdx >= 0 ? Number(cells[pIdx] || 0) : 0,
      food_waste_kg: fwIdx >= 0 ? Number(cells[fwIdx] || 0) : 0,
      notes: nIdx >= 0 ? cells[nIdx] || '' : '',
    }));
  };

  const handleValidate = () => {
    if (!mapping.date) {
      setError('Map the Date column before validating.');
      return;
    }
    const mapped = buildMappedRows();
    let valid = 0;
    let invalid = 0;
    let missing = 0;
    const issues = [];
    const seenDates = new Set();
    let duplicates = 0;

    mapped.forEach((row, i) => {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(row.date)) {
        invalid += 1;
        issues.push(`Row ${i + 1}: invalid date "${row.date}" (use YYYY-MM-DD).`);
        return;
      }
      if (
        !Number.isFinite(row.electricity) ||
        !Number.isFinite(row.water) ||
        !Number.isFinite(row.fuel) ||
        row.electricity < 0 ||
        row.water < 0 ||
        row.fuel < 0
      ) {
        invalid += 1;
        issues.push(`Row ${i + 1}: negative or non-numeric reading.`);
        return;
      }
      if (row.electricity === 0 && row.water === 0 && row.fuel === 0) missing += 1;
      if (seenDates.has(row.date)) duplicates += 1;
      seenDates.add(row.date);
      valid += 1;
    });

    setError('');
    setValidation({
      total: mapped.length,
      valid,
      invalid,
      missing,
      duplicates,
      completeness: mapped.length > 0 ? Math.round((valid / mapped.length) * 100) : 0,
      issues: issues.slice(0, 10),
    });
  };

  const openDatasetAnalysis = async (datasetId) => {
    setAnalysisLoading(true);
    setError('');
    try {
      const detail = await fetchDatasetAnalysis(datasetId);
      setFullAnalysisView({ analysis: detail.analysis, recommendations: detail.recommendations || null });
    } catch (err) {
      setError(err?.response?.data?.detail || 'Unable to load individual dataset analysis.');
    } finally {
      setAnalysisLoading(false);
    }
  };

  const handleImport = async (allowDuplicate = false) => {
    if (!datasetName.trim()) {
      setError('Please enter a dataset name.');
      return;
    }
    if (!mapping.date) {
      setError('Please map the Date column.');
      return;
    }
    if (startDate && endDate && endDate < startDate) {
      setError('Reporting End Date cannot be earlier than Start Date.');
      return;
    }
    setError('');
    setDuplicateConflict('');
    setImporting(true);
    try {
      const mapped = buildMappedRows().map((r) => ({
        ...r,
        electricity: Number.isFinite(r.electricity) ? r.electricity : 0,
        water: Number.isFinite(r.water) ? r.water : 0,
        fuel: Number.isFinite(r.fuel) ? r.fuel : 0,
        plastic_kg: Number.isFinite(r.plastic_kg) ? r.plastic_kg : 0,
        food_waste_kg: Number.isFinite(r.food_waste_kg) ? r.food_waste_kg : 0,
      }));
      const result = await importDataset({
        dataset_name: datasetName.trim(),
        original_filename: fileMeta?.name || `${datasetName.trim()}.csv`,
        source: source.trim() || 'CSV Upload',
        category,
        reporting_frequency: reportingFrequency,
        reporting_period: startDate ? startDate.slice(0, 7) : undefined,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        allow_duplicate: allowDuplicate,
        rows: mapped,
      });
      setImportResult(result);
      await loadHistory();
      onImported?.();
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      if (err?.response?.status === 409) {
        setDuplicateConflict(err?.response?.data?.detail || 'This exact CSV dataset was already imported.');
        return;
      }
      setError(err?.response?.data?.detail || 'Dataset import failed.');
    } finally {
      setImporting(false);
    }
  };

  const handleDownloadCleanedCsv = () => {
    if (rawRows.length === 0) return;
    const mapped = buildMappedRows().filter(
      (r) => /^\d{4}-\d{2}-\d{2}$/.test(r.date) && r.electricity >= 0 && r.water >= 0 && r.fuel >= 0
    );
    const header = 'date,electricity,water,fuel,fuel_type,plastic_kg,food_waste_kg,notes';
    const body = mapped.map(
      (r) => `${r.date},${r.electricity},${r.water},${r.fuel},${r.fuel_type},${r.plastic_kg},${r.food_waste_kg},"${(r.notes || '').replace(/"/g, '""')}"`
    );
    const blob = new Blob([[header, ...body].join('\n')], { type: 'text/csv' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${(datasetName || 'cleaned_dataset').replace(/\s+/g, '_')}_cleaned.csv`;
    a.click();
    window.URL.revokeObjectURL(url);
  };

  if (analysisLoading) {
    return <LoadingSkeleton label="Calculating individual dataset CO₂e analysis..." />;
  }

  if (fullAnalysisView?.analysis) {
    return (
      <DatasetAnalysisPanel
        analysis={fullAnalysisView.analysis}
        initialRecommendations={fullAnalysisView.recommendations}
        isFullPage
        onBack={() => setFullAnalysisView(null)}
      />
    );
  }

  return (
    <div className="space-y-6">
      <section className="eco-card p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-extrabold text-slate-900 flex items-center gap-2">
            <FileSpreadsheet className="text-eco-600" size={22} />
            Dataset Import &amp; Quality
          </h2>
          <p className="text-sm text-slate-500 mt-1">
            Upload CSV usage datasets with column mapping, validation checks, and quality monitoring. Invalid rows are always flagged and never silently dropped.
          </p>
        </div>

        <div className="inline-flex rounded-xl bg-eco-50 border border-eco-100 p-1 shrink-0">
          {[
            { id: 'upload', label: 'Import CSV' },
            { id: 'quality', label: 'Data Quality' },
            { id: 'history', label: 'History' },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setSubTab(t.id)}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                subTab === t.id ? 'bg-white text-eco-700 shadow-sm' : 'text-slate-600'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </section>

      {subTab === 'upload' && (
        <div className="space-y-6">
          <div className="eco-card p-6 space-y-5">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Dataset Name</label>
                <input
                  className="eco-input"
                  value={datasetName}
                  onChange={(e) => setDatasetName(e.target.value)}
                  placeholder="e.g. Home Utility Dec 2026"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Source</label>
                <input
                  className="eco-input"
                  value={source}
                  onChange={(e) => setSource(e.target.value)}
                  placeholder="Utility Bill CSV"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Category</label>
                <select className="eco-input" value={category} onChange={(e) => setCategory(e.target.value)}>
                  <option value="mixed">Mixed Resources</option>
                  <option value="electricity">Electricity</option>
                  <option value="water">Water</option>
                  <option value="fuel">Fuel</option>
                </select>
              </div>
            </div>

            <label
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                handleFiles(e.dataTransfer.files);
              }}
              className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-10 cursor-pointer transition ${
                dragActive ? 'border-eco-500 bg-eco-50' : 'border-eco-200 bg-eco-50/40 hover:bg-eco-50'
              }`}
            >
              <Upload className="text-eco-600 mb-3" size={32} />
              <p className="text-sm font-bold text-slate-800">
                Drag &amp; drop your CSV file here, or click to browse
              </p>
              <p className="text-xs text-slate-500 mt-1">
                Expected columns: date (YYYY-MM-DD), electricity, water, fuel, fuel_type, plastic_kg, food_waste_kg, notes
              </p>
              <input
                type="file"
                accept=".csv"
                className="sr-only"
                onChange={(e) => handleFiles(e.target.files)}
              />
              {fileMeta && (
                <p className="mt-3 rounded-full bg-white border border-eco-200 px-3 py-1 text-xs font-semibold text-eco-800">
                  {fileMeta.name} · {(fileMeta.size / 1024).toFixed(1)} KB · {fileMeta.rowCount} rows
                </p>
              )}
            </label>

            {rawHeaders.length > 0 && (
              <div className="space-y-4">
                <h3 className="text-sm font-bold text-slate-900">Column Mapping</h3>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                  {Object.keys(mapping).map((field) => (
                    <div key={field}>
                      <label className="block text-[11px] font-semibold text-slate-500 uppercase mb-1">
                        {field.replace('_', ' ')} {field === 'date' ? '*' : ''}
                      </label>
                      <select
                        className="eco-input py-2 text-xs"
                        value={mapping[field]}
                        onChange={(e) => setMapping((p) => ({ ...p, [field]: e.target.value }))}
                      >
                        <option value="">(Skip)</option>
                        {rawHeaders.map((h) => (
                          <option key={h} value={h}>{h}</option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>

                {/* Preview Table */}
                <div className="overflow-x-auto border border-eco-100 rounded-xl">
                  <table className="w-full text-xs text-left">
                    <thead className="bg-eco-50 text-eco-900 font-semibold">
                      <tr>
                        {rawHeaders.map((h) => (
                          <th key={h} className="px-3 py-2 whitespace-nowrap">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {rawRows.slice(0, 5).map((row, rIdx) => (
                        <tr key={rIdx}>
                          {row.map((cell, cIdx) => (
                            <td key={cIdx} className="px-3 py-2 whitespace-nowrap text-slate-600">{cell}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Reporting Period confirmation (derived automatically from CSV dates) */}
                <div className="rounded-xl border border-eco-200 bg-eco-50/50 p-4 space-y-2.5">
                  <p className="text-xs font-bold text-forest-900">
                    Confirm Reporting Period {periodSuggested && <span className="font-normal text-eco-700">(suggested from CSV dates)</span>}
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <label className="block text-[11px] font-semibold text-slate-600 mb-1">Frequency</label>
                      <select className="eco-input py-2 text-xs" value={reportingFrequency} onChange={(e) => setReportingFrequency(e.target.value)}>
                        <option value="monthly">Monthly</option>
                        <option value="quarterly">Quarterly</option>
                        <option value="annual">Annual</option>
                        <option value="custom">Custom Date Range</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-[11px] font-semibold text-slate-600 mb-1">Start Date</label>
                      <input type="date" className="eco-input py-2 text-xs" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
                    </div>
                    <div>
                      <label className="block text-[11px] font-semibold text-slate-600 mb-1">End Date</label>
                      <input type="date" className="eco-input py-2 text-xs" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2.5">
                  <button type="button" onClick={handleValidate} className="eco-btn-secondary text-xs">
                    Validate Dataset
                  </button>
                  <button
                    type="button"
                    onClick={() => handleImport(false)}
                    disabled={importing}
                    className="eco-btn-primary text-xs"
                  >
                    {importing ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />}
                    {importing ? 'Importing & Calculating...' : 'Import to MongoDB'}
                  </button>
                  <button
                    type="button"
                    onClick={handleDownloadCleanedCsv}
                    className="eco-btn-secondary text-xs"
                  >
                    <Download size={14} /> Download Cleaned CSV
                  </button>
                </div>
              </div>
            )}

            {validation && (
              <div className="rounded-xl bg-eco-50 border border-eco-200 p-4 space-y-2 text-xs">
                <p className="font-bold text-eco-900">
                  Validation Summary: {validation.valid}/{validation.total} valid ({validation.completeness}%) · {validation.invalid} invalid · {validation.missing} zero-reading · {validation.duplicates} duplicate dates
                </p>
                {validation.issues.length > 0 && (
                  <ul className="list-disc list-inside text-amber-800 space-y-0.5">
                    {validation.issues.map((msg, i) => <li key={i}>{msg}</li>)}
                  </ul>
                )}
              </div>
            )}

            {duplicateConflict && (
              <div role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900 flex flex-wrap items-center justify-between gap-3">
                <span className="flex items-start gap-2">
                  <ShieldAlert size={16} className="shrink-0 mt-0.5" />
                  <span>{duplicateConflict}</span>
                </span>
                <button type="button" onClick={() => handleImport(true)} className="eco-btn-secondary py-1.5 px-3 text-xs">
                  Re-import Anyway
                </button>
              </div>
            )}

            {error && (
              <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
                <AlertCircle size={16} className="shrink-0" />
                <span>{error}</span>
              </div>
            )}

            {importResult && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-900 space-y-1">
                <p className="font-bold flex items-center gap-1.5">
                  <CheckCircle2 size={15} /> Imported {importResult.valid_records} of {importResult.total_records} records ({importResult.completeness_pct}% completeness).
                </p>
                {importResult.errors?.length > 0 && (
                  <p className="text-red-700">Errors flagged: {importResult.errors.join(' | ')}</p>
                )}
              </div>
            )}
          </div>

          {/* Dedicated Individual Dataset Carbon Analysis shown IMMEDIATELY below success */}
          {importResult?.analysis && (
            <DatasetAnalysisPanel
              analysis={importResult.analysis}
              onOpenFullPage={(id) => openDatasetAnalysis(id)}
            />
          )}
        </div>
      )}

      {subTab === 'quality' && (
        historyLoading ? <LoadingSkeleton label="Checking dataset quality..." /> : quality ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
            <KPIStatCard label="Total Stored Records" value={quality.total_records} icon={Database} />
            <KPIStatCard label="Unique Days Covered" value={quality.unique_days} note={quality.date_coverage_start ? `${quality.date_coverage_start} to ${quality.date_coverage_end}` : 'No dates yet'} icon={FileSpreadsheet} iconBg="bg-sky-100 text-sky-600" />
            <KPIStatCard label="Date Completeness" value={`${quality.completeness_pct}%`} icon={CheckCircle2} iconBg="bg-emerald-100 text-emerald-700" />
            <KPIStatCard label="Outlier Alerts" value={quality.outlier_alerts} note={`${quality.duplicate_dates} duplicate dates · ${quality.zero_reading_records} zero rows`} icon={ShieldAlert} iconBg="bg-amber-100 text-amber-600" />
          </div>
        ) : <EmptyState title="No quality stats available" />
      )}

      {subTab === 'history' && (
        historyLoading ? <LoadingSkeleton /> : importsHistory.length === 0 ? (
          <EmptyState
            icon={FileSpreadsheet}
            title="No CSV datasets imported yet"
            description="Upload a CSV file in the Import CSV tab to populate your import history."
          />
        ) : (
          <div className="eco-card p-6 overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="text-xs uppercase text-slate-400 border-b border-eco-100">
                <tr>
                  <th className="py-3 pr-4">Dataset</th>
                  <th className="py-3 pr-4">Period</th>
                  <th className="py-3 pr-4">Valid / Total</th>
                  <th className="py-3 pr-4">Total CO₂e</th>
                  <th className="py-3 pr-4">Status</th>
                  <th className="py-3 text-right">Analysis</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {importsHistory.map((imp) => (
                  <tr key={imp.id}>
                    <td className="py-3 pr-4 font-semibold text-slate-800">{imp.original_filename || imp.dataset_name}</td>
                    <td className="py-3 pr-4 text-xs text-slate-600 whitespace-nowrap">
                      {imp.reporting_label || (imp.date_coverage_start ? `${imp.date_coverage_start} → ${imp.date_coverage_end}` : '—')}
                    </td>
                    <td className="py-3 pr-4 text-xs">{imp.valid_records} / {imp.total_records}</td>
                    <td className="py-3 pr-4 text-xs font-bold text-forest-900 whitespace-nowrap">
                      {imp.total_emissions_kg != null ? `${Number(imp.total_emissions_kg).toLocaleString()} kg` : 'Ready'}
                    </td>
                    <td className="py-3 pr-4 text-xs">
                      <span className="capitalize font-semibold text-eco-700">{imp.classification_status || imp.status}</span>
                    </td>
                    <td className="py-3 text-right whitespace-nowrap">
                      {imp.status === 'completed' ? (
                        <button
                          type="button"
                          onClick={() => openDatasetAnalysis(imp.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-eco-50 hover:bg-eco-100 px-2.5 py-1 text-xs font-bold text-eco-800"
                        >
                          <Eye size={13} /> View Analysis
                        </button>
                      ) : (
                        <span className="text-xs text-slate-400">Failed</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </div>
  );
}

export default DatasetImportPage;
