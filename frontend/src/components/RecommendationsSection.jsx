import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  Car,
  CheckCircle2,
  Droplets,
  History,
  Leaf,
  Loader2,
  Recycle,
  RefreshCw,
  Sparkles,
  Target,
  TrendingDown,
  TrendingUp,
  Zap,
} from 'lucide-react';
import {
  fetchRecommendations,
  generateRecommendations,
} from '../api/client.js';

const CATEGORY_META = {
  electricity: {
    label: 'Electricity',
    icon: Zap,
    badge: 'bg-amber-100 text-amber-700',
  },
  water: {
    label: 'Water',
    icon: Droplets,
    badge: 'bg-blue-100 text-blue-700',
  },
  fuel: {
    label: 'Fuel',
    icon: Car,
    badge: 'bg-purple-100 text-purple-700',
  },
  waste: {
    label: 'Waste Reduction',
    icon: Recycle,
    badge: 'bg-teal-100 text-teal-700',
  },
  lifestyle: {
    label: 'Eco Lifestyle',
    icon: Leaf,
    badge: 'bg-green-100 text-green-700',
  },
};

const PRIORITY_STYLES = {
  High: 'bg-red-50 text-red-700 border-red-200',
  Medium: 'bg-amber-50 text-amber-700 border-amber-200',
  Low: 'bg-emerald-50 text-emerald-700 border-emerald-200',
};

const TREND_LABEL = {
  increasing: { text: 'Emissions increasing', icon: TrendingUp, color: 'text-red-100' },
  decreasing: { text: 'Emissions decreasing', icon: TrendingDown, color: 'text-green-100' },
  stable: { text: 'Emissions stable', icon: CheckCircle2, color: 'text-green-100' },
  insufficient_data: { text: 'More entries needed for trend', icon: Sparkles, color: 'text-green-100' },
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

const formatTimestamp = (value) => {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString();
};

const REC_TO_GOAL_CATEGORY = {
  electricity: 'electricity_reduction',
  water: 'water_conservation',
  fuel: 'fuel_reduction',
  waste: 'waste_reduction',
  lifestyle: 'lifestyle_improvement',
};

function RecommendationsSection({ onAuthError, onCreateGoalFromRecommendation }) {
  const [history, setHistory] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [selectedCategory, setSelectedCategory] = useState('all');
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState('');

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await fetchRecommendations({ limit: 20 });
      const items = Array.isArray(data?.items) ? data.items : [];
      setHistory(items);
      if (items.length > 0) {
        setSelectedId((prev) =>
          prev && items.some((item) => item.id === prev) ? prev : items[0].id
        );
      } else {
        setSelectedId(null);
      }
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setError(
        formatApiError(
          err,
          'Unable to load recommendation history. Please try again.'
        )
      );
    } finally {
      setLoading(false);
    }
  }, [onAuthError]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const handleGenerate = async () => {
    setError('');
    setGenerating(true);
    try {
      const created = await generateRecommendations();
      setHistory((prev) => [created, ...prev.filter((item) => item.id !== created.id)]);
      setSelectedId(created.id);
      setSelectedCategory('all');
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setError(
        formatApiError(
          err,
          'Unable to generate AI recommendations right now. Please try again.'
        )
      );
    } finally {
      setGenerating(false);
    }
  };

  const activeSet =
    history.find((item) => item.id === selectedId) || history[0] || null;

  const filteredRecommendations = activeSet
    ? selectedCategory === 'all'
      ? activeSet.recommendations
      : activeSet.recommendations.filter((rec) => rec.category === selectedCategory)
    : [];

  const availableCategories = activeSet
    ? Array.from(new Set(activeSet.recommendations.map((rec) => rec.category)))
    : [];

  const trendInfo = activeSet
    ? TREND_LABEL[activeSet.analysis?.trend] || TREND_LABEL.insufficient_data
    : TREND_LABEL.insufficient_data;
  const TrendIcon = trendInfo.icon;

  return (
    <div className="space-y-6">
      {/* Header bar */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 bg-white border border-slate-100 rounded-2xl p-6 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <Sparkles className="text-green-700" size={20} />
            <h3 className="text-xl font-bold text-slate-900">
              AI Sustainability Advisor
            </h3>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            Personalized action plan generated from your saved MongoDB usage records via Groq AI.
          </p>
        </div>

        <button
          type="button"
          onClick={handleGenerate}
          disabled={generating}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-green-700 hover:bg-green-800 disabled:opacity-60 disabled:cursor-not-allowed text-white px-5 py-3 text-sm font-semibold transition shrink-0"
        >
          {generating ? (
            <>
              <Loader2 size={18} className="animate-spin" />
              Analyzing Usage...
            </>
          ) : (
            <>
              <RefreshCw size={17} />
              {activeSet ? 'Refresh Recommendations' : 'Generate Recommendations'}
            </>
          )}
        </button>
      </div>

      {/* Error alert */}
      {error && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          <AlertCircle size={18} className="mt-0.5 shrink-0" />
          <div className="flex-1">
            <p>{error}</p>
          </div>
        </div>
      )}

      {/* Initial loading */}
      {loading ? (
        <div className="bg-white rounded-2xl border border-slate-100 p-12 text-center shadow-sm">
          <Loader2 size={32} className="mx-auto mb-3 animate-spin text-green-700" />
          <p className="text-sm font-medium text-slate-600">
            Loading your sustainability recommendations...
          </p>
        </div>
      ) : !activeSet ? (
        /* Empty state */
        <div className="bg-white rounded-2xl border border-slate-100 p-12 text-center shadow-sm">
          <div className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-green-50 flex items-center justify-center">
            <Sparkles size={28} className="text-green-700" />
          </div>
          <h4 className="text-lg font-bold text-slate-900">
            No recommendations generated yet
          </h4>
          <p className="text-sm text-slate-500 mt-2 max-w-md mx-auto">
            Make sure you have saved at least one daily usage entry on your Dashboard, then click{' '}
            <span className="font-semibold text-slate-700">Generate Recommendations</span>{' '}
            to receive tailored eco-friendly advice.
          </p>
        </div>
      ) : (
        <>
          {/* Personalized summary banner */}
          <section className="rounded-2xl bg-gradient-to-r from-green-700 to-emerald-500 p-7 text-white">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
              <p className="text-xs font-semibold uppercase tracking-wider text-green-100">
                Personalized Sustainability Summary
              </p>
              <span className="rounded-full bg-white/15 px-3 py-1 text-xs font-medium">
                {activeSet.model}
              </span>
            </div>

            <p className="text-base leading-relaxed text-white/95" data-testid="ai-summary">
              {activeSet.summary}
            </p>

            <div className="mt-5 flex flex-wrap gap-3 text-xs">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1.5">
                <Leaf size={13} />
                {activeSet.analysis?.record_count || 0} records analyzed
              </span>
              {activeSet.analysis?.dominant_emission_source && (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1.5 capitalize">
                  Top source: {activeSet.analysis.dominant_emission_source}
                </span>
              )}
              <span className={`inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1.5 ${trendInfo.color}`}>
                <TrendIcon size={13} />
                {trendInfo.text}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1.5">
                Total: {Number(activeSet.analysis?.total_emissions || 0).toFixed(3)}{' '}
                {activeSet.analysis?.unit || 'kg CO2e'}
              </span>
            </div>

            <p className="text-[11px] text-green-100/90 mt-4">
              Generated {formatTimestamp(activeSet.created_at)}
            </p>
          </section>

          {/* High usage alerts if detected */}
          {activeSet.analysis?.high_usage_alerts?.length > 0 && (
            <section className="space-y-2">
              {activeSet.analysis.high_usage_alerts.map((alert, index) => (
                <div
                  key={`${alert.resource}-${index}`}
                  className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800"
                >
                  <AlertTriangle size={18} className="mt-0.5 shrink-0" />
                  <span>{alert.message}</span>
                </div>
              ))}
            </section>
          )}

          {/* History switcher */}
          {history.length > 1 && (
            <div className="flex flex-wrap items-center gap-2 bg-white border border-slate-100 rounded-xl px-4 py-3 shadow-sm">
              <History size={16} className="text-slate-400" />
              <label htmlFor="recommendation-history-select" className="text-xs font-medium text-slate-600">
                Previous snapshots:
              </label>
              <select
                id="recommendation-history-select"
                value={activeSet.id}
                onChange={(e) => {
                  setSelectedId(e.target.value);
                  setSelectedCategory('all');
                }}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-700 outline-none focus:border-green-500"
              >
                {history.map((item) => (
                  <option key={item.id} value={item.id}>
                    {formatTimestamp(item.created_at)} ({item.analysis?.record_count || 0} records)
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Top 3 Recommended Actions */}
          <section>
            <h4 className="font-bold text-lg mb-4 text-slate-900">
              Top 3 Recommended Actions
            </h4>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-5" data-testid="top-actions-grid">
              {activeSet.top_actions.slice(0, 3).map((action, index) => {
                const meta = CATEGORY_META[action.category] || CATEGORY_META.lifestyle;
                const Icon = meta.icon;
                const priorityClass = PRIORITY_STYLES[action.priority] || PRIORITY_STYLES.Medium;

                return (
                  <div
                    key={`${action.title}-${index}`}
                    className="bg-white rounded-2xl border border-green-100 p-5 shadow-sm flex flex-col"
                  >
                    <div className="flex items-center justify-between gap-2 mb-3">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-green-700">
                        <span className="w-6 h-6 rounded-full bg-green-100 flex items-center justify-center">
                          {index + 1}
                        </span>
                        <Icon size={15} />
                        {meta.label}
                      </span>
                      <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${priorityClass}`}>
                        {action.priority}
                      </span>
                    </div>

                    <h5 className="font-bold text-slate-900 text-base">
                      {action.title}
                    </h5>
                    <p className="text-sm text-slate-600 mt-2 flex-1">
                      {action.description}
                    </p>
                    <p className="text-xs font-medium text-green-800 bg-green-50 rounded-xl px-3 py-2 mt-4">
                      Estimated benefit: {action.expected_benefit}
                    </p>
                    {onCreateGoalFromRecommendation && (
                      <button
                        type="button"
                        onClick={() =>
                          onCreateGoalFromRecommendation({
                            title: action.title,
                            description: action.description,
                            category:
                              REC_TO_GOAL_CATEGORY[action.category] ||
                              'lifestyle_improvement',
                            source_recommendation_title: action.title,
                            source_recommendation_id: activeSet.id,
                          })
                        }
                        className="mt-3 w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-green-200 bg-white hover:bg-green-50 px-3 py-2 text-xs font-semibold text-green-700 transition"
                      >
                        <Target size={14} />
                        Turn into Goal
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </section>

          {/* Category-wise recommendations */}
          <section>
            <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
              <h4 className="font-bold text-lg text-slate-900">
                Recommendations by Category
              </h4>

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setSelectedCategory('all')}
                  className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                    selectedCategory === 'all'
                      ? 'bg-green-700 text-white'
                      : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  All ({activeSet.recommendations.length})
                </button>
                {availableCategories.map((cat) => {
                  const meta = CATEGORY_META[cat] || CATEGORY_META.lifestyle;
                  return (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => setSelectedCategory(cat)}
                      className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                        selectedCategory === cat
                          ? 'bg-green-700 text-white'
                          : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
                      }`}
                    >
                      {meta.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5" data-testid="recommendations-list">
              {filteredRecommendations.map((rec, index) => {
                const meta = CATEGORY_META[rec.category] || CATEGORY_META.lifestyle;
                const Icon = meta.icon;
                const priorityClass = PRIORITY_STYLES[rec.priority] || PRIORITY_STYLES.Medium;

                return (
                  <div
                    key={`${rec.category}-${rec.title}-${index}`}
                    className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm"
                  >
                    <div className="flex items-start justify-between gap-3 mb-3">
                      <div className="flex items-center gap-2.5">
                        <div className={`p-2.5 rounded-xl ${meta.badge}`}>
                          <Icon size={18} />
                        </div>
                        <div>
                          <p className="text-xs font-medium text-slate-500">
                            {meta.label}
                          </p>
                          <h5 className="font-bold text-slate-900">
                            {rec.title}
                          </h5>
                        </div>
                      </div>
                      <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold shrink-0 ${priorityClass}`}>
                        {rec.priority}
                      </span>
                    </div>

                    <p className="text-sm text-slate-600 leading-relaxed">
                      {rec.description}
                    </p>

                    <div className="mt-4 rounded-xl bg-slate-50 border border-slate-100 px-3.5 py-2.5 text-xs text-slate-700">
                      <span className="font-semibold text-green-800">Estimated benefit: </span>
                      {rec.expected_benefit}
                    </div>

                    {rec.action_steps?.length > 0 && (
                      <div className="mt-4">
                        <p className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-2">
                          Action Steps
                        </p>
                        <ul className="space-y-1.5">
                          {rec.action_steps.map((step, stepIndex) => (
                            <li
                              key={stepIndex}
                              className="flex items-start gap-2 text-sm text-slate-700"
                            >
                              <CheckCircle2
                                size={15}
                                className="text-green-600 mt-0.5 shrink-0"
                              />
                              <span>{step}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {onCreateGoalFromRecommendation && (
                      <div className="mt-4 pt-3 border-t border-slate-100 flex justify-end">
                        <button
                          type="button"
                          onClick={() =>
                            onCreateGoalFromRecommendation({
                              title: rec.title,
                              description: rec.description,
                              category:
                                REC_TO_GOAL_CATEGORY[rec.category] ||
                                'lifestyle_improvement',
                              source_recommendation_title: rec.title,
                              source_recommendation_id: activeSet.id,
                            })
                          }
                          className="inline-flex items-center gap-1.5 rounded-xl border border-green-200 bg-white hover:bg-green-50 px-3.5 py-2 text-xs font-semibold text-green-700 transition"
                        >
                          <Target size={14} />
                          Turn into Goal
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </section>

          <p className="text-xs text-slate-400 text-center pt-2">
            {activeSet.disclaimer}
          </p>
        </>
      )}
    </div>
  );
}

export default RecommendationsSection;
