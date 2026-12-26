import { useEffect, useState } from 'react';
import { Building2, CheckCircle2, Download, Home, Loader2, LogOut, Save, Settings as SettingsIcon } from 'lucide-react';
import { exportUsageCsv, fetchUserPreferences, updateUserPreferences } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { ErrorState, LoadingSkeleton } from './ui/Primitives.jsx';

function SettingsPage({ onAuthError, onLogout, onNavigate }) {
  const { user, workspaces, createWorkspace, switchWorkspace } = useAuth();
  const [form, setForm] = useState(null);
  const [newWsType, setNewWsType] = useState(() =>
    user?.account_type === 'organization' ? 'household' : 'organization'
  );
  const [newWsLabel, setNewWsLabel] = useState('');
  const [wsBusy, setWsBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  useEffect(() => {
    fetchUserPreferences()
      .then((res) => setForm(res))
      .catch((err) => {
        if (err?.response?.status === 401) {
          onAuthError?.();
          return;
        }
        setError(err?.response?.data?.detail || 'Unable to load preferences.');
      })
      .finally(() => setLoading(false));
  }, [onAuthError]);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      const updated = await updateUserPreferences({
        name: form.name,
        email_alerts: form.email_alerts,
        anomaly_alerts: form.anomaly_alerts,
        goal_reminders: form.goal_reminders,
        monthly_report_digest: form.monthly_report_digest,
        electricity_unit: form.electricity_unit,
        water_unit: form.water_unit,
        fuel_unit: form.fuel_unit,
        preferred_fuel_type: form.preferred_fuel_type,
        daily_carbon_target: Number(form.daily_carbon_target || 0),
      });
      setForm(updated);
      setSuccess('Preferences saved to MongoDB.');
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setError(err?.response?.data?.detail || 'Unable to save preferences.');
    } finally {
      setSaving(false);
    }
  };

  const handleExportData = async () => {
    try {
      const res = await exportUsageCsv({ range: '90d' });
      const url = window.URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = res.headers?.['x-report-filename'] || 'ecopulse_usage_export.csv';
      a.click();
      window.URL.revokeObjectURL(url);
    } catch {
      setError('Unable to export CSV right now.');
    }
  };

  if (loading) return <LoadingSkeleton label="Loading account settings..." />;
  if (!form) return <ErrorState message={error || 'Unable to load settings.'} />;

  return (
    <div className="space-y-6 max-w-4xl">
      <section className="eco-card p-6">
        <h2 className="text-xl font-extrabold text-slate-900 flex items-center gap-2">
          <SettingsIcon className="text-eco-600" size={22} />
          Settings &amp; Preferences
        </h2>
        <p className="text-sm text-slate-500 mt-1">
          Manage your profile, notification alerts, measurement units, and sustainability targets.
        </p>
      </section>

      <section className="eco-card p-6 space-y-4">
        <div>
          <h3 className="text-sm font-bold text-slate-900">Workspaces (Single Login, Isolated Data)</h3>
          <p className="text-xs text-slate-500 mt-0.5">
            Maintain separate Organization and Household workspaces under one account. Each workspace keeps its own data, reports, and calculations strictly isolated.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {(workspaces || []).map((ws) => (
            <button
              key={ws.id}
              type="button"
              disabled={wsBusy || ws.is_active}
              onClick={async () => {
                setWsBusy(true);
                setError('');
                try {
                  await switchWorkspace(ws.id);
                  setSuccess(`Switched to workspace: ${ws.label}.`);
                } catch {
                  setError('Unable to switch workspace right now.');
                } finally {
                  setWsBusy(false);
                }
              }}
              className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-bold transition ${
                ws.is_active
                  ? 'bg-eco-600 border-eco-600 text-white'
                  : 'bg-white border-eco-200 text-eco-800 hover:bg-eco-50'
              }`}
            >
              {ws.account_type === 'organization' ? <Building2 size={14} /> : <Home size={14} />}
              {ws.label} ({ws.account_type}) {ws.is_active ? '· Active' : ''}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
          <select
            className="eco-input py-2 text-xs w-44"
            value={newWsType}
            onChange={(e) => setNewWsType(e.target.value)}
          >
            <option value="organization">Organization Workspace</option>
            <option value="household">Household Workspace</option>
          </select>
          <input
            className="eco-input py-2 text-xs flex-1 min-w-[180px]"
            placeholder="Workspace name (e.g. Home Bills or Main Campus)"
            value={newWsLabel}
            onChange={(e) => setNewWsLabel(e.target.value)}
          />
          <button
            type="button"
            disabled={wsBusy || newWsLabel.trim().length < 2}
            onClick={async () => {
              setWsBusy(true);
              setError('');
              try {
                await createWorkspace(newWsType, newWsLabel.trim());
                setNewWsLabel('');
                setSuccess('New isolated workspace created. Use the switcher to open it.');
              } catch {
                setError('Unable to create workspace.');
              } finally {
                setWsBusy(false);
              }
            }}
            className="eco-btn-secondary py-2 px-3.5 text-xs"
          >
            + Add Workspace
          </button>
        </div>
      </section>

      {user?.account_type === 'organization' && onNavigate && (
        <section className="eco-card p-5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-bold text-slate-900">Organization Management</h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Quick access to emission thresholds, reports export center, and notification preferences.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => onNavigate('Threshold Settings')} className="eco-btn-secondary py-2 px-3 text-xs">
              Threshold Settings
            </button>
            <button type="button" onClick={() => onNavigate('Reports')} className="eco-btn-secondary py-2 px-3 text-xs">
              Reports Center
            </button>
            <button type="button" onClick={() => onNavigate('Notifications')} className="eco-btn-secondary py-2 px-3 text-xs">
              Notifications History
            </button>
          </div>
        </section>
      )}

      <form onSubmit={handleSave} className="eco-card p-6 space-y-6">
        {/* Profile */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1.5">Full Name</label>
            <input
              className="eco-input"
              value={form.name}
              onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1.5">Email Address</label>
            <input className="eco-input bg-slate-50 text-slate-500" value={form.email} disabled />
          </div>
        </div>

        {/* Sustainability Preferences */}
        <div className="pt-4 border-t border-slate-100 grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1.5">Preferred Fuel Type</label>
            <select
              className="eco-input"
              value={form.preferred_fuel_type}
              onChange={(e) => setForm((p) => ({ ...p, preferred_fuel_type: e.target.value }))}
            >
              <option value="petrol">Petrol</option>
              <option value="diesel">Diesel</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1.5">Daily Carbon Target (kg CO₂e)</label>
            <input
              type="number"
              min="0"
              step="0.5"
              className="eco-input"
              value={form.daily_carbon_target}
              onChange={(e) => setForm((p) => ({ ...p, daily_carbon_target: e.target.value }))}
            />
          </div>
        </div>

        {/* Notification toggles */}
        <div className="pt-4 border-t border-slate-100 space-y-2.5">
          <p className="text-sm font-bold text-slate-900">Notification Preferences</p>
          {[
            { key: 'anomaly_alerts', label: 'Consumption anomaly alerts' },
            { key: 'goal_reminders', label: 'Goal deadline reminders' },
            { key: 'email_alerts', label: 'Email sustainability alerts' },
            { key: 'monthly_report_digest', label: 'Monthly report digest' },
          ].map((item) => (
            <label key={item.key} className="flex items-center gap-3 text-sm text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={Boolean(form[item.key])}
                onChange={(e) => setForm((p) => ({ ...p, [item.key]: e.target.checked }))}
                className="h-4 w-4 rounded border-slate-300 text-eco-600 focus:ring-eco-500"
              />
              {item.label}
            </label>
          ))}
        </div>

        {error && <ErrorState message={error} />}
        {success && (
          <div className="flex items-center gap-2 rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-2.5 text-sm text-emerald-800">
            <CheckCircle2 size={16} /> {success}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={handleExportData} className="eco-btn-secondary text-xs">
              <Download size={14} /> Export Usage CSV
            </button>
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 px-3.5 py-2 text-xs font-semibold text-red-600 hover:bg-red-50 transition"
            >
              <LogOut size={14} /> Sign Out
            </button>
          </div>

          <button type="submit" disabled={saving} className="eco-btn-primary text-sm px-5">
            {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
            {saving ? 'Saving...' : 'Save Settings'}
          </button>
        </div>
      </form>
    </div>
  );
}

export default SettingsPage;
