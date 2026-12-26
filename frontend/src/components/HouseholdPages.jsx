import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  Car,
  CheckCircle2,
  Droplets,
  Home,
  Info,
  Loader2,
  Sparkles,
  Upload,
  Zap,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  fetchHouseholdBills,
  fetchHouseholdEmissions,
  fetchHouseholdProfile,
  fetchLatestRecommendations,
  saveHouseholdProfile,
} from '../api/client.js';
import { KPIStatCard } from './ui/Primitives.jsx';

const fmt = (val, suffix = '') => {
  if (val === null || val === undefined) return 'Not available';
  return `${Number(val).toLocaleString(undefined, { maximumFractionDigits: 2 })}${suffix ? ` ${suffix}` : ''}`;
};

export function HouseholdDashboard({ user, onNavigate, onViewReport, onAuthError }) {
  const [data, setData] = useState(null);
  const [recentBills, setRecentBills] = useState([]);
  const [topRecs, setTopRecs] = useState([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [res, billsRes, recRes] = await Promise.all([
        fetchHouseholdEmissions('monthly'),
        fetchHouseholdBills().catch(() => ({ documents: [] })),
        fetchLatestRecommendations().catch(() => null),
      ]);
      setData(res);
      setRecentBills(Array.isArray(billsRes?.documents) ? billsRes.documents.slice(0, 3) : []);
      const actions = recRes?.top_actions?.length ? recRes.top_actions : recRes?.recommendations || [];
      setTopRecs(actions.slice(0, 3));
    } catch (err) {
      if (err?.response?.status === 401 && onAuthError) onAuthError();
    } finally {
      setLoading(false);
    }
  }, [onAuthError]);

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

  const hh = data?.household_profile;
  const latest = data?.latest;
  const comp = data?.comparison;
  const series = data?.series || [];
  const benchmarkStatus = latest?.benchmark_status || 'Insufficient Benchmark Data';

  return (
    <div className="space-y-5">
      {/* Compact Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-extrabold text-forest-900">
            Hello, {user?.name?.split(' ')[0] || 'there'}!
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            {hh
              ? `${hh.location} · ${hh.members_count} member(s)${hh.house_type ? ` · ${hh.house_type}` : ''}`
              : 'Household Carbon Footprint · Complete your profile or upload a utility bill.'}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => onNavigate('Household Profile')} className="eco-btn-secondary py-2 px-3 text-xs">
            Profile
          </button>
          <button type="button" onClick={() => onNavigate('Upload Utility Bill')} className="eco-btn-primary py-2 px-3.5 text-xs">
            <Upload size={14} /> Upload Bill
          </button>
        </div>
      </div>

      {/* Key KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KPIStatCard
          label="Household Footprint"
          value={latest ? fmt(latest.total_emissions_kg) : 'Not available'}
          unit={latest ? 'kg CO₂e' : ''}
          note={comp?.available ? comp.message : benchmarkStatus}
          icon={Home}
          iconBg="bg-eco-100 text-eco-700"
        />
        <KPIStatCard
          label="Electricity"
          value={latest?.electricity_emissions_kg != null ? fmt(latest.electricity_emissions_kg) : 'Not available'}
          unit={latest?.electricity_emissions_kg != null ? 'kg CO₂e' : ''}
          note={latest?.electricity_kwh != null ? `${fmt(latest.electricity_kwh)} kWh` : 'No reading'}
          icon={Zap}
          iconBg="bg-amber-100 text-amber-600"
        />
        <KPIStatCard
          label="Water"
          value={latest?.water_emissions_kg != null ? fmt(latest.water_emissions_kg) : 'Not available'}
          unit={latest?.water_emissions_kg != null ? 'kg CO₂e' : ''}
          note={latest?.water_litres != null ? `${fmt(latest.water_litres)} L` : 'No reading'}
          icon={Droplets}
          iconBg="bg-sky-100 text-sky-600"
        />
        <KPIStatCard
          label="Fuel"
          value={latest?.fuel_emissions_kg != null ? fmt(latest.fuel_emissions_kg) : 'Not available'}
          unit={latest?.fuel_emissions_kg != null ? 'kg CO₂e' : ''}
          note={latest?.fuel_litres != null ? `${fmt(latest.fuel_litres)} L` : 'Not treated as zero'}
          icon={Car}
          iconBg="bg-purple-100 text-purple-600"
        />
      </div>

      {/* Benchmark Status Bar */}
      <div className="eco-card bg-sky-50/60 border-sky-200 px-4 py-3 flex items-center justify-between gap-3 text-xs text-sky-900">
        <span className="flex items-center gap-2 font-semibold" data-testid="household-benchmark-status">
          <Info size={15} className="text-sky-600 shrink-0" />
          Benchmark Status: <strong>{benchmarkStatus}</strong>
        </span>
        {latest?.normalized_metrics?.per_person_emissions_kg != null && (
          <span className="font-bold text-forest-900 whitespace-nowrap">
            {fmt(latest.normalized_metrics.per_person_emissions_kg, 'kg CO₂e / person')}
          </span>
        )}
      </div>

      {/* Trend Chart */}
      <div className="eco-card p-5">
        <h3 className="font-bold text-sm text-slate-900 mb-3">Monthly Household Emissions Trend</h3>
        {series.length === 0 ? (
          <p className="text-xs text-slate-400 py-8 text-center">Upload &amp; confirm a utility bill to view your monthly trend.</p>
        ) : (
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={series}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2f2e7" />
                <XAxis dataKey="period" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="total_emissions_kg" name="Total kg CO₂e" fill="#1faa59" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Top 3 AI Recommendations + Recent Bills */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="eco-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
              <Sparkles size={15} className="text-eco-600" /> Top 3 AI Recommendations
            </h3>
            <button type="button" onClick={() => onNavigate('Action Plans')} className="text-xs font-bold text-eco-700 hover:underline">
              View All →
            </button>
          </div>
          {topRecs.length === 0 ? (
            <p className="text-xs text-slate-400 py-3">No AI recommendations yet. Open Action Plans to generate tips.</p>
          ) : (
            <div className="space-y-2">
              {topRecs.map((rec, i) => (
                <div key={i} className="rounded-xl bg-eco-50/50 border border-eco-100 p-3 text-xs">
                  <p className="font-bold text-slate-900">{rec.title}</p>
                  <p className="text-[11px] text-slate-600 mt-0.5 line-clamp-2">{rec.expected_benefit || rec.description}</p>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="eco-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-sm text-slate-900">Recent Uploaded Bills</h3>
            <button type="button" onClick={() => onNavigate('Upload Utility Bill')} className="text-xs font-bold text-eco-700 hover:underline">
              View All →
            </button>
          </div>
          {recentBills.length === 0 ? (
            <p className="text-xs text-slate-400 py-3">No utility bills uploaded yet.</p>
          ) : (
            <div className="space-y-2">
              {recentBills.map((d) => (
                <div key={d.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 border border-slate-100 px-3.5 py-2.5 text-xs">
                  <div className="min-w-0">
                    <p className="font-semibold text-slate-800 truncate max-w-[180px]">{d.filename}</p>
                    <p className="text-[11px] text-slate-500">{d.reporting_label || d.reporting_period || 'Period unset'}</p>
                  </div>
                  <div className="flex items-center gap-2.5">
                    <span className="font-bold text-forest-900 whitespace-nowrap">
                      {d.calculation_summary?.total_emissions_kg != null ? `${fmt(d.calculation_summary.total_emissions_kg, 'kg')}` : d.validation_status}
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

export function HouseholdProfilePage({ onSaved, onAuthError }) {
  const [form, setForm] = useState({
    location: '',
    members_count: '3',
    house_type: '',
    house_area_sqm: '',
    reporting_period: '',
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  useEffect(() => {
    fetchHouseholdProfile()
      .then((hh) => {
        setForm({
          location: hh.location || '',
          members_count: String(hh.members_count || 1),
          house_type: hh.house_type || '',
          reporting_period: hh.reporting_period || '',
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
      await saveHouseholdProfile({
        location: form.location.trim(),
        members_count: Number(form.members_count),
        house_type: form.house_type.trim(),
        house_area_sqm: form.house_area_sqm.trim() ? Number(form.house_area_sqm) : null,
        reporting_period: form.reporting_period.trim() || null,
      });
      setSuccess('Household profile saved successfully.');
      if (onSaved) onSaved();
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to save household profile.');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <div className="eco-card p-10 text-center"><Loader2 size={24} className="animate-spin mx-auto text-eco-600" /></div>;

  return (
    <form onSubmit={handleSubmit} className="eco-card p-6 space-y-5 max-w-2xl">
      <div>
        <h2 className="text-xl font-extrabold text-forest-900">Household Profile</h2>
        <p className="text-xs text-slate-500 mt-1">Only minimal details needed for meaningful household carbon tracking and benchmark lookups.</p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <label htmlFor="hh-location" className="block text-xs font-semibold mb-1">Location *</label>
          <input id="hh-location" required className="eco-input" value={form.location} onChange={(e) => setForm((p) => ({ ...p, location: e.target.value }))} placeholder="e.g. Chennai, India" />
        </div>
        <div>
          <label htmlFor="hh-members" className="block text-xs font-semibold mb-1">Household Members *</label>
          <input id="hh-members" type="number" min="1" max="50" required className="eco-input" value={form.members_count} onChange={(e) => setForm((p) => ({ ...p, members_count: e.target.value }))} />
        </div>
        <div>
          <label htmlFor="hh-type" className="block text-xs font-semibold mb-1">House Type <span className="text-slate-400 font-normal">optional</span></label>
          <input id="hh-type" className="eco-input" value={form.house_type} onChange={(e) => setForm((p) => ({ ...p, house_type: e.target.value }))} placeholder="e.g. 2BHK Apartment" />
        </div>
        <div>
          <label htmlFor="hh-area" className="block text-xs font-semibold mb-1">House Area (m²) <span className="text-slate-400 font-normal">optional</span></label>
          <input id="hh-area" type="number" min="1" step="any" className="eco-input" value={form.house_area_sqm} onChange={(e) => setForm((p) => ({ ...p, house_area_sqm: e.target.value }))} placeholder="e.g. 110" />
        </div>
        <div>
          <label htmlFor="hh-period" className="block text-xs font-semibold mb-1">Reporting Month <span className="text-slate-400 font-normal">optional</span></label>
          <input id="hh-period" type="month" className="eco-input" value={form.reporting_period} onChange={(e) => setForm((p) => ({ ...p, reporting_period: e.target.value }))} />
        </div>
      </div>

      {error && <div className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700"><AlertCircle size={15} />{error}</div>}
      {success && <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-700"><CheckCircle2 size={15} />{success}</div>}

      <button type="submit" disabled={saving} className="eco-btn-primary">
        {saving ? <><Loader2 size={15} className="animate-spin" /> Saving...</> : 'Save Household Profile'}
      </button>
    </form>
  );
}
