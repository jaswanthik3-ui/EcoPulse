import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  BarChart3,
  Bell,
  BookOpen,
  Building2,
  Calculator,
  Car,
  CheckCircle2,
  Droplets,
  FileSpreadsheet,
  FileText,
  Gauge,
  Home,
  LayoutDashboard,
  Leaf,
  Loader2,
  MessageSquare,
  Pencil,
  Plus,
  Settings,
  Sparkles,
  Target,
  Trash2,
  TrendingUp,
  Trophy,
  Upload,
  Zap,
} from 'lucide-react';
import {
  calculateCarbonFootprint,
  createUsageRecord,
  deleteUsageRecord,
  fetchGoals,
  fetchHealthStatus,
  fetchNotifications,
  fetchSharedEmissionsHistory,
  fetchUsageHistory,
  updateUsageRecord,
} from './api/client.js';
import { AuthProvider, useAuth } from './context/AuthContext.jsx';
import AuthPage from './pages/AuthPage.jsx';
import Sidebar from './components/ui/Sidebar.jsx';
import TopNavbar from './components/ui/TopNavbar.jsx';
import DashboardOverview from './components/DashboardOverview.jsx';
import DatasetImportPage from './components/DatasetImportPage.jsx';
import PredictionsPage from './components/PredictionsPage.jsx';
import RecommendationsSection from './components/RecommendationsSection.jsx';
import GoalsSection from './components/GoalsSection.jsx';
import AnalyticsSection from './components/AnalyticsSection.jsx';
import ReportsSection from './components/ReportsSection.jsx';
import ChatSection from './components/ChatSection.jsx';
import ChallengesPage from './components/ChallengesPage.jsx';
import KnowledgeHubPage from './components/KnowledgeHubPage.jsx';
import NotificationsPage from './components/NotificationsPage.jsx';
import SettingsPage from './components/SettingsPage.jsx';
import DocumentUploadCenter from './components/DocumentUploadCenter.jsx';
import IndividualReportPage from './components/IndividualReportPage.jsx';
import {
  OrganizationDashboard,
  OrganizationProfilePage,
  ThresholdSettingsPage,
} from './components/OrganizationPages.jsx';
import {
  HouseholdDashboard,
  HouseholdProfilePage,
} from './components/HouseholdPages.jsx';
import { KPIStatCard } from './components/ui/Primitives.jsx';

const getTodayDate = () => {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

const EMPTY_SUMMARY = {
  total_electricity: 0,
  total_water: 0,
  total_fuel: 0,
  total_plastic_kg: 0,
  total_food_waste_kg: 0,
  total_emissions: 0,
  unit: 'kg CO2e',
};

const EMPTY_GOALS_SUMMARY = {
  total_goals: 0,
  active_goals: 0,
  completed_goals: 0,
  overdue_goals: 0,
  overall_completion_percentage: 0,
};

const HOUSEHOLD_GROUPS = [
  {
    label: 'Overview',
    items: [{ name: 'Dashboard', icon: LayoutDashboard }],
  },
  {
    label: 'Consumption',
    items: [
      { name: 'Upload Utility Bill', icon: Upload },
      { name: 'My Consumption', icon: Droplets },
      { name: 'Dataset Import', icon: FileSpreadsheet },
    ],
  },
  {
    label: 'Analytics',
    items: [
      { name: 'Carbon Footprint', icon: Calculator },
      { name: 'Historical Analytics', icon: BarChart3 },
      { name: 'AI Predictions', icon: TrendingUp },
    ],
  },
  {
    label: 'AI & Sustainability',
    items: [
      { name: 'AI Sustainability Assistant', icon: MessageSquare },
      { name: 'Action Plans', icon: Sparkles },
      { name: 'Knowledge Hub', icon: BookOpen },
    ],
  },
  {
    label: 'Engagement',
    items: [
      { name: 'Goals & Tracking', icon: Target },
      { name: 'Challenges & Rewards', icon: Trophy },
      { name: 'Notifications', icon: Bell },
    ],
  },
  {
    label: 'Account',
    items: [
      { name: 'Household Profile', icon: Home },
      { name: 'Reports', icon: FileText },
      { name: 'Settings', icon: Settings },
    ],
  },
];

const ORGANIZATION_GROUPS = [
  {
    label: 'Overview',
    items: [{ name: 'Dashboard', icon: LayoutDashboard }],
  },
  {
    label: 'Consumption',
    items: [
      { name: 'Monthly Reports', icon: Upload },
      { name: 'Consumption History', icon: Droplets },
    ],
  },
  {
    label: 'Analytics',
    items: [
      { name: 'Carbon Emissions', icon: Calculator },
      { name: 'Analytics', icon: BarChart3 },
      { name: 'AI Predictions', icon: TrendingUp },
    ],
  },
  {
    label: 'AI & Sustainability',
    items: [
      { name: 'AI Recommendations', icon: Sparkles },
      { name: 'AI Sustainability Assistant', icon: MessageSquare },
    ],
  },
  {
    label: 'Engagement',
    items: [
      { name: 'Goals & Tracking', icon: Target },
    ],
  },
  {
    label: 'Account',
    items: [
      { name: 'Organization Profile', icon: Building2 },
      { name: 'Settings', icon: Settings },
    ],
  },
];

const HOUSEHOLD_NAVIGATION = HOUSEHOLD_GROUPS.flatMap((g) => g.items);
const ORGANIZATION_NAVIGATION = ORGANIZATION_GROUPS.flatMap((g) => g.items);

const formatApiError = (error, fallbackMessage) => {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((item) => item?.msg || 'Invalid input').join('; ');
  }
  return fallbackMessage || 'Request failed. Please check that the backend is running.';
};

const roundNumber = (value) => Number(Number(value || 0).toFixed(3));
const formatMetric = (value) => roundNumber(value).toLocaleString(undefined, { maximumFractionDigits: 3 });
const formatEmission = (value) => Number(value ?? 0).toFixed(3);
const getEmissionShare = (value, total) => (!total || total <= 0 ? 0 : Math.round((Number(value || 0) / Number(total)) * 100));

function DashboardApp() {
  const { user, workspaces, switchWorkspace, authLoading, logout } = useAuth();
  const [health, setHealth] = useState('loading');
  const [menuOpen, setMenuOpen] = useState(false);
  const [activeTab, setActiveTab] = useState('Dashboard');
  const [selectedDocumentId, setSelectedDocumentId] = useState(null);
  const [monthlyReportsTab, setMonthlyReportsTab] = useState('upload'); // 'upload' | 'advanced_csv'
  const [showOrgDailyLog, setShowOrgDailyLog] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);

  const [usage, setUsage] = useState({
    electricity: '',
    water: '',
    fuel: '',
    fuel_type: 'petrol',
    plastic_kg: '',
    food_waste_kg: '',
    notes: '',
    date: getTodayDate(),
  });
  const [entries, setEntries] = useState([]);
  const [monthlyReports, setMonthlyReports] = useState([]);
  const [usageSummary, setUsageSummary] = useState(EMPTY_SUMMARY);
  const [goalsSummary, setGoalsSummary] = useState(EMPTY_GOALS_SUMMARY);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState('');
  const [savingUsage, setSavingUsage] = useState(false);
  const [usageError, setUsageError] = useState('');
  const [usageSuccess, setUsageSuccess] = useState('');
  const [trackingFilter, setTrackingFilter] = useState({ start_date: '', end_date: '' });
  const [editingEntryId, setEditingEntryId] = useState(null);
  const [editEntryForm, setEditEntryForm] = useState(null);
  const [deletingEntryId, setDeletingEntryId] = useState(null);

  const [carbonForm, setCarbonForm] = useState({
    electricity: '',
    water: '',
    fuel: '',
    fuel_type: 'petrol',
  });
  const [carbonResult, setCarbonResult] = useState(null);
  const [carbonLoading, setCarbonLoading] = useState(false);
  const [carbonError, setCarbonError] = useState('');
  const [pendingGoalDraft, setPendingGoalDraft] = useState(null);

  const loadUsageHistory = useCallback(
    async (params = {}) => {
      setHistoryLoading(true);
      setHistoryError('');
      try {
        const [data, goalsRes, notifRes, reportsRes] = await Promise.all([
          fetchUsageHistory(params),
          fetchGoals().catch(() => null),
          fetchNotifications().catch(() => null),
          fetchSharedEmissionsHistory('monthly').catch(() => null),
        ]);
        setEntries(Array.isArray(data?.records) ? data.records : []);
        setUsageSummary(data?.summary || EMPTY_SUMMARY);
        if (goalsRes?.summary) setGoalsSummary(goalsRes.summary);
        if (typeof notifRes?.unread_count === 'number') setUnreadCount(notifRes.unread_count);
        const calcs = Array.isArray(reportsRes?.history)
          ? reportsRes.history.filter((c) => c.source_type !== 'dataset_import')
          : [];
        setMonthlyReports(calcs);
      } catch (error) {
        if (error?.response?.status === 401) {
          logout();
          return;
        }
        setHistoryError(formatApiError(error, 'Unable to load saved usage history from the database.'));
      } finally {
        setHistoryLoading(false);
      }
    },
    [logout]
  );

  useEffect(() => {
    fetchHealthStatus()
      .then(() => setHealth('ok'))
      .catch(() => setHealth('error'));
  }, []);

  useEffect(() => {
    if (!user) {
      setEntries([]);
      setMonthlyReports([]);
      setUsageSummary(EMPTY_SUMMARY);
      setGoalsSummary(EMPTY_GOALS_SUMMARY);
      setUnreadCount(0);
      setHistoryLoading(false);
      setHistoryError('');
      setUsageError('');
      setUsageSuccess('');
      setCarbonResult(null);
      setCarbonError('');
      setPendingGoalDraft(null);
      return;
    }
    loadUsageHistory();
  }, [user, loadUsageHistory]);

  const handleUsageChange = (e) => {
    const { name, value } = e.target;
    setUsage((prev) => ({ ...prev, [name]: value }));
    if (usageError) setUsageError('');
    if (usageSuccess) setUsageSuccess('');
  };

  const addEntry = async (e) => {
    e.preventDefault();
    const rawE = String(usage.electricity).trim();
    const rawW = String(usage.water).trim();
    const rawF = String(usage.fuel).trim();
    const rawP = String(usage.plastic_kg || '').trim();
    const rawFW = String(usage.food_waste_kg || '').trim();

    if (!rawE && !rawW && !rawF && !rawP && !rawFW) {
      setUsageError('Please enter at least one usage value.');
      setUsageSuccess('');
      return;
    }

    const electricity = rawE === '' ? 0 : Number(rawE);
    const water = rawW === '' ? 0 : Number(rawW);
    const fuel = rawF === '' ? 0 : Number(rawF);
    const plastic_kg = rawP === '' ? 0 : Number(rawP);
    const food_waste_kg = rawFW === '' ? 0 : Number(rawFW);

    if (
      [electricity, water, fuel, plastic_kg, food_waste_kg].some(
        (v) => !Number.isFinite(v) || v < 0
      )
    ) {
      setUsageError('Usage values must be valid non-negative numbers.');
      setUsageSuccess('');
      return;
    }

    setUsageError('');
    setUsageSuccess('');
    setSavingUsage(true);

    try {
      const payload = {
        electricity,
        water,
        fuel,
        fuel_type: usage.fuel_type,
        date: usage.date || getTodayDate(),
      };
      if (plastic_kg > 0) payload.plastic_kg = plastic_kg;
      if (food_waste_kg > 0) payload.food_waste_kg = food_waste_kg;
      if (String(usage.notes || '').trim()) payload.notes = String(usage.notes).trim();

      const saved = await createUsageRecord(payload);
      setEntries((prev) => [saved, ...prev]);
      setUsageSummary((prev) => ({
        total_electricity: roundNumber(Number(prev.total_electricity || 0) + Number(saved.electricity || 0)),
        total_water: roundNumber(Number(prev.total_water || 0) + Number(saved.water || 0)),
        total_fuel: roundNumber(Number(prev.total_fuel || 0) + Number(saved.fuel || 0)),
        total_plastic_kg: roundNumber(Number(prev.total_plastic_kg || 0) + Number(saved.plastic_kg || 0)),
        total_food_waste_kg: roundNumber(Number(prev.total_food_waste_kg || 0) + Number(saved.food_waste_kg || 0)),
        total_emissions: roundNumber(Number(prev.total_emissions || 0) + Number(saved.emissions?.total_emissions || 0)),
        unit: saved.emissions?.unit || 'kg CO2e',
      }));
      setUsage({
        electricity: '',
        water: '',
        fuel: '',
        fuel_type: usage.fuel_type,
        plastic_kg: '',
        food_waste_kg: '',
        notes: '',
        date: getTodayDate(),
      });
      setUsageSuccess('Daily usage and carbon emissions saved.');
    } catch (error) {
      if (error?.response?.status === 401) {
        logout();
        return;
      }
      setUsageError(formatApiError(error, 'Unable to save daily usage. Check that the backend and database are running.'));
    } finally {
      setSavingUsage(false);
    }
  };

  const handleStartEditEntry = (entry) => {
    setEditingEntryId(entry.id);
    setEditEntryForm({
      date: entry.date,
      electricity: String(entry.electricity ?? 0),
      water: String(entry.water ?? 0),
      fuel: String(entry.fuel ?? 0),
      fuel_type: entry.fuel_type || 'petrol',
      plastic_kg: String(entry.plastic_kg ?? 0),
      food_waste_kg: String(entry.food_waste_kg ?? 0),
      notes: entry.notes || '',
    });
  };

  const handleSaveEditEntry = async (e) => {
    e.preventDefault();
    if (!editingEntryId || !editEntryForm) return;
    try {
      await updateUsageRecord(editingEntryId, {
        date: editEntryForm.date,
        electricity: Number(editEntryForm.electricity || 0),
        water: Number(editEntryForm.water || 0),
        fuel: Number(editEntryForm.fuel || 0),
        fuel_type: editEntryForm.fuel_type,
        plastic_kg: Number(editEntryForm.plastic_kg || 0),
        food_waste_kg: Number(editEntryForm.food_waste_kg || 0),
        notes: editEntryForm.notes,
      });
      setEditingEntryId(null);
      setEditEntryForm(null);
      await loadUsageHistory();
    } catch (error) {
      if (error?.response?.status === 401) {
        logout();
        return;
      }
      setHistoryError(formatApiError(error, 'Unable to update usage record.'));
    }
  };

  const handleDeleteEntry = async (recordId) => {
    try {
      await deleteUsageRecord(recordId);
      setDeletingEntryId(null);
      await loadUsageHistory();
    } catch (error) {
      if (error?.response?.status === 401) {
        logout();
        return;
      }
      setHistoryError(formatApiError(error, 'Unable to delete usage record.'));
    }
  };

  const handleCarbonChange = (e) => {
    const { name, value } = e.target;
    setCarbonForm((prev) => ({ ...prev, [name]: value }));
    if (carbonError) setCarbonError('');
  };

  const handleCalculateCarbon = async (e) => {
    e.preventDefault();
    const rawE = carbonForm.electricity.trim();
    const rawW = carbonForm.water.trim();
    const rawF = carbonForm.fuel.trim();
    if (!rawE && !rawW && !rawF) {
      setCarbonError('Please enter at least one usage value to calculate emissions.');
      return;
    }
    const electricity = rawE === '' ? 0 : Number(rawE);
    const water = rawW === '' ? 0 : Number(rawW);
    const fuel = rawF === '' ? 0 : Number(rawF);
    if ([electricity, water, fuel].some((v) => !Number.isFinite(v) || v < 0)) {
      setCarbonError('Usage values must be valid non-negative numbers.');
      return;
    }

    setCarbonError('');
    setCarbonLoading(true);
    try {
      const result = await calculateCarbonFootprint({
        electricity,
        water,
        fuel,
        fuel_type: carbonForm.fuel_type,
      });
      setCarbonResult({ ...result, fuel_type: carbonForm.fuel_type });
    } catch (error) {
      setCarbonResult(null);
      setCarbonError(formatApiError(error, 'Unable to calculate carbon footprint.'));
    } finally {
      setCarbonLoading(false);
    }
  };

  if (authLoading) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center text-slate-600">
        <Loader2 size={32} className="animate-spin text-eco-600 mb-3" />
        <p className="text-sm font-medium">Loading your EcoPulse workspace...</p>
      </div>
    );
  }

  if (!user) {
    return <AuthPage health={health} />;
  }

  const isOrganization = user?.account_type === 'organization';
  const activeGroups = isOrganization ? ORGANIZATION_GROUPS : HOUSEHOLD_GROUPS;
  const activeNavigation = isOrganization ? ORGANIZATION_NAVIGATION : HOUSEHOLD_NAVIGATION;

  const openReportAnalysis = (docId) => {
    setSelectedDocumentId(docId);
    setActiveTab('Individual Report');
  };

  const handleSwitchWorkspace = async (workspaceId) => {
    await switchWorkspace(workspaceId);
    setSelectedDocumentId(null);
    setActiveTab('Dashboard');
    loadUsageHistory();
  };

  return (
    <div className="min-h-screen">
      <Sidebar
        navigation={activeNavigation}
        groups={activeGroups}
        activeTab={activeTab}
        onSelectTab={(tab) => {
          setSelectedDocumentId(null);
          setActiveTab(tab);
        }}
        menuOpen={menuOpen}
        onCloseMobile={() => setMenuOpen(false)}
        unreadCount={unreadCount}
        user={user}
        workspaces={workspaces}
        onSwitchWorkspace={handleSwitchWorkspace}
        onLogout={logout}
      />

      <main className="lg:ml-[264px] p-4 sm:p-6 lg:p-7 min-h-screen">
        <TopNavbar
          navigation={activeNavigation}
          onSelectTab={setActiveTab}
          onOpenMobile={() => setMenuOpen(true)}
          unreadCount={unreadCount}
          user={user}
          health={health}
          onLogout={logout}
          onQuickRecord={() => setActiveTab(isOrganization ? 'Monthly Reports' : 'My Consumption')}
        />

        {health === 'error' && (
          <div className="mb-5 flex items-center gap-2 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
            <AlertCircle size={18} />
            Backend connection unavailable. Check that FastAPI is running.
          </div>
        )}

        {activeTab === 'Individual Report' && selectedDocumentId && (
          <IndividualReportPage
            documentId={selectedDocumentId}
            onBack={() => setActiveTab(isOrganization ? 'Monthly Reports' : 'Upload Utility Bill')}
            onAuthError={logout}
          />
        )}

        {activeTab === 'Dashboard' && (
          isOrganization ? (
            <OrganizationDashboard
              user={user}
              onNavigate={setActiveTab}
              onViewReport={openReportAnalysis}
              onAuthError={logout}
            />
          ) : (
            <HouseholdDashboard
              user={user}
              onNavigate={setActiveTab}
              onViewReport={openReportAnalysis}
              onAuthError={logout}
            />
          )
        )}

        {activeTab === 'Organization Profile' && (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => setActiveTab('Threshold Settings')} className="eco-btn-secondary py-2 px-3.5 text-xs">
                <Gauge size={14} /> Threshold Settings
              </button>
              <button type="button" onClick={() => setActiveTab('Reports')} className="eco-btn-secondary py-2 px-3.5 text-xs">
                <FileText size={14} /> Reports Center (PDF / Excel)
              </button>
            </div>
            <OrganizationProfilePage onSaved={() => setActiveTab('Dashboard')} onAuthError={logout} />
          </div>
        )}

        {activeTab === 'Threshold Settings' && (
          <ThresholdSettingsPage onAuthError={logout} />
        )}

        {(activeTab === 'Monthly Reports' || activeTab === 'Monthly Report Upload') && (
          <div className="space-y-4">
            <div className="inline-flex rounded-xl bg-eco-50 border border-eco-100 p-1">
              <button
                type="button"
                onClick={() => setMonthlyReportsTab('upload')}
                className={`rounded-lg px-4 py-1.5 text-xs font-bold transition ${
                  monthlyReportsTab === 'upload' ? 'bg-white text-eco-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Monthly Reports (CSV / XLSX / XLS / PDF)
              </button>
              <button
                type="button"
                data-testid="tab-advanced-csv-import"
                onClick={() => setMonthlyReportsTab('advanced_csv')}
                className={`rounded-lg px-4 py-1.5 text-xs font-bold transition ${
                  monthlyReportsTab === 'advanced_csv' ? 'bg-white text-eco-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Advanced Import (CSV Mapping &amp; Validation)
              </button>
            </div>

            {monthlyReportsTab === 'upload' ? (
              <DocumentUploadCenter
                mode="organization"
                onConfirmed={() => loadUsageHistory()}
                onViewReport={openReportAnalysis}
                onAuthError={logout}
              />
            ) : (
              <DatasetImportPage
                onAuthError={logout}
                onImported={() => loadUsageHistory()}
              />
            )}
          </div>
        )}

        {activeTab === 'Household Profile' && (
          <HouseholdProfilePage onSaved={() => setActiveTab('Dashboard')} onAuthError={logout} />
        )}

        {activeTab === 'Upload Utility Bill' && (
          <DocumentUploadCenter
            mode="household"
            onConfirmed={() => loadUsageHistory()}
            onViewReport={openReportAnalysis}
            onAuthError={logout}
          />
        )}

        {(activeTab === 'My Consumption' || activeTab === 'Consumption History') && (
          <div className="space-y-6">
            {(monthlyReports.length > 0 || isOrganization) && (
              <div className="eco-card p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="font-bold text-base text-slate-900">
                      Confirmed Monthly Reports &amp; Historical Consumption
                    </h3>
                    <p className="text-xs text-slate-500">
                      Primary verified consumption records shown separately from ad-hoc daily logs.
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-sky-700 bg-sky-50 border border-sky-200 rounded-full px-3 py-0.5">
                      {monthlyReports.length} report(s)
                    </span>
                    {isOrganization && (
                      <button
                        type="button"
                        onClick={() => {
                          setMonthlyReportsTab('upload');
                          setActiveTab('Monthly Reports');
                        }}
                        className="eco-btn-primary py-1.5 px-3 text-xs"
                      >
                        + Upload Report
                      </button>
                    )}
                  </div>
                </div>
                {monthlyReports.length === 0 ? (
                  <p className="text-xs text-slate-400 py-4">
                    No confirmed monthly reports yet. Upload &amp; confirm a report to populate Consumption History.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs text-left">
                      <thead className="border-b border-eco-100 text-slate-500">
                        <tr>
                          <th className="py-2 pr-3">Reporting Period</th>
                          <th className="py-2 px-2">Role</th>
                          <th className="py-2 px-2">Electricity</th>
                          <th className="py-2 px-2">Water</th>
                          <th className="py-2 px-2">Fuel</th>
                          <th className="py-2 px-2 text-right">Total CO₂e</th>
                          <th className="py-2 pl-2 text-right">Analysis</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {monthlyReports.map((rep) => (
                          <tr key={rep.id}>
                            <td className="py-2.5 pr-3 font-semibold text-slate-800 whitespace-nowrap">
                              {rep.reporting_label || rep.reporting_period}
                              <span className="block text-[10px] font-normal text-slate-400">Factor {rep.factor_version}</span>
                            </td>
                            <td className="py-2.5 px-2 text-slate-500">
                              {rep.document_role === 'supporting_document' ? 'Supporting' : 'Primary'}
                            </td>
                            <td className="py-2.5 px-2">{rep.electricity_kwh != null ? `${formatMetric(rep.electricity_kwh)} kWh` : 'Not available'}</td>
                            <td className="py-2.5 px-2">{rep.water_litres != null ? `${formatMetric(rep.water_litres)} L` : 'Not available'}</td>
                            <td className="py-2.5 px-2">{rep.fuel_litres != null ? `${formatMetric(rep.fuel_litres)} L` : 'Not available'}</td>
                            <td className="py-2.5 px-2 text-right font-bold text-forest-900 whitespace-nowrap">
                              {formatEmission(rep.total_emissions_kg)} kg
                            </td>
                            <td className="py-2.5 pl-2 text-right">
                              {rep.document_id && (
                                <button
                                  type="button"
                                  onClick={() => openReportAnalysis(rep.document_id)}
                                  className="rounded-lg bg-eco-50 hover:bg-eco-100 px-2.5 py-1 text-[11px] font-bold text-eco-800"
                                >
                                  View Analysis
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
            )}

            {isOrganization && (
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => setShowOrgDailyLog((prev) => !prev)}
                  className="eco-btn-secondary py-2 px-3.5 text-xs"
                >
                  {showOrgDailyLog ? 'Hide Optional Daily Usage Log' : 'Show Optional Daily Usage Log'}
                </button>
              </div>
            )}

            {(!isOrganization || showOrgDailyLog || entries.length > 0) && (
            <>
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-5">
              <KPIStatCard label="Electricity" value={formatMetric(usageSummary.total_electricity)} unit="kWh" icon={Zap} iconBg="bg-amber-100 text-amber-600" />
              <KPIStatCard label="Water" value={formatMetric(usageSummary.total_water)} unit="Litres" icon={Droplets} iconBg="bg-sky-100 text-sky-600" />
              <KPIStatCard label="Fuel" value={formatMetric(usageSummary.total_fuel)} unit="Litres" icon={Car} iconBg="bg-purple-100 text-purple-600" />
              <KPIStatCard
                label="Plastic & Food Waste"
                value={formatMetric((usageSummary.total_plastic_kg || 0) + (usageSummary.total_food_waste_kg || 0))}
                unit="kg"
                note={`${formatMetric(usageSummary.total_plastic_kg)} kg plastic · ${formatMetric(usageSummary.total_food_waste_kg)} kg food`}
                icon={Leaf}
                iconBg="bg-eco-100 text-eco-700"
              />
            </div>

            <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
              {/* Entry Form */}
              <div className="eco-card p-6">
                <div className="flex items-center justify-between gap-2 mb-5">
                  <div className="flex items-center gap-2">
                    <Plus className="text-eco-600" size={20} />
                    <h3 className="font-bold text-lg text-slate-900">Record Daily Usage</h3>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      if (isOrganization) {
                        setMonthlyReportsTab('advanced_csv');
                        setActiveTab('Monthly Reports');
                      } else {
                        setActiveTab('Dataset Import');
                      }
                    }}
                    className="eco-btn-secondary py-1.5 px-3 text-xs"
                  >
                    Upload CSV
                  </button>
                </div>

                <form onSubmit={addEntry} noValidate className="space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <label htmlFor="usage-electricity" className="block text-xs font-semibold text-slate-700 mb-1">Electricity (kWh)</label>
                      <input id="usage-electricity" type="number" min="0" step="any" name="electricity" value={usage.electricity} onChange={handleUsageChange} placeholder="0" className="eco-input" />
                    </div>
                    <div>
                      <label htmlFor="usage-water" className="block text-xs font-semibold text-slate-700 mb-1">Water (Litres)</label>
                      <input id="usage-water" type="number" min="0" step="any" name="water" value={usage.water} onChange={handleUsageChange} placeholder="0" className="eco-input" />
                    </div>
                    <div>
                      <label htmlFor="usage-fuel" className="block text-xs font-semibold text-slate-700 mb-1">Fuel (Litres)</label>
                      <input id="usage-fuel" type="number" min="0" step="any" name="fuel" value={usage.fuel} onChange={handleUsageChange} placeholder="0" className="eco-input" />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label htmlFor="usage-fuel-type" className="block text-xs font-semibold text-slate-700 mb-1">Fuel Type</label>
                      <select id="usage-fuel-type" name="fuel_type" value={usage.fuel_type} onChange={handleUsageChange} className="eco-input">
                        <option value="petrol">Petrol</option>
                        <option value="diesel">Diesel</option>
                      </select>
                    </div>
                    <div>
                      <label htmlFor="usage-date" className="block text-xs font-semibold text-slate-700 mb-1">Date</label>
                      <input id="usage-date" type="date" name="date" value={usage.date} onChange={handleUsageChange} className="eco-input" />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label htmlFor="usage-plastic" className="block text-xs font-semibold text-slate-700 mb-1">Plastic Waste (kg) <span className="font-normal text-slate-400">optional</span></label>
                      <input id="usage-plastic" type="number" min="0" step="any" name="plastic_kg" value={usage.plastic_kg} onChange={handleUsageChange} placeholder="0.0" className="eco-input" />
                    </div>
                    <div>
                      <label htmlFor="usage-food-waste" className="block text-xs font-semibold text-slate-700 mb-1">Food Waste (kg) <span className="font-normal text-slate-400">optional</span></label>
                      <input id="usage-food-waste" type="number" min="0" step="any" name="food_waste_kg" value={usage.food_waste_kg} onChange={handleUsageChange} placeholder="0.0" className="eco-input" />
                    </div>
                  </div>

                  <div>
                    <label htmlFor="usage-notes" className="block text-xs font-semibold text-slate-700 mb-1">Notes <span className="font-normal text-slate-400">optional</span></label>
                    <input id="usage-notes" type="text" maxLength={500} name="notes" value={usage.notes} onChange={handleUsageChange} placeholder="e.g. Carpooled to campus, cold laundry" className="eco-input" />
                  </div>

                  {usageError && (
                    <div role="alert" data-testid="usage-error" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
                      <AlertCircle size={16} className="shrink-0" />
                      <span>{usageError}</span>
                    </div>
                  )}

                  {usageSuccess && (
                    <div role="status" className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-700">
                      <CheckCircle2 size={16} className="shrink-0" />
                      <span>{usageSuccess}</span>
                    </div>
                  )}

                  <button type="submit" disabled={savingUsage} className="eco-btn-primary w-full py-3">
                    {savingUsage ? <><Loader2 size={16} className="animate-spin" /> Saving...</> : 'Save Daily Usage'}
                  </button>
                </form>
              </div>

              {/* Recent Activity */}
              <div className="eco-card p-6">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="font-bold text-lg text-slate-900">Recent Activity</h3>
                  <span className="text-xs text-slate-400">{entries.length} records</span>
                </div>
                {historyLoading ? (
                  <div className="py-12 text-center"><Loader2 size={26} className="mx-auto animate-spin text-eco-600" /></div>
                ) : historyError ? (
                  <div className="rounded-xl bg-amber-50 border border-amber-200 p-4 text-xs text-amber-800">{historyError}</div>
                ) : entries.length === 0 ? (
                  <p className="text-sm text-slate-400 py-10 text-center">No usage recorded yet.</p>
                ) : (
                  <div className="space-y-3 max-h-[27rem] overflow-y-auto pr-1" data-testid="recent-activity-list">
                    {entries.map((entry) => (
                      <div key={entry.id} className="rounded-2xl bg-eco-50/50 border border-eco-100 p-4">
                        <div className="flex items-center justify-between mb-2">
                          <span className="text-xs font-bold text-slate-600">{entry.date}</span>
                          <span className="rounded-full bg-eco-100 px-2.5 py-0.5 text-xs font-bold text-eco-800">
                            {formatEmission(entry.emissions?.total_emissions)} kg CO₂e
                          </span>
                        </div>
                        <div className="grid grid-cols-3 gap-2 text-xs text-slate-700">
                          <p>Elec: {formatMetric(entry.electricity)} kWh</p>
                          <p>Water: {formatMetric(entry.water)} L</p>
                          <p>Fuel: {formatMetric(entry.fuel)} L</p>
                        </div>
                        <div className="flex items-center justify-between mt-2 pt-2 border-t border-eco-100/80 text-[11px] text-slate-500">
                          <span>Plastic: {formatMetric(entry.plastic_kg)} kg · Food: {formatMetric(entry.food_waste_kg)} kg</span>
                          <span className="inline-flex gap-2">
                            <button type="button" onClick={() => handleStartEditEntry(entry)} className="hover:text-eco-700" aria-label={`Edit ${entry.date}`}><Pencil size={13} /></button>
                            {deletingEntryId === entry.id ? (
                              <button type="button" onClick={() => handleDeleteEntry(entry.id)} className="font-bold text-red-600">Confirm</button>
                            ) : (
                              <button type="button" onClick={() => setDeletingEntryId(entry.id)} className="hover:text-red-600" aria-label={`Delete ${entry.date}`}><Trash2 size={13} /></button>
                            )}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {editingEntryId && editEntryForm && (
              <form onSubmit={handleSaveEditEntry} className="eco-card border-eco-300 p-5 space-y-3">
                <h4 className="font-bold text-sm text-eco-900">Edit Usage Record</h4>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                  <input type="date" className="eco-input py-2" value={editEntryForm.date} onChange={(e) => setEditEntryForm((p) => ({ ...p, date: e.target.value }))} />
                  <input type="number" min="0" step="any" className="eco-input py-2" value={editEntryForm.electricity} onChange={(e) => setEditEntryForm((p) => ({ ...p, electricity: e.target.value }))} placeholder="kWh" />
                  <input type="number" min="0" step="any" className="eco-input py-2" value={editEntryForm.water} onChange={(e) => setEditEntryForm((p) => ({ ...p, water: e.target.value }))} placeholder="Water L" />
                  <input type="number" min="0" step="any" className="eco-input py-2" value={editEntryForm.fuel} onChange={(e) => setEditEntryForm((p) => ({ ...p, fuel: e.target.value }))} placeholder="Fuel L" />
                </div>
                <div className="flex justify-end gap-2">
                  <button type="button" onClick={() => { setEditingEntryId(null); setEditEntryForm(null); }} className="eco-btn-secondary py-1.5 px-3 text-xs">Cancel</button>
                  <button type="submit" className="eco-btn-primary py-1.5 px-4 text-xs">Save Changes</button>
                </div>
              </form>
            )}
            </>
            )}
          </div>
        )}

        {activeTab === 'Dataset Import' && (
          <DatasetImportPage onAuthError={logout} onImported={() => loadUsageHistory()} />
        )}

        {(activeTab === 'Carbon Footprint' || activeTab === 'Carbon Emissions') && (
          <div className="space-y-4">
            <div className="eco-card bg-eco-50/50 border-eco-100 px-4 py-3 text-xs text-slate-700">
              <strong>Quick Ad-Hoc Estimator:</strong> Test hypothetical resource values deterministically without modifying saved monthly reports or dashboard totals. Use <strong>Monthly Reports</strong> or <strong>Upload Utility Bill</strong> for official persisted calculations.
            </div>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="eco-card p-6">
              <div className="flex items-center gap-2 mb-1">
                <Calculator className="text-eco-600" size={20} />
                <h3 className="font-bold text-lg text-slate-900">Carbon Footprint Calculator</h3>
              </div>
              <p className="text-xs text-slate-500 mb-5">
                Deterministic Python calculations using configured emission factors (Electricity: 0.716 kg/kWh, Petrol: 2.31 kg/L, Diesel: 2.68 kg/L, Water: 0.0003 kg/L).
              </p>

              <form onSubmit={handleCalculateCarbon} noValidate className="space-y-4">
                <div>
                  <label htmlFor="carbon-electricity" className="block text-xs font-semibold mb-1.5">Electricity (kWh)</label>
                  <input id="carbon-electricity" type="number" min="0" step="any" name="electricity" value={carbonForm.electricity} onChange={handleCarbonChange} placeholder="e.g. 12" className="eco-input" />
                </div>
                <div>
                  <label htmlFor="carbon-water" className="block text-xs font-semibold mb-1.5">Water (Litres)</label>
                  <input id="carbon-water" type="number" min="0" step="any" name="water" value={carbonForm.water} onChange={handleCarbonChange} placeholder="e.g. 150" className="eco-input" />
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="carbon-fuel" className="block text-xs font-semibold mb-1.5">Fuel (Litres)</label>
                    <input id="carbon-fuel" type="number" min="0" step="any" name="fuel" value={carbonForm.fuel} onChange={handleCarbonChange} placeholder="e.g. 2.5" className="eco-input" />
                  </div>
                  <div>
                    <label htmlFor="carbon-fuel-type" className="block text-xs font-semibold mb-1.5">Fuel Type</label>
                    <select id="carbon-fuel-type" name="fuel_type" value={carbonForm.fuel_type} onChange={handleCarbonChange} className="eco-input">
                      <option value="petrol">Petrol</option>
                      <option value="diesel">Diesel</option>
                    </select>
                  </div>
                </div>

                {carbonError && (
                  <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
                    <AlertCircle size={16} className="shrink-0" />
                    <span>{carbonError}</span>
                  </div>
                )}

                <button type="submit" disabled={carbonLoading} className="eco-btn-primary w-full py-3">
                  {carbonLoading ? <><Loader2 size={16} className="animate-spin" /> Calculating...</> : <><Calculator size={16} /> Calculate Carbon Footprint</>}
                </button>
              </form>
            </div>

            <div className="eco-card p-6 flex flex-col">
              <h3 className="font-bold text-lg text-slate-900 mb-4">Emissions Breakdown</h3>
              {carbonLoading ? (
                <div className="flex-1 flex items-center justify-center py-10"><Loader2 size={28} className="animate-spin text-eco-600" /></div>
              ) : !carbonResult ? (
                <div className="flex-1 flex flex-col items-center justify-center text-center py-10 text-slate-400">
                  <Leaf size={36} className="mb-3 text-eco-200" />
                  <p className="text-sm">Enter usage values to view exact CO₂e breakdown.</p>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="rounded-2xl bg-eco-50 border border-eco-100 p-5">
                    <p className="text-xs font-bold uppercase text-eco-700">Total Emissions</p>
                    <p className="text-3xl font-extrabold text-forest-900 mt-1" data-testid="total-emissions">
                      {formatEmission(carbonResult.total_emissions)} <span className="text-sm font-medium text-eco-700">{carbonResult.unit}</span>
                    </p>
                    {carbonResult.total_emissions > 0 && (
                      <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-eco-100 flex">
                        <div className="bg-amber-400 h-full" style={{ width: `${getEmissionShare(carbonResult.electricity_emissions, carbonResult.total_emissions)}%` }} />
                        <div className="bg-sky-400 h-full" style={{ width: `${getEmissionShare(carbonResult.water_emissions, carbonResult.total_emissions)}%` }} />
                        <div className="bg-purple-500 h-full" style={{ width: `${getEmissionShare(carbonResult.fuel_emissions, carbonResult.total_emissions)}%` }} />
                      </div>
                    )}
                  </div>

                  {[
                    { key: 'elec', label: 'Electricity Emissions', val: carbonResult.electricity_emissions, icon: Zap, color: 'bg-amber-100 text-amber-600', testId: 'electricity-emissions' },
                    { key: 'water', label: 'Water Emissions', val: carbonResult.water_emissions, icon: Droplets, color: 'bg-sky-100 text-sky-600', testId: 'water-emissions' },
                    { key: 'fuel', label: `Fuel Emissions (${carbonResult.fuel_type === 'diesel' ? 'Diesel' : 'Petrol'})`, val: carbonResult.fuel_emissions, icon: Car, color: 'bg-purple-100 text-purple-600', testId: 'fuel-emissions' },
                  ].map((row) => (
                    <div key={row.key} className="flex items-center justify-between rounded-xl bg-slate-50 border border-slate-100 p-4">
                      <div className="flex items-center gap-3">
                        <div className={`p-2 rounded-xl ${row.color}`}><row.icon size={17} /></div>
                        <div>
                          <p className="text-sm font-semibold text-slate-800">{row.label}</p>
                          <p className="text-xs text-slate-500">{getEmissionShare(row.val, carbonResult.total_emissions)}% of total</p>
                        </div>
                      </div>
                      <p className="text-sm font-bold text-slate-900" data-testid={row.testId}>
                        {formatEmission(row.val)} {carbonResult.unit}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
            </div>
          </div>
        )}

        {(activeTab === 'Historical Analytics' || activeTab === 'Analytics') && <AnalyticsSection onAuthError={logout} />}
        {activeTab === 'AI Predictions' && <PredictionsPage onAuthError={logout} />}
        {activeTab === 'AI Sustainability Assistant' && <ChatSection onAuthError={logout} />}
        {(activeTab === 'Action Plans' || activeTab === 'AI Recommendations') && (
          <RecommendationsSection
            onAuthError={logout}
            onCreateGoalFromRecommendation={(draft) => {
              setPendingGoalDraft(draft);
              setActiveTab('Goals & Tracking');
            }}
          />
        )}
        {activeTab === 'Goals & Tracking' && (
          <GoalsSection
            onAuthError={logout}
            initialDraft={pendingGoalDraft}
            onDraftConsumed={() => setPendingGoalDraft(null)}
          />
        )}
        {activeTab === 'Challenges & Rewards' && <ChallengesPage onAuthError={logout} />}
        {activeTab === 'Knowledge Hub' && <KnowledgeHubPage onAuthError={logout} />}
        {activeTab === 'Reports' && <ReportsSection onAuthError={logout} />}
        {activeTab === 'Notifications' && (
          <NotificationsPage onAuthError={logout} onUnreadChange={setUnreadCount} />
        )}
        {activeTab === 'Settings' && (
          <SettingsPage onAuthError={logout} onLogout={logout} onNavigate={setActiveTab} />
        )}

        <footer className="text-center text-xs text-slate-500 mt-10 pb-2">
          EcoPulse · Measure. Predict. Act. Sustain.
        </footer>
      </main>
    </div>
  );
}

function App() {
  return (
    <AuthProvider>
      <DashboardApp />
    </AuthProvider>
  );
}

export default App;
