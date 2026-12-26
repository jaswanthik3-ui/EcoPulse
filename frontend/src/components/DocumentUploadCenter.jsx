import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Eye,
  FileSpreadsheet,
  FileText,
  Image as ImageIcon,
  Loader2,
  PenLine,
  ShieldAlert,
  Upload,
} from 'lucide-react';
import {
  confirmUploadedDocument,
  fetchHouseholdBills,
  fetchOrganizationReports,
  submitManualHouseholdEntry,
  uploadHouseholdBill,
  uploadOrganizationReport,
} from '../api/client.js';

const getToday = () => {
  const n = new Date();
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, '0')}-${String(n.getDate()).padStart(2, '0')}`;
};
const currentMonthStr = () => getToday().slice(0, 7);
const monthBounds = (ym) => {
  if (!ym || !/^\d{4}-\d{2}$/.test(ym)) return { start: getToday(), end: getToday() };
  const [y, m] = ym.split('-').map(Number);
  const last = new Date(y, m, 0).getDate();
  return {
    start: `${y}-${String(m).padStart(2, '0')}-01`,
    end: `${y}-${String(m).padStart(2, '0')}-${String(last).padStart(2, '0')}`,
  };
};

const fmtNum = (val, unit = '') => {
  if (val === null || val === undefined) return 'Data Not Provided';
  const num = Number(val);
  if (!Number.isFinite(num)) return 'Data Not Provided';
  return `${num.toLocaleString(undefined, { maximumFractionDigits: 3 })}${unit ? ` ${unit}` : ''}`;
};

const confidenceBadge = (level) => {
  if (level === 'high') return 'bg-emerald-100 text-emerald-800 border-emerald-200';
  if (level === 'medium') return 'bg-amber-100 text-amber-800 border-amber-200';
  return 'bg-rose-100 text-rose-800 border-rose-200';
};

function DocumentUploadCenter({ mode = 'organization', onConfirmed, onViewReport, onAuthError }) {
  const isOrg = mode === 'organization';
  const accept = isOrg ? '.pdf,.xlsx,.xls,.csv' : '.pdf,.png,.jpg,.jpeg';

  const [entryMode, setEntryMode] = useState('upload'); // 'upload' | 'manual' (household)
  const [documents, setDocuments] = useState([]);
  const [loadingList, setLoadingList] = useState(true);
  const [selectedFile, setSelectedFile] = useState(null);
  const [imagePreviewUrl, setImagePreviewUrl] = useState('');

  // Compulsory Reporting Period fields
  const initMonth = currentMonthStr();
  const initBounds = monthBounds(initMonth);
  const [reportingFrequency, setReportingFrequency] = useState('monthly');
  const [reportingPeriod, setReportingPeriod] = useState(initMonth);
  const [startDate, setStartDate] = useState(initBounds.start);
  const [endDate, setEndDate] = useState(initBounds.end);
  const [documentRole, setDocumentRole] = useState('primary_report');

  // Household manual consumption form
  const [manualForm, setManualForm] = useState({
    electricity_kwh: '',
    water_litres: '',
    fuel_litres: '',
    fuel_type: 'petrol',
    notes: '',
  });

  const [uploading, setUploading] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');

  // Staged document awaiting confirmation
  const [stagedDoc, setStagedDoc] = useState(null);
  const [confirmForm, setConfirmForm] = useState({
    reporting_period: initMonth,
    reporting_frequency: 'monthly',
    start_date: initBounds.start,
    end_date: initBounds.end,
    document_role: 'primary_report',
    electricity_kwh: '',
    water_litres: '',
    fuel_litres: '',
    fuel_type: 'petrol',
    notes: '',
  });
  const [confirming, setConfirming] = useState(false);
  const [latestResult, setLatestResult] = useState(null);

  const loadDocs = useCallback(async () => {
    setLoadingList(true);
    try {
      const res = isOrg ? await fetchOrganizationReports() : await fetchHouseholdBills();
      setDocuments(Array.isArray(res?.documents) ? res.documents : []);
    } catch (err) {
      if (err?.response?.status === 401 && onAuthError) {
        onAuthError();
        return;
      }
      setDocuments([]);
    } finally {
      setLoadingList(false);
    }
  }, [isOrg, onAuthError]);

  useEffect(() => {
    loadDocs();
  }, [loadDocs]);

  useEffect(() => {
    return () => {
      if (imagePreviewUrl) URL.revokeObjectURL(imagePreviewUrl);
    };
  }, [imagePreviewUrl]);

  const handleMonthChange = (ym) => {
    setReportingPeriod(ym);
    const b = monthBounds(ym);
    setStartDate(b.start);
    setEndDate(b.end);
  };

  const handleFrequencyChange = (freq) => {
    setReportingFrequency(freq);
    const year = (reportingPeriod || currentMonthStr()).slice(0, 4);
    if (freq === 'monthly') {
      const b = monthBounds(reportingPeriod);
      setStartDate(b.start);
      setEndDate(b.end);
    } else if (freq === 'quarterly') {
      setStartDate(`${year}-07-01`);
      setEndDate(`${year}-09-30`);
    } else if (freq === 'annual') {
      setStartDate(`${year}-01-01`);
      setEndDate(`${year}-12-31`);
    }
  };

  const validatePeriod = () => {
    if (!startDate || !endDate) {
      return 'Please provide both Start Date and End Date for the reporting period.';
    }
    if (endDate < startDate) {
      return 'Reporting End Date cannot be earlier than Start Date.';
    }
    return '';
  };

  const handleFileChosen = (file) => {
    if (!file) return;
    setError('');
    setSuccessMsg('');
    setLatestResult(null);
    if (file.size > 10 * 1024 * 1024) {
      setError('File exceeds maximum allowed size of 10 MB.');
      return;
    }
    setSelectedFile(file);
    if (imagePreviewUrl) URL.revokeObjectURL(imagePreviewUrl);
    if (file.type?.startsWith('image/')) {
      setImagePreviewUrl(URL.createObjectURL(file));
    } else {
      setImagePreviewUrl('');
    }
  };

  const handleUpload = async () => {
    const periodErr = validatePeriod();
    if (periodErr) {
      setError(periodErr);
      return;
    }
    if (!selectedFile) {
      setError('Please select a file to upload first.');
      return;
    }
    setUploading(true);
    setError('');
    setSuccessMsg('');
    setLatestResult(null);

    const meta = {
      reporting_period: startDate.slice(0, 7),
      reporting_frequency: reportingFrequency,
      start_date: startDate,
      end_date: endDate,
      document_role: isOrg ? documentRole : 'primary_report',
    };

    try {
      const doc = isOrg
        ? await uploadOrganizationReport(selectedFile, meta)
        : await uploadHouseholdBill(selectedFile, meta);
      const ev = doc.extracted_values || {};
      setStagedDoc(doc);
      setConfirmForm({
        reporting_period: doc.reporting_period || startDate.slice(0, 7),
        reporting_frequency: doc.reporting_frequency || reportingFrequency,
        start_date: doc.start_date || startDate,
        end_date: doc.end_date || endDate,
        document_role: doc.document_role || (isOrg ? documentRole : 'primary_report'),
        electricity_kwh: ev.electricity_kwh != null ? String(ev.electricity_kwh) : '',
        water_litres: ev.water_litres != null ? String(ev.water_litres) : '',
        fuel_litres: ev.fuel_litres != null ? String(ev.fuel_litres) : '',
        fuel_type: ev.fuel_type || 'petrol',
        notes: '',
      });
      await loadDocs();
    } catch (err) {
      if (err?.response?.status === 401 && onAuthError) {
        onAuthError();
        return;
      }
      setError(
        err?.response?.data?.detail ||
          'Unable to process uploaded document. Please check file format and profile setup.'
      );
    } finally {
      setUploading(false);
    }
  };

  const handleManualSubmit = async (e) => {
    e.preventDefault();
    const periodErr = validatePeriod();
    if (periodErr) {
      setError(periodErr);
      return;
    }
    const eVal = manualForm.electricity_kwh.trim() === '' ? null : Number(manualForm.electricity_kwh);
    const wVal = manualForm.water_litres.trim() === '' ? null : Number(manualForm.water_litres);
    const fVal = manualForm.fuel_litres.trim() === '' ? null : Number(manualForm.fuel_litres);
    if (eVal === null && wVal === null && fVal === null) {
      setError('Enter at least one consumption value.');
      return;
    }
    setUploading(true);
    setError('');
    try {
      const res = await submitManualHouseholdEntry({
        reporting_frequency: reportingFrequency,
        reporting_period: startDate.slice(0, 7),
        start_date: startDate,
        end_date: endDate,
        electricity_kwh: eVal,
        water_litres: wVal,
        fuel_litres: fVal,
        fuel_type: fVal !== null ? manualForm.fuel_type : null,
        notes: manualForm.notes.trim(),
      });
      setLatestResult({ ...res.calculation, document_id: res.document.id, filename: res.document.filename });
      setManualForm({ electricity_kwh: '', water_litres: '', fuel_litres: '', fuel_type: 'petrol', notes: '' });
      setSuccessMsg('Household consumption saved and CO₂e emissions calculated.');
      await loadDocs();
      onConfirmed?.(res.calculation);
    } catch (err) {
      setError(err?.response?.data?.detail || 'Unable to save manual entry.');
    } finally {
      setUploading(false);
    }
  };

  const handleConfirm = async (e) => {
    e.preventDefault();
    if (!stagedDoc) return;

    const eVal = confirmForm.electricity_kwh.trim() === '' ? null : Number(confirmForm.electricity_kwh);
    const wVal = confirmForm.water_litres.trim() === '' ? null : Number(confirmForm.water_litres);
    const fVal = confirmForm.fuel_litres.trim() === '' ? null : Number(confirmForm.fuel_litres);

    if (eVal === null && wVal === null && fVal === null) {
      setError('Enter at least one verified consumption value before confirming.');
      return;
    }
    if (confirmForm.end_date < confirmForm.start_date) {
      setError('End date cannot be earlier than start date.');
      return;
    }

    setConfirming(true);
    setError('');
    try {
      const payload = {
        reporting_period: confirmForm.start_date.slice(0, 7),
        reporting_frequency: confirmForm.reporting_frequency,
        start_date: confirmForm.start_date,
        end_date: confirmForm.end_date,
        document_role: confirmForm.document_role,
        electricity_kwh: eVal,
        water_litres: wVal,
        fuel_litres: fVal,
        fuel_type: fVal !== null ? confirmForm.fuel_type : null,
        notes: confirmForm.notes,
        recalculate: true,
      };
      const res = await confirmUploadedDocument(stagedDoc.id, payload);
      setLatestResult({ ...res.calculation, document_id: res.document.id, filename: res.document.filename });
      setStagedDoc(null);
      setSelectedFile(null);
      setSuccessMsg('Confirmed! Individual report analysis persisted and dashboard refreshed.');
      await loadDocs();
      onConfirmed?.(res.calculation);
    } catch (err) {
      if (err?.response?.status === 401 && onAuthError) {
        onAuthError();
        return;
      }
      setError(err?.response?.data?.detail || 'Failed to confirm document and calculate emissions.');
    } finally {
      setConfirming(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Compact Header Banner */}
      <div className="rounded-[22px] bg-gradient-to-br from-forest-900 via-forest-800 to-eco-700 p-5 text-white shadow-soft flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-[11px] uppercase tracking-wider font-semibold text-emerald-200 flex items-center gap-1.5">
            {isOrg ? <FileSpreadsheet size={13} /> : <ImageIcon size={13} />}
            {isOrg ? 'Organization Upload Center' : 'Household Upload Center'}
          </p>
          <h2 className="text-xl font-extrabold mt-0.5">
            {isOrg ? 'Consolidated Reports & Supporting Bills' : 'Upload Utility Bill or Enter Usage'}
          </h2>
        </div>

        {!isOrg && (
          <div className="flex gap-1 rounded-xl bg-white/15 p-1">
            <button
              type="button"
              onClick={() => setEntryMode('upload')}
              className={`rounded-lg px-3 py-1.5 text-xs font-bold transition ${entryMode === 'upload' ? 'bg-white text-forest-900' : 'text-white'}`}
            >
              Upload Bill
            </button>
            <button
              type="button"
              onClick={() => setEntryMode('manual')}
              className={`rounded-lg px-3 py-1.5 text-xs font-bold transition inline-flex items-center gap-1 ${entryMode === 'manual' ? 'bg-white text-forest-900' : 'text-white'}`}
            >
              <PenLine size={12} /> Manual Entry
            </button>
          </div>
        )}
      </div>

      {/* Compulsory Reporting Period Section */}
      <div className="eco-card p-5 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div>
            <label htmlFor="rep-freq" className="block text-xs font-semibold text-slate-700 mb-1">
              Reporting Frequency *
            </label>
            <select
              id="rep-freq"
              className="eco-input py-2 text-xs"
              value={reportingFrequency}
              onChange={(e) => handleFrequencyChange(e.target.value)}
            >
              <option value="monthly">Monthly</option>
              <option value="quarterly">Quarterly</option>
              <option value="annual">Annual</option>
              <option value="custom">Custom Range</option>
            </select>
          </div>
          {reportingFrequency === 'monthly' && (
            <div>
              <label htmlFor="upload-period" className="block text-xs font-semibold text-slate-700 mb-1">
                Month &amp; Year *
              </label>
              <input
                id="upload-period"
                type="month"
                value={reportingPeriod}
                onChange={(e) => handleMonthChange(e.target.value)}
                className="eco-input py-2 text-xs"
              />
            </div>
          )}
          <div>
            <label htmlFor="rep-start" className="block text-xs font-semibold text-slate-700 mb-1">
              Start Date *
            </label>
            <input id="rep-start" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="eco-input py-2 text-xs" />
          </div>
          <div>
            <label htmlFor="rep-end" className="block text-xs font-semibold text-slate-700 mb-1">
              End Date *
            </label>
            <input id="rep-end" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="eco-input py-2 text-xs" />
          </div>
        </div>

        {isOrg && (
          <div className="flex flex-wrap items-center gap-3 pt-1">
            <span className="text-xs font-semibold text-slate-700">Document Role:</span>
            {[
              { id: 'primary_report', label: 'Primary Organization Report (Counts in Totals)' },
              { id: 'supporting_document', label: 'Supporting Utility Bill (Verification Only, No Double-Count)' },
            ].map((role) => (
              <label key={role.id} className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
                <input
                  type="radio"
                  name="document_role"
                  checked={documentRole === role.id}
                  onChange={() => setDocumentRole(role.id)}
                  className="text-eco-600 focus:ring-eco-500"
                />
                {role.label}
              </label>
            ))}
          </div>
        )}

        {entryMode === 'upload' ? (
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 items-center pt-1">
            <label
              htmlFor="dual-file-upload"
              onDragOver={(e) => { e.preventDefault(); setDragActive(true); }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                if (e.dataTransfer.files?.[0]) handleFileChosen(e.dataTransfer.files[0]);
              }}
              className={`md:col-span-3 flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-6 text-center cursor-pointer transition ${
                dragActive ? 'border-eco-500 bg-eco-50' : 'border-eco-200 bg-eco-50/40 hover:bg-eco-50/80'
              }`}
            >
              <Upload size={24} className="text-eco-600 mb-1.5" />
              <p className="text-sm font-bold text-slate-800">
                {selectedFile ? selectedFile.name : 'Drag & drop file here, or click to browse'}
              </p>
              <p className="text-xs text-slate-500 mt-0.5">
                {isOrg ? 'CSV, XLSX, XLS, PDF' : 'Electricity/Water Bills: PDF, PNG, JPG, JPEG'} · Max 10 MB
              </p>
              <input
                id="dual-file-upload"
                type="file"
                accept={accept}
                className="sr-only"
                onChange={(e) => handleFileChosen(e.target.files?.[0])}
              />
            </label>
            <button
              type="button"
              disabled={!selectedFile || uploading}
              onClick={handleUpload}
              className="eco-btn-primary w-full py-3"
            >
              {uploading ? <><Loader2 size={15} className="animate-spin" /> Extracting...</> : 'Extract & Preview'}
            </button>
          </div>
        ) : (
          <form onSubmit={handleManualSubmit} className="space-y-3 pt-1">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <input type="number" min="0" step="any" placeholder="Electricity (kWh)" className="eco-input py-2 text-xs" value={manualForm.electricity_kwh} onChange={(e) => setManualForm((p) => ({ ...p, electricity_kwh: e.target.value }))} />
              <input type="number" min="0" step="any" placeholder="Water (Litres)" className="eco-input py-2 text-xs" value={manualForm.water_litres} onChange={(e) => setManualForm((p) => ({ ...p, water_litres: e.target.value }))} />
              <input type="number" min="0" step="any" placeholder="Fuel (Litres)" className="eco-input py-2 text-xs" value={manualForm.fuel_litres} onChange={(e) => setManualForm((p) => ({ ...p, fuel_litres: e.target.value }))} />
              <select className="eco-input py-2 text-xs" value={manualForm.fuel_type} onChange={(e) => setManualForm((p) => ({ ...p, fuel_type: e.target.value }))}>
                <option value="petrol">Petrol</option>
                <option value="diesel">Diesel</option>
                <option value="lpg">LPG</option>
              </select>
            </div>
            <button type="submit" disabled={uploading} className="eco-btn-primary py-2.5 text-xs">
              {uploading ? 'Calculating...' : 'Save & Calculate Household CO₂e'}
            </button>
          </form>
        )}

        {error && (
          <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
            <AlertCircle size={15} className="shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}
        {successMsg && (
          <div role="status" className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-700">
            <CheckCircle2 size={15} className="shrink-0" />
            <span>{successMsg}</span>
          </div>
        )}
      </div>

      {/* Confirmation Screen */}
      {stagedDoc && (
        <form onSubmit={handleConfirm} className="eco-card border-eco-300 p-5 space-y-4" data-testid="confirmation-panel">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-extrabold text-forest-900">Confirm Extracted Values: {stagedDoc.filename}</h3>
              <p className="text-xs text-slate-500">
                Period: {confirmForm.start_date} to {confirmForm.end_date} ({confirmForm.reporting_frequency}) · Method: {stagedDoc.extraction_method}
              </p>
            </div>
            <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase ${confidenceBadge(stagedDoc.confidence)}`}>
              {stagedDoc.confidence} confidence
            </span>
          </div>

          {imagePreviewUrl && (
            <div className="rounded-xl border border-eco-100 bg-slate-50 p-2 max-h-60 overflow-auto flex justify-center">
              <img src={imagePreviewUrl} alt="Uploaded utility bill preview" className="max-h-56 rounded-lg object-contain" />
            </div>
          )}

          {stagedDoc.warnings?.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 space-y-1 text-xs text-amber-900">
              <p className="font-bold flex items-center gap-1.5"><AlertTriangle size={14} /> Warnings</p>
              {stagedDoc.warnings.map((w, idx) => <p key={idx}>{w}</p>)}
            </div>
          )}

          {stagedDoc.duplicate_warning && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800 flex items-center gap-2">
              <ShieldAlert size={14} className="shrink-0" />
              Duplicate reporting period detected — previous report is NOT silently overwritten.
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div>
              <label htmlFor="confirm-elec" className="block text-xs font-semibold mb-1">Electricity (kWh)</label>
              <input id="confirm-elec" type="number" min="0" step="any" placeholder="Data Not Provided" className="eco-input py-2 text-xs" value={confirmForm.electricity_kwh} onChange={(e) => setConfirmForm((p) => ({ ...p, electricity_kwh: e.target.value }))} />
            </div>
            <div>
              <label htmlFor="confirm-water" className="block text-xs font-semibold mb-1">Water (Litres)</label>
              <input id="confirm-water" type="number" min="0" step="any" placeholder="Data Not Provided" className="eco-input py-2 text-xs" value={confirmForm.water_litres} onChange={(e) => setConfirmForm((p) => ({ ...p, water_litres: e.target.value }))} />
            </div>
            <div>
              <label htmlFor="confirm-fuel" className="block text-xs font-semibold mb-1">Fuel (Litres)</label>
              <input id="confirm-fuel" type="number" min="0" step="any" placeholder="Data Not Provided" className="eco-input py-2 text-xs" value={confirmForm.fuel_litres} onChange={(e) => setConfirmForm((p) => ({ ...p, fuel_litres: e.target.value }))} />
            </div>
            <div>
              <label htmlFor="confirm-fuel-type" className="block text-xs font-semibold mb-1">Fuel Type</label>
              <select id="confirm-fuel-type" className="eco-input py-2 text-xs" value={confirmForm.fuel_type} onChange={(e) => setConfirmForm((p) => ({ ...p, fuel_type: e.target.value }))}>
                <option value="petrol">Petrol</option>
                <option value="diesel">Diesel</option>
                <option value="lpg">LPG</option>
              </select>
            </div>
          </div>

          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setStagedDoc(null)} className="eco-btn-secondary py-2 px-3 text-xs">Cancel</button>
            <button type="submit" disabled={confirming} className="eco-btn-primary py-2 px-4 text-xs">
              {confirming ? 'Calculating...' : 'Confirm & Calculate CO₂e'}
            </button>
          </div>
        </form>
      )}

      {/* Latest Calculated Result Quick Card */}
      {latestResult && (
        <div className="eco-card bg-eco-50/80 border-eco-200 p-5 flex flex-wrap items-center justify-between gap-4" data-testid="calculation-result-card">
          <div>
            <p className="text-[11px] font-bold uppercase text-eco-700">
              {latestResult.reporting_label || latestResult.reporting_period} · {latestResult.filename || 'Report'}
            </p>
            <p className="text-2xl font-extrabold text-forest-900 mt-0.5">
              {fmtNum(latestResult.total_emissions_kg)} <span className="text-sm font-medium text-eco-700">kg CO₂e</span>
            </p>
          </div>
          {onViewReport && latestResult.document_id && (
            <button type="button" onClick={() => onViewReport(latestResult.document_id)} className="eco-btn-primary py-2 px-4 text-xs">
              <Eye size={14} /> Open Full Report Analysis
            </button>
          )}
        </div>
      )}

      {/* Uploaded Documents History with Direct Individual Report Analysis Link */}
      <div className="eco-card p-5">
        <div className="flex items-center justify-between mb-3">
          <h3 className="font-bold text-sm text-slate-900">Uploaded Documents &amp; Individual Reports</h3>
          <span className="text-xs text-slate-500">{documents.length} records</span>
        </div>
        {loadingList ? (
          <div className="py-6 text-center"><Loader2 size={20} className="animate-spin mx-auto text-eco-600" /></div>
        ) : documents.length === 0 ? (
          <p className="text-xs text-slate-400 py-5 text-center">No documents uploaded yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-eco-100 text-slate-500">
                  <th className="py-2 pr-3">File</th>
                  <th className="py-2 px-2">Role</th>
                  <th className="py-2 px-2">Period</th>
                  <th className="py-2 px-2">Status</th>
                  <th className="py-2 px-2 text-right">CO₂e</th>
                  <th className="py-2 pl-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {documents.map((d) => (
                  <tr key={d.id} className="border-b border-slate-100 last:border-0">
                    <td className="py-2.5 pr-3 font-medium text-slate-800 flex items-center gap-1.5">
                      <FileText size={13} className="text-eco-600 shrink-0" />
                      <span className="truncate max-w-[180px]">{d.filename}</span>
                    </td>
                    <td className="py-2.5 px-2 text-[10px] text-slate-500">
                      {d.document_role === 'supporting_document' ? 'Supporting' : 'Primary'}
                    </td>
                    <td className="py-2.5 px-2 text-slate-600 whitespace-nowrap">
                      {d.reporting_label || d.reporting_period || '—'}
                    </td>
                    <td className="py-2.5 px-2">
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        d.validation_status === 'confirmed'
                          ? 'bg-emerald-100 text-emerald-800'
                          : 'bg-amber-100 text-amber-800'
                      }`}>
                        {d.validation_status}
                      </span>
                    </td>
                    <td className="py-2.5 px-2 text-right font-bold text-slate-800 whitespace-nowrap">
                      {d.calculation_summary?.total_emissions_kg !== undefined
                        ? `${fmtNum(d.calculation_summary.total_emissions_kg)} kg`
                        : '—'}
                    </td>
                    <td className="py-2.5 pl-2 text-right whitespace-nowrap">
                      {d.validation_status === 'confirmed' ? (
                        <button
                          type="button"
                          onClick={() => onViewReport?.(d.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-eco-50 hover:bg-eco-100 px-2.5 py-1 text-[11px] font-bold text-eco-800"
                        >
                          <Eye size={12} /> View Analysis
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => {
                            const ev = d.extracted_values || {};
                            setStagedDoc(d);
                            setConfirmForm({
                              reporting_period: d.reporting_period || currentMonthStr(),
                              reporting_frequency: d.reporting_frequency || 'monthly',
                              start_date: d.start_date || monthBounds(d.reporting_period || currentMonthStr()).start,
                              end_date: d.end_date || monthBounds(d.reporting_period || currentMonthStr()).end,
                              document_role: d.document_role || 'primary_report',
                              electricity_kwh: ev.electricity_kwh != null ? String(ev.electricity_kwh) : '',
                              water_litres: ev.water_litres != null ? String(ev.water_litres) : '',
                              fuel_litres: ev.fuel_litres != null ? String(ev.fuel_litres) : '',
                              fuel_type: ev.fuel_type || 'petrol',
                              notes: '',
                            });
                          }}
                          className="text-amber-700 hover:underline font-bold text-[11px]"
                        >
                          Review &amp; Confirm
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

export default DocumentUploadCenter;
