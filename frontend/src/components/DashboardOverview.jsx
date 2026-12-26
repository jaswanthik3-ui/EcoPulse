import { useEffect, useState } from 'react';
import {
  ArrowRight,
  BarChart3,
  Bell,
  Droplets,
  Leaf,
  ShieldCheck,
  Sliders,
  Sparkles,
  Target,
  TrendingUp,
  Trophy,
  Zap,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  fetchAnalytics,
  fetchLatestRecommendations,
  fetchSustainabilityScore,
} from '../api/client.js';
import { EcoCoachBot } from './ui/Illustrations.jsx';
import {
  ChartCard,
  EmptyState,
  KPIStatCard,
  SustainabilityScoreCard,
} from './ui/Primitives.jsx';

const formatNum = (v, d = 1) =>
  Number(v ?? 0).toLocaleString(undefined, { maximumFractionDigits: d });

const FEATURE_STRIP = [
  { icon: Sparkles, label: 'AI Recommendations', desc: 'Tailored by Groq LLM', target: 'Action Plans' },
  { icon: TrendingUp, label: 'Predictive Analytics', desc: '7 & 30-day forecasts', target: 'AI Predictions' },
  { icon: Sliders, label: 'What-if Simulator', desc: 'Test reduction impact', target: 'AI Predictions' },
  { icon: Bell, label: 'Smart Alerts', desc: 'Anomaly notifications', target: 'Notifications' },
  { icon: ShieldCheck, label: 'Verified Impact', desc: 'Real MongoDB baselines', target: 'Challenges & Rewards' },
  { icon: Target, label: 'Sustainability Goals', desc: 'Track completion rings', target: 'Goals & Tracking' },
  { icon: BarChart3, label: 'Environmental Insights', desc: 'Historical trends', target: 'Historical Analytics' },
];

function DashboardOverview({ user, usageSummary, goalsSummary, onNavigate, onAuthError }) {
  const [trendMode, setTrendMode] = useState('daily');
  const [analytics, setAnalytics] = useState(null);
  const [scoreData, setScoreData] = useState(null);
  const [latestRec, setLatestRec] = useState(null);

  useEffect(() => {
    let cancelled = false;
    fetchAnalytics({ range: '30d' })
      .then((res) => !cancelled && setAnalytics(res))
      .catch((err) => {
        if (err?.response?.status === 401) onAuthError?.();
      });

    fetchSustainabilityScore()
      .then((res) => !cancelled && setScoreData(res))
      .catch(() => {});

    fetchLatestRecommendations()
      .then((res) => !cancelled && setLatestRec(res))
      .catch(() => {});

    return () => {
      cancelled = true;
    };
  }, [onAuthError, usageSummary?.total_emissions, goalsSummary?.total_goals]);

  const kpis = analytics?.kpis;
  const chartData =
    trendMode === 'weekly'
      ? (analytics?.weekly_comparison || []).map((w) => ({
          label: w.week_label,
          emissions: w.total_emissions,
          electricity: w.electricity,
          fuel: w.fuel,
        }))
      : trendMode === 'monthly'
      ? (analytics?.monthly_comparison || []).map((m) => ({
          label: m.month_label,
          emissions: m.total_emissions,
          electricity: m.electricity,
          fuel: m.fuel,
        }))
      : (analytics?.daily_trend || []).slice(-10).map((d) => ({
          label: d.date.slice(5),
          emissions: d.total_emissions,
          electricity: d.electricity,
          fuel: d.fuel,
        }));

  const reductionPct = kpis?.carbon_reduction_percentage;
  const firstName = (user?.name || 'there').split(' ')[0];

  return (
    <div className="space-y-6">
      {/* Welcome Hero + Sustainability Score + Eco Coach Mascot */}
      <section className="eco-card bg-gradient-to-r from-[#effbf3] via-[#f6fdf8] to-[#e7f6fd] p-6 md:p-7 flex flex-col xl:flex-row xl:items-center justify-between gap-6 relative overflow-hidden">
        <div className="space-y-2 z-10">
          <p className="text-xs font-bold uppercase tracking-wider text-eco-700">
            EcoPulse Workspace · Measure. Predict. Act. Sustain.
          </p>
          <h2 className="text-3xl font-extrabold text-forest-950 tracking-tight">
            Hello, {firstName}!
          </h2>
          <p className="text-sm text-slate-600 max-w-lg">
            Let&apos;s make a greener tomorrow together. All metrics below reflect your real authenticated MongoDB records.
          </p>
          <div className="flex flex-wrap gap-2.5 pt-2">
            <button
              type="button"
              onClick={() => onNavigate('My Consumption')}
              className="eco-btn-primary text-xs px-4 py-2"
            >
              Record Daily Usage
              <ArrowRight size={14} />
            </button>
            <button
              type="button"
              onClick={() => onNavigate('Dataset Import')}
              className="eco-btn-secondary text-xs px-4 py-2"
            >
              Import CSV Dataset
            </button>
          </div>
        </div>

        <div className="flex flex-wrap sm:flex-nowrap items-center gap-4 z-10">
          <SustainabilityScoreCard
            score={scoreData?.score ?? null}
            improvementPct={scoreData?.improvement_percentage}
            methodology={scoreData?.methodology}
            testId="dashboard-sustainability-score"
          />
          <div className="hidden md:flex flex-col items-center shrink-0">
            <EcoCoachBot className="w-24 h-24" />
            <span className="rounded-full bg-white/90 border border-eco-200 px-2.5 py-0.5 text-[10px] font-bold text-eco-700 -mt-2 shadow-sm">
              {scoreData?.score >= 70 ? "You're on track!" : 'Ready to help!'}
            </span>
          </div>
        </div>
      </section>

      {/* 4 Environmental KPI Cards */}
      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-5">
        <KPIStatCard
          label="Carbon Footprint"
          value={formatNum(kpis?.total_carbon_footprint ?? usageSummary?.total_emissions ?? 0, 2)}
          unit="kg CO₂e"
          delta={reductionPct !== null && reductionPct !== undefined ? -reductionPct : null}
          deltaPositiveIsGood={false}
          note={analytics ? `Last 30 days (${kpis?.record_count || 0} entries)` : 'Total recorded'}
          icon={Leaf}
          iconBg="bg-eco-100 text-eco-700"
          testId="overview-total-emissions"
        />
        <KPIStatCard
          label="Electricity"
          value={formatNum(usageSummary?.total_electricity ?? 0, 1)}
          unit="kWh"
          note="Total recorded usage"
          icon={Zap}
          iconBg="bg-amber-100 text-amber-600"
          testId="overview-electricity"
        />
        <KPIStatCard
          label="Water"
          value={formatNum(usageSummary?.total_water ?? 0, 1)}
          unit="Litres"
          note="Total recorded usage"
          icon={Droplets}
          iconBg="bg-sky-100 text-sky-600"
          testId="overview-water"
        />
        <KPIStatCard
          label="Goals"
          value={`${goalsSummary?.completed_goals ?? 0}/${goalsSummary?.total_goals ?? 0}`}
          unit="completed"
          delta={
            (goalsSummary?.total_goals ?? 0) > 0
              ? `${Number(goalsSummary.overall_completion_percentage || 0).toFixed(0)}%`
              : null
          }
          note="Across active & completed goals"
          icon={Trophy}
          iconBg="bg-yellow-100 text-amber-600"
          testId="overview-goals"
        />
      </section>

      {/* Environmental Trends + AI Insights Card */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <ChartCard
          title="Your Environmental Trend"
          subtitle="Real carbon emissions (kg CO₂e) and electricity (kWh) from MongoDB"
          className="xl:col-span-2"
          testId="dashboard-trend-card"
          action={
            <div className="inline-flex rounded-xl bg-eco-50 border border-eco-100 p-1">
              {['daily', 'weekly', 'monthly'].map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setTrendMode(m)}
                  className={`rounded-lg px-3 py-1 text-xs font-semibold capitalize transition ${
                    trendMode === m
                      ? 'bg-white text-eco-700 shadow-sm'
                      : 'text-slate-500 hover:text-slate-800'
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>
          }
        >
          {chartData.length === 0 ? (
            <EmptyState
              icon={BarChart3}
              title="No trend data yet"
              description="Record daily usage or upload a CSV dataset to visualize your environmental trend."
              action={
                <button
                  type="button"
                  onClick={() => onNavigate('My Consumption')}
                  className="eco-btn-primary text-xs"
                >
                  Add First Entry
                </button>
              }
            />
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2f2e8" />
                  <XAxis dataKey="label" tick={{ fontSize: 12, fill: '#64748b' }} />
                  <YAxis tick={{ fontSize: 12, fill: '#64748b' }} />
                  <Tooltip />
                  <Legend />
                  <Bar
                    dataKey="emissions"
                    name="CO₂e (kg)"
                    fill="#16a34a"
                    radius={[8, 8, 0, 0]}
                  />
                  <Bar
                    dataKey="electricity"
                    name="Electricity (kWh)"
                    fill="#4ade80"
                    radius={[8, 8, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </ChartCard>

        {/* AI Insights Card with generated bulb illustration */}
        <section className="eco-card p-6 bg-gradient-to-br from-white via-eco-50/40 to-amber-50/40 flex flex-col justify-between gap-4">
          <div>
            <div className="flex items-center justify-between gap-2 mb-3">
              <h3 className="text-base font-bold text-slate-900 flex items-center gap-1.5">
                <Sparkles size={17} className="text-amber-500" />
                AI Insights
              </h3>
              <span className="rounded-full bg-eco-100 text-eco-800 px-2.5 py-0.5 text-[10px] font-bold">
                Live Data
              </span>
            </div>

            <div className="flex items-start gap-3">
              <div className="flex-1 text-sm text-slate-600 leading-relaxed space-y-2">
                {latestRec?.summary ? (
                  <p>{latestRec.summary}</p>
                ) : analytics?.insights?.highest_emission_source ? (
                  <p>
                    <span className="font-bold text-slate-800 capitalize">
                      {analytics.insights.highest_emission_source}
                    </span>{' '}
                    accounts for{' '}
                    <span className="font-bold text-eco-700">
                      {analytics.insights.highest_emission_share}%
                    </span>{' '}
                    of your recorded emissions this period. Generate an AI Action Plan for tailored suggestions.
                  </p>
                ) : (
                  <p>
                    Record your daily resource consumption to unlock personalized insights, anomaly detection, and Groq AI action plans.
                  </p>
                )}

                {analytics?.insights?.highest_consumption_day && (
                  <p className="text-xs text-slate-500">
                    Peak day: <span className="font-semibold text-slate-700">{analytics.insights.highest_consumption_day.date}</span> ({formatNum(analytics.insights.highest_consumption_day.total_emissions, 2)} kg CO₂e)
                  </p>
                )}
              </div>

              <img
                src="/images/eco-insight-bulb.jpg"
                alt="Sustainability insight illustration"
                className="w-24 h-24 rounded-2xl object-cover shadow-sm shrink-0 border border-eco-100"
              />
            </div>
          </div>

          <div className="flex flex-wrap gap-2 pt-2">
            <button
              type="button"
              onClick={() => onNavigate('Action Plans')}
              className="eco-btn-primary text-xs px-4 py-2"
            >
              View Action Plan
              <ArrowRight size={14} />
            </button>
            <button
              type="button"
              onClick={() => onNavigate('AI Sustainability Assistant')}
              className="eco-btn-secondary text-xs px-3.5 py-2"
            >
              Ask Eco-Coach
            </button>
          </div>
        </section>
      </div>

      {/* Bottom horizontal feature strip (Earthora inspired) */}
      <section className="eco-card p-5 bg-gradient-to-r from-white via-eco-50/60 to-white">
        <div className="flex flex-col xl:flex-row xl:items-center gap-4">
          <div className="shrink-0 xl:pr-4 xl:border-r border-eco-100">
            <p className="font-extrabold text-sm text-forest-900">Why EcoPulse?</p>
            <p className="text-[11px] text-slate-500">More than a tracker.</p>
          </div>
          <div className="flex-1 grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-7 gap-2.5">
            {FEATURE_STRIP.map((feat) => {
              const Icon = feat.icon;
              return (
                <button
                  key={feat.label}
                  type="button"
                  onClick={() => onNavigate(feat.target)}
                  className="flex flex-col items-start gap-1 rounded-xl p-2.5 hover:bg-eco-50 border border-transparent hover:border-eco-100 transition text-left"
                >
                  <span className="p-1.5 rounded-lg bg-eco-100 text-eco-700">
                    <Icon size={14} />
                  </span>
                  <span className="text-[11px] font-bold text-slate-800 leading-tight">
                    {feat.label}
                  </span>
                  <span className="text-[10px] text-slate-400 leading-tight">
                    {feat.desc}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </section>
    </div>
  );
}

export default DashboardOverview;
