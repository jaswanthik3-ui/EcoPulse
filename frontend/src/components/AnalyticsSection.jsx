import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  BarChart3,
  Calendar,
  Car,
  CheckCircle2,
  Droplets,
  Flame,
  Leaf,
  Loader2,
  RefreshCw,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Zap,
} from 'lucide-react';
import {
  Bar,
  BarChart,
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
  fetchAnalytics,
  fetchAnalyticsAIInsights,
} from '../api/client.js';

const RANGE_OPTIONS = [
  { key: '7d', label: 'Last 7 Days' },
  { key: '30d', label: 'Last 30 Days' },
  { key: '90d', label: 'Last 90 Days' },
  { key: 'all', label: 'All Data' },
  { key: 'custom', label: 'Custom Range' },
];

const SOURCE_COLORS = {
  electricity: '#f59e0b',
  water: '#3b82f6',
  fuel: '#8b5cf6',
};

const TREND_BADGE = {
  increasing: {
    label: 'Increasing',
    className: 'bg-red-50 text-red-700 border-red-200',
    icon: TrendingUp,
  },
  decreasing: {
    label: 'Decreasing',
    className: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    icon: TrendingDown,
  },
  stable: {
    label: 'Stable',
    className: 'bg-slate-100 text-slate-700 border-slate-200',
    icon: CheckCircle2,
  },
  insufficient_data: {
    label: 'More data needed',
    className: 'bg-amber-50 text-amber-700 border-amber-200',
    icon: Calendar,
  },
};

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

const formatApiError = (error, fallback) => {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((item) => item?.msg || 'Invalid input').join('; ');
  }
  return fallback;
};

const formatNumber = (value, decimals = 2) =>
  Number(value ?? 0).toLocaleString(undefined, {
    maximumFractionDigits: decimals,
  });

const formatShortDate = (isoDate) => {
  if (!isoDate) return '';
  const parts = String(isoDate).split('-');
  if (parts.length !== 3) return isoDate;
  return `${parts[1]}/${parts[2]}`;
};

function AnalyticsSection({ onAuthError }) {
  const [rangeKey, setRangeKey] = useState('30d');
  const [customStart, setCustomStart] = useState(() => getDaysAgoDate(29));
  const [customEnd, setCustomEnd] = useState(() => getTodayDate());
  const [appliedCustom, setAppliedCustom] = useState(null);
  const [filterError, setFilterError] = useState('');

  const [analytics, setAnalytics] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [aiInsights, setAiInsights] = useState(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState('');

  const loadAnalytics = useCallback(
    async (nextRange = rangeKey, customDates = appliedCustom) => {
      setLoading(true);
      setError('');
      try {
        const params =
          nextRange === 'custom' && customDates
            ? {
                range: 'custom',
                start_date: customDates.start_date,
                end_date: customDates.end_date,
              }
            : { range: nextRange };
        const data = await fetchAnalytics(params);
        setAnalytics(data);
        setAiInsights(null);
        setAiError('');
      } catch (err) {
        if (err?.response?.status === 401) {
          onAuthError?.();
          return;
        }
        setError(
          formatApiError(err, 'Unable to load sustainability analytics.')
        );
      } finally {
        setLoading(false);
      }
    },
    [appliedCustom, onAuthError, rangeKey]
  );

  useEffect(() => {
    loadAnalytics('30d', null);
  }, [onAuthError]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleSelectRange = (nextKey) => {
    setRangeKey(nextKey);
    setFilterError('');
    if (nextKey !== 'custom') {
      setAppliedCustom(null);
      loadAnalytics(nextKey, null);
    }
  };

  const handleApplyCustomRange = (e) => {
    e.preventDefault();
    if (!customStart || !customEnd) {
      setFilterError('Please select both a start date and an end date.');
      return;
    }
    if (customStart > customEnd) {
      setFilterError('Start date cannot be after end date.');
      return;
    }
    setFilterError('');
    const customDates = { start_date: customStart, end_date: customEnd };
    setAppliedCustom(customDates);
    loadAnalytics('custom', customDates);
  };

  const handleRefresh = () => {
    if (rangeKey === 'custom' && !appliedCustom) {
      setFilterError('Apply a valid custom date range first.');
      return;
    }
    loadAnalytics(rangeKey, appliedCustom);
  };

  const handleGenerateAIInsights = async () => {
    setAiLoading(true);
    setAiError('');
    try {
      const payload =
        rangeKey === 'custom' && appliedCustom
          ? {
              range: 'custom',
              start_date: appliedCustom.start_date,
              end_date: appliedCustom.end_date,
            }
          : { range: rangeKey };
      const result = await fetchAnalyticsAIInsights(payload);
      setAiInsights(result);
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setAiError(
        formatApiError(
          err,
          'Unable to generate AI analytics explanation right now.'
        )
      );
    } finally {
      setAiLoading(false);
    }
  };

  const kpis = analytics?.kpis;
  const insights = analytics?.insights;
  const hasRecords = Boolean(kpis && kpis.record_count > 0);
  const nonZeroSources = (analytics?.source_breakdown || []).filter(
    (item) => item.emissions > 0
  );

  const reductionPct = kpis?.carbon_reduction_percentage;
  const hasReductionData =
    reductionPct !== null && reductionPct !== undefined;

  return (
    <div className="space-y-6">
      {/* Header & Date Filter Bar */}
      <section className="bg-white border border-slate-100 rounded-2xl p-6 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <BarChart3 className="text-green-700" size={20} />
              <h3 className="text-xl font-bold text-slate-900">
                Sustainability Analytics
              </h3>
            </div>
            <p className="text-sm text-slate-500 mt-1">
              Real-time carbon and resource trends calculated directly from your MongoDB records.
              {analytics && (
                <span className="ml-1 text-slate-400">
                  ({analytics.start_date} to {analytics.end_date})
                </span>
              )}
            </p>
          </div>

          <button
            type="button"
            onClick={handleRefresh}
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-green-200 bg-green-50 hover:bg-green-100 disabled:opacity-60 px-4 py-2.5 text-sm font-semibold text-green-800 transition shrink-0"
          >
            <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
            Refresh
          </button>
        </div>

        {/* Preset pills */}
        <div className="flex flex-wrap gap-2">
          {RANGE_OPTIONS.map((option) => (
            <button
              key={option.key}
              type="button"
              onClick={() => handleSelectRange(option.key)}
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

        {/* Custom range picker */}
        {rangeKey === 'custom' && (
          <form
            onSubmit={handleApplyCustomRange}
            noValidate
            className="flex flex-col sm:flex-row sm:items-end gap-3 pt-2 border-t border-slate-100"
          >
            <div>
              <label
                htmlFor="analytics-start-date"
                className="block text-xs font-medium text-slate-600 mb-1"
              >
                Start Date
              </label>
              <input
                id="analytics-start-date"
                type="date"
                value={customStart}
                onChange={(e) => {
                  setCustomStart(e.target.value);
                  if (filterError) setFilterError('');
                }}
                className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-green-500"
              />
            </div>

            <div>
              <label
                htmlFor="analytics-end-date"
                className="block text-xs font-medium text-slate-600 mb-1"
              >
                End Date
              </label>
              <input
                id="analytics-end-date"
                type="date"
                value={customEnd}
                onChange={(e) => {
                  setCustomEnd(e.target.value);
                  if (filterError) setFilterError('');
                }}
                className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-green-500"
              />
            </div>

            <button
              type="submit"
              className="rounded-xl bg-green-700 hover:bg-green-800 text-white px-4 py-2 text-sm font-semibold transition"
            >
              Apply Range
            </button>
          </form>
        )}

        {filterError && (
          <div
            role="alert"
            data-testid="analytics-filter-error"
            className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
          >
            <AlertCircle size={15} className="shrink-0" />
            <span>{filterError}</span>
          </div>
        )}
      </section>

      {/* API Error */}
      {error && (
        <div
          role="alert"
          data-testid="analytics-error"
          className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          <AlertCircle size={18} className="mt-0.5 shrink-0" />
          <div className="flex-1">
            <p>{error}</p>
            <button
              type="button"
              onClick={handleRefresh}
              className="mt-1 font-semibold underline hover:text-red-900"
            >
              Retry
            </button>
          </div>
        </div>
      )}

      {/* Loading state */}
      {loading ? (
        <div className="bg-white rounded-2xl border border-slate-100 p-14 text-center shadow-sm">
          <Loader2 size={32} className="mx-auto mb-3 animate-spin text-green-700" />
          <p className="text-sm font-medium text-slate-600">
            Calculating your sustainability analytics...
          </p>
        </div>
      ) : !analytics ? null : (
        <>
          {/* Source attribution + jump-to-data banner when current range is empty */}
          {kpis.record_count === 0 && analytics.available_date_start && analytics.available_date_end && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
              <span>
                No records fall inside <strong>{analytics.start_date} to {analytics.end_date}</strong>,
                but your saved records span <strong>{analytics.available_date_start} to {analytics.available_date_end}</strong>.
              </span>
              <button
                type="button"
                onClick={() => handleSelectRange('all')}
                className="rounded-xl bg-amber-600 hover:bg-amber-700 text-white px-4 py-2 text-xs font-bold transition"
              >
                Show All Data
              </button>
            </div>
          )}

          {kpis.record_count > 0 && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded-full bg-eco-50 border border-eco-200 px-3 py-1 font-semibold text-eco-800">
                Daily Usage Records: {kpis.daily_usage_count ?? kpis.record_count}
              </span>
              <span className="rounded-full bg-sky-50 border border-sky-200 px-3 py-1 font-semibold text-sky-800">
                Confirmed Monthly Reports: {kpis.monthly_report_count ?? 0}
              </span>
              {analytics.account_type && (
                <span className="rounded-full bg-slate-100 px-3 py-1 font-semibold text-slate-700 capitalize">
                  Workspace: {analytics.account_type}
                </span>
              )}
            </div>
          )}

          {/* 6 KPI Cards */}
          <section
            className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-5"
            data-testid="analytics-kpis"
          >
            <div className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <p className="text-sm text-slate-500">Total Carbon Footprint</p>
                <div className="p-2 rounded-xl bg-green-100 text-green-700">
                  <Leaf size={18} />
                </div>
              </div>
              <h4
                className="text-2xl font-bold text-slate-900 mt-3"
                data-testid="kpi-total-carbon"
              >
                {formatNumber(kpis.total_carbon_footprint, 3)}{' '}
                <span className="text-sm font-normal text-slate-500">kg CO₂e</span>
              </h4>
              <p className="text-xs text-slate-400 mt-2">
                {kpis.record_count} {kpis.record_count === 1 ? 'record' : 'records'} in range
              </p>
            </div>

            <div className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <p className="text-sm text-slate-500">Average Daily Emissions</p>
                <div className="p-2 rounded-xl bg-emerald-100 text-emerald-700">
                  <Flame size={18} />
                </div>
              </div>
              <h4
                className="text-2xl font-bold text-slate-900 mt-3"
                data-testid="kpi-avg-daily"
              >
                {formatNumber(kpis.average_daily_emissions, 3)}{' '}
                <span className="text-sm font-normal text-slate-500">kg CO₂e/day</span>
              </h4>
              <p className="text-xs text-slate-400 mt-2">
                Across {kpis.active_days} active {kpis.active_days === 1 ? 'day' : 'days'}
              </p>
            </div>

            <div className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <p className="text-sm text-slate-500">Total Electricity Consumption</p>
                <div className="p-2 rounded-xl bg-amber-100 text-amber-700">
                  <Zap size={18} />
                </div>
              </div>
              <h4
                className="text-2xl font-bold text-slate-900 mt-3"
                data-testid="kpi-total-electricity"
              >
                {formatNumber(kpis.total_electricity, 2)}{' '}
                <span className="text-sm font-normal text-slate-500">kWh</span>
              </h4>
              <p className="text-xs text-slate-400 mt-2">Recorded electricity usage</p>
            </div>

            <div className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <p className="text-sm text-slate-500">Total Water Consumption</p>
                <div className="p-2 rounded-xl bg-blue-100 text-blue-700">
                  <Droplets size={18} />
                </div>
              </div>
              <h4
                className="text-2xl font-bold text-slate-900 mt-3"
                data-testid="kpi-total-water"
              >
                {formatNumber(kpis.total_water, 2)}{' '}
                <span className="text-sm font-normal text-slate-500">Litres</span>
              </h4>
              <p className="text-xs text-slate-400 mt-2">Recorded water usage</p>
            </div>

            <div className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <p className="text-sm text-slate-500">Total Fuel Consumption</p>
                <div className="p-2 rounded-xl bg-purple-100 text-purple-700">
                  <Car size={18} />
                </div>
              </div>
              <h4
                className="text-2xl font-bold text-slate-900 mt-3"
                data-testid="kpi-total-fuel"
              >
                {formatNumber(kpis.total_fuel, 2)}{' '}
                <span className="text-sm font-normal text-slate-500">Litres</span>
              </h4>
              <p className="text-xs text-slate-400 mt-2">Recorded fuel usage</p>
            </div>

            <div className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <p className="text-sm text-slate-500">Carbon Reduction</p>
                <div
                  className={`p-2 rounded-xl ${
                    !hasReductionData
                      ? 'bg-slate-100 text-slate-500'
                      : reductionPct >= 0
                      ? 'bg-emerald-100 text-emerald-700'
                      : 'bg-red-100 text-red-700'
                  }`}
                >
                  {hasReductionData && reductionPct < 0 ? (
                    <TrendingUp size={18} />
                  ) : (
                    <TrendingDown size={18} />
                  )}
                </div>
              </div>
              <h4
                className={`text-2xl font-bold mt-3 ${
                  !hasReductionData
                    ? 'text-slate-700'
                    : reductionPct >= 0
                    ? 'text-emerald-700'
                    : 'text-red-600'
                }`}
                data-testid="kpi-carbon-reduction"
              >
                {hasReductionData ? `${reductionPct > 0 ? '+' : ''}${reductionPct}%` : 'N/A'}
              </h4>
              <p className="text-xs text-slate-400 mt-2">
                {hasReductionData
                  ? `vs prior period (${formatNumber(
                      insights?.period_comparison?.previous_total_emissions,
                      2
                    )} kg CO₂e)`
                  : 'No prior period records to compare'}
              </p>
            </div>
          </section>

          {/* Empty state when no usage data in selected period */}
          {!hasRecords ? (
            <section
              data-testid="analytics-empty"
              className="bg-white rounded-2xl border border-slate-100 p-12 text-center shadow-sm"
            >
              <div className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-green-50 flex items-center justify-center">
                <BarChart3 size={28} className="text-green-700" />
              </div>
              <h4 className="text-lg font-bold text-slate-900">
                No usage records in this date range
              </h4>
              <p className="text-sm text-slate-500 mt-2 max-w-md mx-auto">
                Record your daily electricity, water, and fuel usage on the Dashboard or choose a wider date range to visualize charts and insights.
              </p>
            </section>
          ) : (
            <>
              {/* Row 1: Daily Carbon Trend + Emissions by Source Donut */}
              <section className="grid grid-cols-1 xl:grid-cols-3 gap-6">
                <div
                  className="xl:col-span-2 bg-white rounded-2xl border border-slate-100 p-6 shadow-sm"
                  data-testid="chart-daily-trend"
                >
                  <h4 className="font-bold text-lg text-slate-900">
                    Daily Carbon Footprint Trend
                  </h4>
                  <p className="text-xs text-slate-500 mb-4">
                    Total daily emissions in kg CO₂e
                  </p>
                  <div className="h-72 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={analytics.daily_trend}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis
                          dataKey="date"
                          tickFormatter={formatShortDate}
                          tick={{ fontSize: 12, fill: '#64748b' }}
                        />
                        <YAxis tick={{ fontSize: 12, fill: '#64748b' }} />
                        <Tooltip
                          formatter={(value) => [`${formatNumber(value, 3)} kg CO₂e`, 'Emissions']}
                        />
                        <Line
                          type="monotone"
                          dataKey="total_emissions"
                          name="Total Emissions"
                          stroke="#15803d"
                          strokeWidth={2.5}
                          dot={{ r: 4, fill: '#15803d' }}
                          activeDot={{ r: 6 }}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div
                  className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm"
                  data-testid="chart-source-donut"
                >
                  <h4 className="font-bold text-lg text-slate-900">
                    Carbon Emissions by Source
                  </h4>
                  <p className="text-xs text-slate-500 mb-4">
                    Share of total footprint (kg CO₂e)
                  </p>
                  {nonZeroSources.length === 0 ? (
                    <div className="h-56 flex items-center justify-center text-sm text-slate-400">
                      All recorded emissions are 0.
                    </div>
                  ) : (
                    <div className="h-60 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie
                            data={nonZeroSources}
                            dataKey="emissions"
                            nameKey="label"
                            cx="50%"
                            cy="50%"
                            innerRadius={55}
                            outerRadius={85}
                            paddingAngle={3}
                          >
                            {nonZeroSources.map((entry) => (
                              <Cell
                                key={entry.source}
                                fill={SOURCE_COLORS[entry.source] || '#16a34a'}
                              />
                            ))}
                          </Pie>
                          <Tooltip
                            formatter={(value, name) => [
                              `${formatNumber(value, 3)} kg CO₂e`,
                              name,
                            ]}
                          />
                        </PieChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                  <div className="space-y-2 mt-3">
                    {analytics.source_breakdown.map((item) => (
                      <div
                        key={item.source}
                        className="flex items-center justify-between text-xs"
                      >
                        <span className="flex items-center gap-2 text-slate-700 font-medium">
                          <span
                            className="h-2.5 w-2.5 rounded-full"
                            style={{ backgroundColor: SOURCE_COLORS[item.source] }}
                          />
                          {item.label}
                        </span>
                        <span className="text-slate-600">
                          {formatNumber(item.emissions, 3)} kg CO₂e ({item.percentage}%)
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </section>

              {/* Row 2: Resource Consumption Bar Chart */}
              <section
                className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm"
                data-testid="chart-resource-consumption"
              >
                <h4 className="font-bold text-lg text-slate-900">
                  Electricity, Water and Fuel Consumption
                </h4>
                <p className="text-xs text-slate-500 mb-4">
                  Left axis: Electricity (kWh) &amp; Fuel (Litres) · Right axis: Water (Litres)
                </p>
                <div className="h-80 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={analytics.daily_trend}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis
                        dataKey="date"
                        tickFormatter={formatShortDate}
                        tick={{ fontSize: 12, fill: '#64748b' }}
                      />
                      <YAxis
                        yAxisId="left"
                        tick={{ fontSize: 12, fill: '#64748b' }}
                      />
                      <YAxis
                        yAxisId="right"
                        orientation="right"
                        tick={{ fontSize: 12, fill: '#3b82f6' }}
                      />
                      <Tooltip />
                      <Legend />
                      <Bar
                        yAxisId="left"
                        dataKey="electricity"
                        name="Electricity (kWh)"
                        fill="#f59e0b"
                        radius={[6, 6, 0, 0]}
                      />
                      <Bar
                        yAxisId="left"
                        dataKey="fuel"
                        name="Fuel (Litres)"
                        fill="#8b5cf6"
                        radius={[6, 6, 0, 0]}
                      />
                      <Bar
                        yAxisId="right"
                        dataKey="water"
                        name="Water (Litres)"
                        fill="#3b82f6"
                        radius={[6, 6, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </section>

              {/* Row 3: Weekly & Monthly Carbon Comparisons */}
              <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <div
                  className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm"
                  data-testid="chart-weekly-comparison"
                >
                  <h4 className="font-bold text-lg text-slate-900">
                    Weekly Carbon Footprint Comparison
                  </h4>
                  <p className="text-xs text-slate-500 mb-4">
                    Aggregated emissions per week (kg CO₂e)
                  </p>
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={analytics.weekly_comparison}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis
                          dataKey="week_label"
                          tick={{ fontSize: 12, fill: '#64748b' }}
                        />
                        <YAxis tick={{ fontSize: 12, fill: '#64748b' }} />
                        <Tooltip
                          formatter={(value) => [`${formatNumber(value, 3)} kg CO₂e`, 'Emissions']}
                        />
                        <Bar
                          dataKey="total_emissions"
                          name="Weekly Emissions"
                          fill="#16a34a"
                          radius={[6, 6, 0, 0]}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div
                  className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm"
                  data-testid="chart-monthly-comparison"
                >
                  <h4 className="font-bold text-lg text-slate-900">
                    Monthly Carbon Footprint Comparison
                  </h4>
                  <p className="text-xs text-slate-500 mb-4">
                    Aggregated emissions per month (kg CO₂e)
                  </p>
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={analytics.monthly_comparison}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                        <XAxis
                          dataKey="month_label"
                          tick={{ fontSize: 12, fill: '#64748b' }}
                        />
                        <YAxis tick={{ fontSize: 12, fill: '#64748b' }} />
                        <Tooltip
                          formatter={(value) => [`${formatNumber(value, 3)} kg CO₂e`, 'Emissions']}
                        />
                        <Bar
                          dataKey="total_emissions"
                          name="Monthly Emissions"
                          fill="#059669"
                          radius={[6, 6, 0, 0]}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </section>

              {/* Sustainability Insights */}
              <section
                className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm space-y-5"
                data-testid="analytics-insights"
              >
                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                  <div>
                    <h4 className="font-bold text-lg text-slate-900">
                      Sustainability Insights
                    </h4>
                    <p className="text-xs text-slate-500">
                      Deterministic analysis computed from your actual MongoDB usage history.
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={handleGenerateAIInsights}
                    disabled={aiLoading}
                    className="inline-flex items-center justify-center gap-2 rounded-xl bg-green-700 hover:bg-green-800 disabled:opacity-60 text-white px-4 py-2 text-xs font-semibold transition shrink-0"
                  >
                    {aiLoading ? (
                      <>
                        <Loader2 size={14} className="animate-spin" />
                        Explaining...
                      </>
                    ) : (
                      <>
                        <Sparkles size={14} />
                        Explain with AI (Groq)
                      </>
                    )}
                  </button>
                </div>

                {/* Key deterministic metrics */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div className="rounded-xl bg-slate-50 border border-slate-100 p-4">
                    <p className="text-xs text-slate-500">Highest Emission Source</p>
                    <p className="text-base font-bold text-slate-900 mt-1 capitalize">
                      {insights?.highest_emission_source
                        ? `${insights.highest_emission_source} (${insights.highest_emission_share}%)`
                        : 'None'}
                    </p>
                  </div>

                  <div className="rounded-xl bg-slate-50 border border-slate-100 p-4">
                    <p className="text-xs text-slate-500">Highest Consumption Day</p>
                    <p className="text-base font-bold text-slate-900 mt-1">
                      {insights?.highest_consumption_day
                        ? `${insights.highest_consumption_day.date} (${formatNumber(
                            insights.highest_consumption_day.total_emissions,
                            3
                          )} kg CO₂e)`
                        : 'None'}
                    </p>
                  </div>

                  <div className="rounded-xl bg-slate-50 border border-slate-100 p-4">
                    <p className="text-xs text-slate-500">Change vs Previous Period</p>
                    <p className="text-base font-bold text-slate-900 mt-1">
                      {insights?.period_comparison?.change_percentage !== null &&
                      insights?.period_comparison?.change_percentage !== undefined
                        ? `${
                            insights.period_comparison.change_percentage > 0 ? '+' : ''
                          }${insights.period_comparison.change_percentage}%`
                        : 'No prior period data'}
                    </p>
                  </div>
                </div>

                {/* Resource trend cards */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  {(insights?.resource_trends || []).map((trend) => {
                    const badge = TREND_BADGE[trend.direction] || TREND_BADGE.insufficient_data;
                    const TrendIcon = badge.icon;
                    return (
                      <div
                        key={trend.resource}
                        className="rounded-xl border border-slate-100 p-4"
                      >
                        <div className="flex items-center justify-between gap-2 mb-2">
                          <p className="text-sm font-bold text-slate-900">
                            {trend.label} Trend
                          </p>
                          <span
                            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${badge.className}`}
                          >
                            <TrendIcon size={12} />
                            {badge.label}
                          </span>
                        </div>
                        <p className="text-xs text-slate-600 leading-relaxed">
                          {trend.summary}
                        </p>
                      </div>
                    );
                  })}
                </div>

                {/* Reduction areas */}
                {insights?.reduction_opportunities?.length > 0 && (
                  <div className="rounded-xl bg-green-50 border border-green-100 p-4">
                    <p className="text-xs font-semibold uppercase tracking-wide text-green-800 mb-2">
                      Areas Where Consumption Can Be Reduced
                    </p>
                    <ul className="space-y-1.5">
                      {insights.reduction_opportunities.map((item, idx) => (
                        <li
                          key={idx}
                          className="flex items-start gap-2 text-sm text-green-900"
                        >
                          <CheckCircle2
                            size={15}
                            className="text-green-700 mt-0.5 shrink-0"
                          />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Optional AI Explanation */}
                {aiError && (
                  <div
                    role="alert"
                    className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700"
                  >
                    <AlertCircle size={16} className="mt-0.5 shrink-0" />
                    <span>{aiError}</span>
                  </div>
                )}

                {aiInsights && (
                  <div
                    data-testid="analytics-ai-insights"
                    className="rounded-2xl bg-gradient-to-r from-green-700 to-emerald-500 p-6 text-white space-y-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-green-100">
                        <Sparkles size={14} />
                        AI Explanation
                      </span>
                      <span className="rounded-full bg-white/15 px-2.5 py-0.5 text-[11px]">
                        {aiInsights.model}
                      </span>
                    </div>
                    <p className="text-sm leading-relaxed text-white/95">
                      {aiInsights.explanation}
                    </p>
                    {aiInsights.highlights?.length > 0 && (
                      <ul className="space-y-1 text-xs text-green-50 list-disc list-inside">
                        {aiInsights.highlights.map((h, i) => (
                          <li key={i}>{h}</li>
                        ))}
                      </ul>
                    )}
                    {aiInsights.suggestions?.length > 0 && (
                      <div className="pt-2 border-t border-white/20">
                        <p className="text-xs font-semibold text-green-100 mb-1">
                          Suggestions
                        </p>
                        <ul className="space-y-1 text-xs text-white/90 list-disc list-inside">
                          {aiInsights.suggestions.map((s, i) => (
                            <li key={i}>{s}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    <p className="text-[11px] text-green-100/80 pt-1">
                      {aiInsights.disclaimer}
                    </p>
                  </div>
                )}
              </section>
            </>
          )}
        </>
      )}
    </div>
  );
}

export default AnalyticsSection;
