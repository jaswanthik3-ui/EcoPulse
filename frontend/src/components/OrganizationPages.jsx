import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  Building2,
  Car,
  CheckCircle2,
  Droplets,
  Gauge,
  Loader2,
  ShieldCheck,
  Sparkles,
  Upload,
  Zap,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  addOrganizationMember,
  fetchLatestRecommendations,
  fetchMyOrganization,
  fetchOrganizationEmissions,
  fetchOrganizationReports,
  fetchOrganizationThreshold,
  removeOrganizationMember,
  saveOrganizationProfile,
  updateOrganizationThreshold,
} from '../api/client.js';
import { KPIStatCard } from './ui/Primitives.jsx';

const PIE_COLORS = ['#f59e0b', '#0ea5e9', '#8b5cf6'];

const fmt = (val, suffix = '') => {
  if (val === null || val === undefined) return 'Not available';
  return `${Number(val).toLocaleString(undefined, { maximumFractionDigits: 2 })}${suffix ? ` ${suffix}` : ''}`;
};

const statusBadgeStyle = (status) => {
  if (status === 'HIGH') return 'bg-rose-50 border-rose-200 text-rose-800';
  if (status === 'AT_THRESHOLD') return 'bg-amber-50 border-amber-200 text-amber-800';
  if (status === 'LOW') return 'bg-emerald-50 border-emerald-200 text-emerald-800';
  return 'bg-slate-50 border-slate-200 text-slate-700';
};

export function OrganizationDashboard({ user, onNavigate, onViewReport, onAuthError }) {
  const [groupBy, setGroupBy] = useState('monthly');
  const [data, setData] = useState(null);
  const [recentDocs, setRecentDocs] = useState([]);
  const [topRecs, setTopRecs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [res, docsRes, recRes] = await Promise.all([
        fetchOrganizationEmissions(groupBy),
        fetchOrganizationReports().catch(() => ({ documents: [] })),
        fetchLatestRecommendations().catch(() => null),
      ]);
      setData(res);
      setRecentDocs(Array.isArray(docsRes?.documents) ? docsRes.documents.slice(0, 3) : []);
      const actions = recRes?.top_actions?.length ? recRes.top_actions : recRes?.recommendations || [];
      setTopRecs(actions.slice(0, 3));
    } catch (err) {
      if (err?.response?.status === 401 && onAuthError) {
        onAuthError();
        return;
      }
      setError('Unable to load organization emissions summary.');
    } finally {
      setLoading(false);
    }
  }, [groupBy, onAuthError]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) {
    return (
      <div className="eco-card p-10 flex justify-center">
        <Loader2 size={26} className="animate-spin text-eco-600" />
      </div>
    );
  }

  const org = data?.organization;
  const latest = data?.latest;
  const comp = data?.comparison;
  const series = data?.series || [];
  const pct = latest?.contribution_pct || {};

  const status = latest?.threshold_status || 'NOT_CONFIGURED';
  const statusLabel =
    status === 'HIGH'
      ? 'HIGH'
      : status === 'LOW'
      ? 'LOW'
      : status === 'AT_THRESHOLD'
      ? 'AT THRESHOLD'
      : 'NOT CONFIGURED';

  const pieData = latest
    ? [
        latest.electricity_emissions_kg != null && { name: 'Electricity', value: latest.electricity_emissions_kg },
        latest.water_emissions_kg != null && { name: 'Water', value: latest.water_emissions_kg },
        latest.fuel_emissions_kg != null && { name: 'Fuel', value: latest.fuel_emissions_kg },
      ].filter(Boolean)
    : [];

  return (
    <div className="space-y-5">
      {/* Compact Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-extrabold text-forest-900">
            {org ? org.name : `Welcome, ${user?.name || 'Admin'}`}
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            {org
              ? `${org.organization_type.replace('_', ' ')} · ${org.location} · Latest period: ${latest?.reporting_label || latest?.reporting_period || 'None yet'}`
              : 'Complete Organization Profile to configure thresholds and start tracking.'}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {!org && (
            <button type="button" onClick={() => onNavigate('Organization Profile')} className="eco-btn-secondary py-2 px-3 text-xs">
              Setup Profile
            </button>
          )}
          <button type="button" onClick={() => onNavigate('Monthly Reports')} className="eco-btn-primary py-2 px-3.5 text-xs">
            <Upload size={14} /> Upload Report
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">{error}</div>
      )}

      {/* A. 4 Compact Key KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KPIStatCard
          label="Total Monthly CO₂e"
          value={latest ? fmt(latest.total_emissions_kg) : 'Not available'}
          unit={latest ? 'kg CO₂e' : ''}
          note={latest ? latest.reporting_label || latest.reporting_period : 'Awaiting confirmed report'}
          icon={Building2}
          iconBg="bg-eco-100 text-eco-700"
        />
        <KPIStatCard
          label="Emission Threshold"
          value={org?.monthly_threshold_kg_co2e != null ? fmt(org.monthly_threshold_kg_co2e) : 'Not configured'}
          unit={org?.monthly_threshold_kg_co2e != null ? 'kg CO₂e' : ''}
          note={org?.monthly_threshold_kg_co2e != null ? 'Configured target' : 'Set in Threshold Settings'}
          icon={Gauge}
          iconBg="bg-slate-100 text-slate-700"
        />
        <div className={`rounded-[20px] border p-5 flex flex-col justify-between shadow-card ${statusBadgeStyle(latest ? status : 'NOT_CONFIGURED')}`}>
          <p className="text-xs font-bold uppercase tracking-wider opacity-80">Threshold Status</p>
          <p className="text-xl font-extrabold mt-2 flex items-center gap-1.5" data-testid="org-emission-status">
            {status === 'HIGH' ? <AlertTriangle size={19} /> : status === 'LOW' ? <ShieldCheck size={19} /> : <Gauge size={19} />}
            {latest ? (status === 'HIGH' ? 'HIGH EMISSION' : status === 'LOW' ? 'LOW EMISSION' : statusLabel) : statusLabel}
          </p>
          <p className="text-[11px] opacity-80 mt-1">
            {latest?.threshold_variance_pct != null
              ? `${latest.threshold_variance_pct > 0 ? '+' : ''}${latest.threshold_variance_pct}% vs threshold`
              : 'Configure threshold to classify'}
          </p>
        </div>
        <KPIStatCard
          label="Change vs Prev Month"
          value={comp?.available ? `${comp.change_pct > 0 ? '+' : ''}${comp.change_pct}%` : 'Not available'}
          unit=""
          note={comp?.available ? `${comp.previous_period} → ${comp.current_period}` : 'Need ≥ 2 confirmed periods'}
          icon={Sparkles}
          iconBg="bg-sky-100 text-sky-700"
        />
      </div>

      {/* B & C. Emissions Trend + Emissions by Source */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
        <div className="eco-card p-5 xl:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h3 className="font-bold text-sm text-slate-900">Emissions Trend</h3>
            <div className="flex gap-1 bg-eco-50 rounded-xl p-1 border border-eco-100">
              {['monthly', 'quarterly', 'yearly'].map((g) => (
                <button
                  key={g}
                  type="button"
                  onClick={() => setGroupBy(g)}
                  className={`px-3 py-1 rounded-lg text-xs font-semibold capitalize ${
                    groupBy === g ? 'bg-white text-eco-700 shadow-sm' : 'text-slate-500 hover:text-slate-800'
                  }`}
                >
                  {g}
                </button>
              ))}
            </div>
          </div>
          {series.length === 0 ? (
            <p className="text-xs text-slate-400 py-14 text-center">Upload &amp; confirm a report to view emission trends.</p>
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2f2e7" />
                  <XAxis dataKey="period" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="total_emissions_kg" name="Total kg CO₂e" fill="#168d48" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="eco-card p-5 space-y-3">
          <h3 className="font-bold text-sm text-slate-900">Emissions by Source</h3>
          {pieData.length > 0 && (
            <div className="h-36">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={pieData} dataKey="value" nameKey="name" innerRadius={34} outerRadius={58} paddingAngle={3}>
                    {pieData.map((_, idx) => <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />)}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="space-y-1.5 text-xs">
            {[
              { label: 'Electricity', icon: Zap, color: 'text-amber-600', em: latest?.electricity_emissions_kg, share: pct.electricity },
              { label: 'Water', icon: Droplets, color: 'text-sky-600', em: latest?.water_emissions_kg, share: pct.water },
              { label: 'Fuel', icon: Car, color: 'text-purple-600', em: latest?.fuel_emissions_kg, share: pct.fuel },
            ].map((row) => (
              <div key={row.label} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
                <span className="flex items-center gap-1.5 font-semibold text-slate-700">
                  <row.icon size={13} className={row.color} /> {row.label}
                </span>
                <span className="font-bold text-slate-900">
                  {row.em != null ? `${fmt(row.em, 'kg')} (${row.share ?? 0}%)` : 'Not available'}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* D & E. Top 3 AI Insights + Latest 3 Reports */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="eco-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
              <Sparkles size={15} className="text-eco-600" /> AI Insights (Top 3)
            </h3>
            <button type="button" onClick={() => onNavigate('AI Recommendations')} className="text-xs font-bold text-eco-700 hover:underline">
              View All →
            </button>
          </div>
          {topRecs.length === 0 ? (
            <p className="text-xs text-slate-400 py-4">No AI recommendations generated yet. Open AI Recommendations to generate insights from your real emissions.</p>
          ) : (
            <div className="space-y-2">
              {topRecs.map((rec, i) => (
                <div key={i} className="rounded-xl bg-eco-50/50 border border-eco-100 p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900 truncate">{rec.title}</span>
                    <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold shrink-0 ${
                      rec.priority === 'High' ? 'bg-rose-100 text-rose-800' : rec.priority === 'Low' ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'
                    }`}>
                      {rec.priority}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-600 mt-1 line-clamp-2">{rec.expected_benefit || rec.description}</p>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="eco-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-sm text-slate-900">Recent Reports (Latest 3)</h3>
            <button type="button" onClick={() => onNavigate('Monthly Reports')} className="text-xs font-bold text-eco-700 hover:underline">
              View All →
            </button>
          </div>
          {recentDocs.length === 0 ? (
            <p className="text-xs text-slate-400 py-4">No reports uploaded yet.</p>
          ) : (
            <div className="space-y-2">
              {recentDocs.map((d) => (
                <div key={d.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 border border-slate-100 px-3.5 py-2.5 text-xs">
                  <div className="min-w-0">
                    <p className="font-semibold text-slate-800 truncate max-w-[200px]">{d.filename}</p>
                    <p className="text-[11px] text-slate-500">
                      {d.reporting_label || d.reporting_period || 'Period unset'} · {d.validation_status}
                    </p>
                  </div>
                  <div className="flex items-center gap-2.5">
                    <span className="font-bold text-forest-900 whitespace-nowrap">
                      {d.calculation_summary?.total_emissions_kg != null ? `${fmt(d.calculation_summary.total_emissions_kg, 'kg')}` : 'Pending'}
                    </span>
                    {d.validation_status === 'confirmed' && onViewReport && (
                      <button type="button" onClick={() => onViewReport(d.id)} className="text-[11px] font-bold text-eco-700 hover:underline">
                        View
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function OrganizationProfilePage({ onSaved, onAuthError }) {
  const [orgData, setOrgData] = useState(null);
  const [memberEmail, setMemberEmail] = useState('');
  const [memberRole, setMemberRole] = useState('member');
  const [form, setForm] = useState({
    name: '',
    organization_type: 'college_university',
    location: '',
    occupants_count: '100',
    occupant_label: 'students',
    building_area_sqm: '',
    reporting_frequency: 'monthly',
    threshold_period: 'monthly',
    reporting_period: '',
    monthly_threshold_kg_co2e: '',
    threshold_notes: '',
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  useEffect(() => {
    fetchMyOrganization()
      .then((org) => {
        setOrgData(org);
        setForm({
          name: org.name || '',
          organization_type: org.organization_type || 'other',
          location: org.location || '',
          occupants_count: String(org.occupants_count || 100),
          occupant_label: org.occupant_label || 'employees',
          building_area_sqm: org.building_area_sqm ? String(org.building_area_sqm) : '',
          reporting_frequency: org.reporting_frequency || 'monthly',
          threshold_period: org.threshold_period || 'monthly',
          reporting_period: org.reporting_period || '',
          monthly_threshold_kg_co2e: org.monthly_threshold_kg_co2e ? String(org.monthly_threshold_kg_co2e) : '',
          threshold_notes: org.threshold_notes || '',
        });
      })
      .catch((err) => {
        if (err?.response?.status === 401 && onAuthError) onAuthError();
      })
      .finally(() => setLoading(false));
  }, [onAuthError]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      const payload = {
        name: form.name.trim(),
        organization_type: form.organization_type,
        location: form.location.trim(),
        occupants_count: Number(form.occupants_count),
        occupant_label: form.occupant_label,
        building_area_sqm: form.building_area_sqm.trim() ? Number(form.building_area_sqm) : null,
        reporting_frequency: form.reporting_frequency,
        threshold_period: form.threshold_period,
        reporting_period: form.reporting_period.trim() || null,
        monthly_threshold_kg_co2e: form.monthly_threshold_kg_co2e.trim() ? Number(form.monthly_threshold_kg_co2e) : null,
        threshold_notes: form.threshold_notes.trim(),
      };
      const savedOrg = await saveOrganizationProfile(payload);
      setOrgData(savedOrg);
      setSuccess('Organization profile saved successfully.');
      if (onSaved) onSaved();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to save organization profile.');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <div className="eco-card p-10 text-center"><Loader2 size={24} className="animate-spin mx-auto text-eco-600" /></div>;

  return (
    <form onSubmit={handleSubmit} className="eco-card p-6 space-y-5 max-w-3xl">
      <div>
        <h2 className="text-xl font-extrabold text-forest-900">Organization Profile</h2>
        <p className="text-xs text-slate-500 mt-1">Configure institutional details for normalized emission metrics and threshold tracking.</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div>
          <label htmlFor="org-name" className="block text-xs font-semibold mb-1">Organization Name *</label>
          <input id="org-name" required className="eco-input" value={form.name} onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))} placeholder="e.g. GreenTech University" />
        </div>
        <div>
          <label htmlFor="org-type" className="block text-xs font-semibold mb-1">Organization Type</label>
          <select id="org-type" className="eco-input" value={form.organization_type} onChange={(e) => setForm((p) => ({ ...p, organization_type: e.target.value }))}>
            <option value="college_university">College / University</option>
            <option value="school">School</option>
            <option value="hospital">Hospital</option>
            <option value="it_company">IT Company</option>
            <option value="factory">Factory</option>
            <option value="corporate_office">Corporate Office</option>
            <option value="other">Other</option>
          </select>
        </div>
        <div>
          <label htmlFor="org-location" className="block text-xs font-semibold mb-1">Location *</label>
          <input id="org-location" required className="eco-input" value={form.location} onChange={(e) => setForm((p) => ({ ...p, location: e.target.value }))} placeholder="e.g. Bengaluru, India" />
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label htmlFor="org-occupants" className="block text-xs font-semibold mb-1">Occupants *</label>
            <input id="org-occupants" type="number" min="1" required className="eco-input" value={form.occupants_count} onChange={(e) => setForm((p) => ({ ...p, occupants_count: e.target.value }))} />
          </div>
          <div>
            <label htmlFor="org-occ-label" className="block text-xs font-semibold mb-1">Label</label>
            <select id="org-occ-label" className="eco-input" value={form.occupant_label} onChange={(e) => setForm((p) => ({ ...p, occupant_label: e.target.value }))}>
              <option value="employees">Employees</option>
              <option value="students">Students</option>
              <option value="occupants">Occupants</option>
            </select>
          </div>
        </div>
        <div>
          <label htmlFor="org-area" className="block text-xs font-semibold mb-1">Building Area (m²) <span className="text-slate-400 font-normal">optional</span></label>
          <input id="org-area" type="number" min="1" step="any" className="eco-input" value={form.building_area_sqm} onChange={(e) => setForm((p) => ({ ...p, building_area_sqm: e.target.value }))} placeholder="e.g. 12000" />
        </div>
        <div>
          <label htmlFor="org-threshold" className="block text-xs font-semibold mb-1">Monthly Threshold (kg CO₂e) <span className="text-slate-400 font-normal">optional</span></label>
          <input id="org-threshold" type="number" min="1" step="any" className="eco-input" value={form.monthly_threshold_kg_co2e} onChange={(e) => setForm((p) => ({ ...p, monthly_threshold_kg_co2e: e.target.value }))} placeholder="e.g. 5000" />
        </div>
      </div>

      {error && <div className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700"><AlertCircle size={15} />{error}</div>}
      {success && <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-700"><CheckCircle2 size={15} />{success}</div>}

      <button type="submit" disabled={saving} className="eco-btn-primary">
        {saving ? <><Loader2 size={15} className="animate-spin" /> Saving...</> : 'Save Organization Profile'}
      </button>

      {orgData && (
        <div className="pt-5 border-t border-slate-100 space-y-3">
          <h3 className="text-sm font-bold text-slate-900">Authorized Organization Members</h3>
          <div className="flex flex-wrap gap-2">
            {(orgData.authorized_members || []).map((em) => (
              <span key={em} className="inline-flex items-center gap-1.5 rounded-full bg-eco-50 border border-eco-200 px-3 py-1 text-xs text-eco-900">
                {em} ({em === orgData.admin_email ? 'owner' : (orgData.member_roles?.[em] || 'member')})
                {em !== orgData.admin_email && (
                  <button
                    type="button"
                    onClick={async () => {
                      const updated = await removeOrganizationMember(em);
                      setOrgData(updated);
                    }}
                    className="text-rose-600 font-bold ml-1"
                    aria-label={`Remove ${em}`}
                  >
                    ×
                  </button>
                )}
              </span>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <input
              type="email"
              placeholder="colleague@company.com"
              className="eco-input py-2 text-xs flex-1 min-w-[200px]"
              value={memberEmail}
              onChange={(e) => setMemberEmail(e.target.value)}
            />
            <select
              className="eco-input py-2 text-xs w-32"
              value={memberRole}
              onChange={(e) => setMemberRole(e.target.value)}
            >
              <option value="member">Member</option>
              <option value="admin">Admin</option>
            </select>
            <button
              type="button"
              onClick={async () => {
                if (!memberEmail.trim()) return;
                try {
                  const updated = await addOrganizationMember(memberEmail.trim(), memberRole);
                  setOrgData(updated);
                  setMemberEmail('');
                } catch (err) {
                  setError(err?.response?.data?.detail || 'Unable to add member.');
                }
              }}
              className="eco-btn-secondary py-2 px-3 text-xs"
            >
              Add Member
            </button>
          </div>
        </div>
      )}
    </form>
  );
}

export function ThresholdSettingsPage({ onAuthError }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [value, setValue] = useState('');
  const [period, setPeriod] = useState('');
  const [explanation, setExplanation] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchOrganizationThreshold();
      setData(res);
      setValue(res.monthly_threshold_kg_co2e ? String(res.monthly_threshold_kg_co2e) : '');
      setExplanation(res.explanation || '');
    } catch (err) {
      if (err?.response?.status === 401 && onAuthError) onAuthError();
      setError(err?.response?.data?.detail || 'Create your Organization Profile first to configure thresholds.');
    } finally {
      setLoading(false);
    }
  }, [onAuthError]);

  useEffect(() => { load(); }, [load]);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      const res = await updateOrganizationThreshold({
        monthly_threshold_kg_co2e: value.trim() ? Number(value) : null,
        reporting_period: period.trim() || null,
        explanation: explanation.trim(),
      });
      setData(res);
      setSuccess('Threshold configuration saved to history.');
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to update threshold.');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <div className="eco-card p-10 text-center"><Loader2 size={24} className="animate-spin mx-auto text-eco-600" /></div>;

  return (
    <div className="space-y-6 max-w-3xl">
      <form onSubmit={handleSave} className="eco-card p-6 space-y-4">
        <h2 className="text-xl font-extrabold text-forest-900">Monthly CO₂e Threshold Settings</h2>
        <p className="text-xs text-slate-500">
          Classification rule: Emissions &lt; threshold → <strong>LOW</strong> · Emissions == threshold → <strong>AT THRESHOLD</strong> · Emissions &gt; threshold → <strong>HIGH</strong>.
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="th-value" className="block text-xs font-semibold mb-1">Monthly Threshold (kg CO₂e)</label>
            <input id="th-value" type="number" min="1" step="any" className="eco-input" value={value} onChange={(e) => setValue(e.target.value)} placeholder="e.g. 5000" />
          </div>
          <div>
            <label htmlFor="th-period" className="block text-xs font-semibold mb-1">Specific Month <span className="text-slate-400 font-normal">(optional override)</span></label>
            <input id="th-period" type="month" className="eco-input" value={period} onChange={(e) => setPeriod(e.target.value)} />
          </div>
        </div>

        <div>
          <label htmlFor="th-exp" className="block text-xs font-semibold mb-1">Explanation / Basis</label>
          <textarea id="th-exp" rows={2} className="eco-input" value={explanation} onChange={(e) => setExplanation(e.target.value)} placeholder="e.g. Based on FY2025 sustainability reduction target" />
        </div>

        {error && <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">{error}</div>}
        {success && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-700">{success}</div>}

        <button type="submit" disabled={saving} className="eco-btn-primary">
          {saving ? 'Saving...' : 'Save Threshold Configuration'}
        </button>
      </form>

      {data?.history?.length > 0 && (
        <div className="eco-card p-6">
          <h3 className="font-bold text-sm text-slate-900 mb-3">Threshold History</h3>
          <div className="space-y-2">
            {data.history.map((h) => (
              <div key={h.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-eco-50/50 border border-eco-100 p-3 text-xs">
                <span className="font-bold text-forest-900">{fmt(h.monthly_threshold_kg_co2e, 'kg CO₂e')}</span>
                <span className="text-slate-600">{h.reporting_period || 'Default'}</span>
                <span className="text-slate-500">{h.explanation || '—'}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
