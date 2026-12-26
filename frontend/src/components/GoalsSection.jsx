import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  Calendar,
  Car,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Droplets,
  Leaf,
  Loader2,
  Pencil,
  Plus,
  Recycle,
  Sparkles,
  Target,
  Trash2,
  TrendingUp,
  X,
  Zap,
} from 'lucide-react';
import {
  createGoal,
  deleteGoal,
  fetchGoals,
  updateGoal,
  updateGoalProgress,
} from '../api/client.js';

const CATEGORY_OPTIONS = [
  {
    value: 'electricity_reduction',
    label: 'Electricity Reduction',
    shortLabel: 'Electricity',
    defaultUnit: 'kWh/day',
    icon: Zap,
    badge: 'bg-amber-100 text-amber-700',
  },
  {
    value: 'water_conservation',
    label: 'Water Conservation',
    shortLabel: 'Water',
    defaultUnit: 'Litres/day',
    icon: Droplets,
    badge: 'bg-blue-100 text-blue-700',
  },
  {
    value: 'fuel_reduction',
    label: 'Fuel Reduction',
    shortLabel: 'Fuel',
    defaultUnit: 'Litres/day',
    icon: Car,
    badge: 'bg-purple-100 text-purple-700',
  },
  {
    value: 'waste_reduction',
    label: 'Waste Reduction',
    shortLabel: 'Waste',
    defaultUnit: 'kg/week',
    icon: Recycle,
    badge: 'bg-teal-100 text-teal-700',
  },
  {
    value: 'carbon_reduction',
    label: 'Carbon Footprint Reduction',
    shortLabel: 'Carbon',
    defaultUnit: 'kg CO2e/day',
    icon: TrendingUp,
    badge: 'bg-emerald-100 text-emerald-700',
  },
  {
    value: 'lifestyle_improvement',
    label: 'Lifestyle Improvement',
    shortLabel: 'Lifestyle',
    defaultUnit: 'actions/week',
    icon: Leaf,
    badge: 'bg-green-100 text-green-700',
  },
];

const CATEGORY_MAP = CATEGORY_OPTIONS.reduce((acc, item) => {
  acc[item.value] = item;
  return acc;
}, {});

const STATUS_STYLES = {
  Active: 'bg-green-50 text-green-700 border-green-200',
  Completed: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  Overdue: 'bg-red-50 text-red-700 border-red-200',
};

const EMPTY_SUMMARY = {
  total_goals: 0,
  active_goals: 0,
  completed_goals: 0,
  overdue_goals: 0,
  overall_completion_percentage: 0,
};

const getTodayDate = () => {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

const getDefaultDeadline = (daysAhead = 30) => {
  const target = new Date();
  target.setDate(target.getDate() + daysAhead);
  const year = target.getFullYear();
  const month = String(target.getMonth() + 1).padStart(2, '0');
  const day = String(target.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

const createEmptyForm = () => ({
  title: '',
  description: '',
  category: 'electricity_reduction',
  target_value: '',
  unit: 'kWh/day',
  start_date: getTodayDate(),
  deadline: getDefaultDeadline(30),
  current_progress: '0',
  source_recommendation_title: null,
  source_recommendation_id: null,
});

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

const formatValue = (value) =>
  Number(value ?? 0).toLocaleString(undefined, { maximumFractionDigits: 3 });

function GoalCard({
  goal,
  onEdit,
  onDelete,
  onSaveProgress,
  progressSaving,
  deleting,
}) {
  const [progressInput, setProgressInput] = useState(String(goal.current_progress ?? 0));
  const [progressError, setProgressError] = useState('');
  const [showRecs, setShowRecs] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  useEffect(() => {
    setProgressInput(String(goal.current_progress ?? 0));
  }, [goal.current_progress]);

  const meta = CATEGORY_MAP[goal.category] || CATEGORY_OPTIONS[0];
  const Icon = meta.icon;
  const statusClass = STATUS_STYLES[goal.status] || STATUS_STYLES.Active;
  const isCompleted = goal.status === 'Completed';
  const isOverdue = goal.status === 'Overdue';
  const barColor = isCompleted
    ? 'bg-emerald-600'
    : isOverdue
    ? 'bg-red-500'
    : 'bg-green-600';

  const handleProgressSubmit = async (e) => {
    e.preventDefault();
    const raw = String(progressInput).trim();
    if (raw === '') {
      setProgressError('Enter a progress value.');
      return;
    }
    const parsed = Number(raw);
    if (!Number.isFinite(parsed) || parsed < 0) {
      setProgressError('Progress must be a non-negative number.');
      return;
    }
    setProgressError('');
    await onSaveProgress(goal.id, parsed);
  };

  return (
    <article
      data-testid={`goal-card-${goal.id}`}
      className={`bg-white rounded-2xl border p-6 shadow-sm flex flex-col gap-4 ${
        isCompleted
          ? 'border-emerald-200 bg-emerald-50/20'
          : isOverdue
          ? 'border-red-200'
          : 'border-slate-100'
      }`}
    >
      {/* Header row */}
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3 min-w-0">
          <div className={`p-2.5 rounded-xl shrink-0 ${meta.badge}`}>
            <Icon size={18} />
          </div>
          <div className="min-w-0">
            <p className="text-xs font-medium text-slate-500">{meta.label}</p>
            <h5 className="font-bold text-slate-900 text-base leading-snug break-words">
              {goal.title}
            </h5>
          </div>
        </div>

        <span
          className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold shrink-0 ${statusClass}`}
        >
          {goal.status}
        </span>
      </div>

      {/* Description */}
      {goal.description && (
        <p className="text-sm text-slate-600 leading-relaxed">{goal.description}</p>
      )}

      {/* Linked AI source badge */}
      {goal.source_recommendation_title && (
        <div className="inline-flex items-center gap-1.5 rounded-lg bg-green-50 border border-green-100 px-2.5 py-1.5 text-xs text-green-800 w-fit">
          <Sparkles size={13} className="shrink-0" />
          <span>From AI advice: {goal.source_recommendation_title}</span>
        </div>
      )}

      {/* Dates */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
        <span className="inline-flex items-center gap-1">
          <Calendar size={13} />
          Start: {goal.start_date}
        </span>
        <span
          className={`inline-flex items-center gap-1 ${
            isOverdue ? 'text-red-600 font-semibold' : ''
          }`}
        >
          <Calendar size={13} />
          Deadline: {goal.deadline}
        </span>
      </div>

      {/* Progress bar and metrics */}
      <div className="space-y-2">
        <div className="flex items-center justify-between text-xs">
          <span className="font-semibold text-slate-700">
            {formatValue(goal.current_progress)} / {formatValue(goal.target_value)} {goal.unit}
          </span>
          <span
            className={`font-bold ${
              isCompleted
                ? 'text-emerald-700'
                : isOverdue
                ? 'text-red-600'
                : 'text-green-700'
            }`}
          >
            {Number(goal.completion_percentage || 0).toFixed(1)}%
          </span>
        </div>

        <div
          className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100"
          role="progressbar"
          aria-valuenow={Math.round(Number(goal.completion_percentage || 0))}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`${goal.title} progress`}
        >
          <div
            className={`h-full rounded-full transition-all duration-300 ${barColor}`}
            style={{ width: `${Math.min(100, Math.max(0, Number(goal.completion_percentage || 0)))}%` }}
          />
        </div>

        <p className="text-xs text-slate-500">
          {isCompleted
            ? 'Target achieved!'
            : `Remaining: ${formatValue(goal.remaining_value)} ${goal.unit}`}
        </p>
      </div>

      {/* Inline progress update form */}
      <form
        onSubmit={handleProgressSubmit}
        noValidate
        className="flex flex-col sm:flex-row sm:items-center gap-2 pt-2 border-t border-slate-100"
      >
        <label htmlFor={`progress-${goal.id}`} className="sr-only">
          Update progress for {goal.title}
        </label>
        <input
          id={`progress-${goal.id}`}
          type="number"
          min="0"
          step="any"
          value={progressInput}
          onChange={(e) => {
            setProgressInput(e.target.value);
            if (progressError) setProgressError('');
          }}
          placeholder={`Current (${goal.unit})`}
          className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-green-500"
        />
        <button
          type="submit"
          disabled={progressSaving}
          className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-green-700 hover:bg-green-800 disabled:opacity-60 disabled:cursor-not-allowed text-white px-3.5 py-2 text-xs font-semibold transition shrink-0"
        >
          {progressSaving ? (
            <>
              <Loader2 size={14} className="animate-spin" />
              Updating...
            </>
          ) : (
            'Update Progress'
          )}
        </button>
      </form>
      {progressError && (
        <p className="text-xs text-red-600 -mt-2">{progressError}</p>
      )}

      {/* Related AI recommendations */}
      {goal.related_recommendations?.length > 0 && (
        <div className="border-t border-slate-100 pt-3">
          <button
            type="button"
            onClick={() => setShowRecs((prev) => !prev)}
            className="w-full flex items-center justify-between text-xs font-semibold text-green-800 hover:text-green-900"
          >
            <span className="inline-flex items-center gap-1.5">
              <Sparkles size={14} />
              Related AI Recommendations ({goal.related_recommendations.length})
            </span>
            {showRecs ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
          </button>

          {showRecs && (
            <ul className="mt-2.5 space-y-2">
              {goal.related_recommendations.map((rec, idx) => (
                <li
                  key={`${rec.title}-${idx}`}
                  className="rounded-xl bg-green-50/70 border border-green-100 p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className="font-semibold text-slate-800">{rec.title}</span>
                    <span className="text-[10px] font-semibold uppercase text-green-700">
                      {rec.priority}
                    </span>
                  </div>
                  <p className="text-slate-600">{rec.description}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Footer actions */}
      <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
        {confirmDelete ? (
          <>
            <span className="text-xs text-red-700 mr-auto">Delete this goal?</span>
            <button
              type="button"
              onClick={() => setConfirmDelete(false)}
              disabled={deleting}
              className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={() => onDelete(goal.id)}
              disabled={deleting}
              className="inline-flex items-center gap-1 rounded-lg bg-red-600 hover:bg-red-700 disabled:opacity-60 px-2.5 py-1.5 text-xs font-semibold text-white"
            >
              {deleting ? <Loader2 size={13} className="animate-spin" /> : null}
              Confirm Delete
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              onClick={() => onEdit(goal)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 transition"
            >
              <Pencil size={13} />
              Edit
            </button>
            <button
              type="button"
              onClick={() => setConfirmDelete(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 px-3 py-1.5 text-xs font-medium text-red-600 hover:bg-red-50 transition"
            >
              <Trash2 size={13} />
              Delete
            </button>
          </>
        )}
      </div>
    </article>
  );
}

function GoalsSection({ onAuthError, initialDraft, onDraftConsumed }) {
  const [goals, setGoals] = useState([]);
  const [summary, setSummary] = useState(EMPTY_SUMMARY);
  const [targetSuggestions, setTargetSuggestions] = useState([]);
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  const [formOpen, setFormOpen] = useState(false);
  const [editingGoalId, setEditingGoalId] = useState(null);
  const [form, setForm] = useState(createEmptyForm);
  const [formError, setFormError] = useState('');
  const [savingForm, setSavingForm] = useState(false);
  const [unitEditedManually, setUnitEditedManually] = useState(false);

  const [progressSavingId, setProgressSavingId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);

  const loadGoals = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await fetchGoals();
      setGoals(Array.isArray(data?.goals) ? data.goals : []);
      setSummary(data?.summary || EMPTY_SUMMARY);
      setTargetSuggestions(
        Array.isArray(data?.target_suggestions) ? data.target_suggestions : []
      );
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setError(
        formatApiError(err, 'Unable to load sustainability goals from the database.')
      );
    } finally {
      setLoading(false);
    }
  }, [onAuthError]);

  useEffect(() => {
    loadGoals();
  }, [loadGoals]);

  useEffect(() => {
    if (!initialDraft || loading) return;
    const category = CATEGORY_MAP[initialDraft.category]
      ? initialDraft.category
      : 'lifestyle_improvement';
    const matchingSuggestion = targetSuggestions.find((s) => s.category === category);
    const meta = CATEGORY_MAP[category];

    setEditingGoalId(null);
    setForm({
      title: initialDraft.title || '',
      description: initialDraft.description || '',
      category,
      target_value:
        initialDraft.target_value !== undefined && initialDraft.target_value !== ''
          ? String(initialDraft.target_value)
          : matchingSuggestion
          ? String(matchingSuggestion.suggested_target)
          : '',
      unit:
        initialDraft.unit ||
        matchingSuggestion?.unit ||
        meta?.defaultUnit ||
        'actions/week',
      start_date: getTodayDate(),
      deadline: getDefaultDeadline(30),
      current_progress: '0',
      source_recommendation_title: initialDraft.source_recommendation_title || null,
      source_recommendation_id: initialDraft.source_recommendation_id || null,
    });
    setUnitEditedManually(false);
    setFormError('');
    setFormOpen(true);
    onDraftConsumed?.();
  }, [initialDraft, loading, onDraftConsumed, targetSuggestions]);

  const openCreateForm = (prefill = null) => {
    setEditingGoalId(null);
    setFormError('');
    if (prefill) {
      const category = CATEGORY_MAP[prefill.category]
        ? prefill.category
        : 'electricity_reduction';
      setForm({
        ...createEmptyForm(),
        category,
        title: prefill.title || `Reduce ${CATEGORY_MAP[category].shortLabel.toLowerCase()} usage`,
        description: prefill.description || '',
        target_value: prefill.suggested_target ? String(prefill.suggested_target) : '',
        unit: prefill.unit || CATEGORY_MAP[category].defaultUnit,
      });
    } else {
      setForm(createEmptyForm());
    }
    setUnitEditedManually(false);
    setFormOpen(true);
  };

  const openEditForm = (goal) => {
    setEditingGoalId(goal.id);
    setForm({
      title: goal.title,
      description: goal.description || '',
      category: goal.category,
      target_value: String(goal.target_value),
      unit: goal.unit,
      start_date: goal.start_date,
      deadline: goal.deadline,
      current_progress: String(goal.current_progress),
      source_recommendation_title: goal.source_recommendation_title || null,
      source_recommendation_id: goal.source_recommendation_id || null,
    });
    setUnitEditedManually(true);
    setFormError('');
    setFormOpen(true);
  };

  const closeForm = () => {
    setFormOpen(false);
    setEditingGoalId(null);
    setFormError('');
  };

  const handleFormChange = (e) => {
    const { name, value } = e.target;
    if (name === 'unit') {
      setUnitEditedManually(true);
    }
    setForm((prev) => {
      const next = { ...prev, [name]: value };
      if (name === 'category' && !unitEditedManually && CATEGORY_MAP[value]) {
        next.unit = CATEGORY_MAP[value].defaultUnit;
      }
      return next;
    });
    if (formError) setFormError('');
  };

  const applySuggestionToForm = (suggestion) => {
    setForm((prev) => ({
      ...prev,
      category: suggestion.category,
      target_value: String(suggestion.suggested_target),
      unit: suggestion.unit,
      description: prev.description || suggestion.basis,
    }));
    setUnitEditedManually(true);
    if (formError) setFormError('');
  };

  const handleSubmitForm = async (e) => {
    e.preventDefault();
    const title = form.title.trim();
    const unit = form.unit.trim();
    const targetValue = Number(form.target_value);
    const currentProgress =
      String(form.current_progress).trim() === '' ? 0 : Number(form.current_progress);

    if (!title) {
      setFormError('Please enter a goal title.');
      return;
    }
    if (!Number.isFinite(targetValue) || targetValue <= 0) {
      setFormError('Target value must be a positive number.');
      return;
    }
    if (!unit) {
      setFormError('Please enter a unit (e.g. kWh/day, Litres/day).');
      return;
    }
    if (!Number.isFinite(currentProgress) || currentProgress < 0) {
      setFormError('Current progress must be a non-negative number.');
      return;
    }
    if (!form.start_date || !form.deadline) {
      setFormError('Please provide both a start date and a deadline.');
      return;
    }
    if (form.deadline < form.start_date) {
      setFormError('Deadline cannot be before start date.');
      return;
    }

    setFormError('');
    setFeedback('');
    setSavingForm(true);

    try {
      const payload = {
        title,
        description: form.description.trim(),
        category: form.category,
        target_value: targetValue,
        unit,
        start_date: form.start_date,
        deadline: form.deadline,
        current_progress: currentProgress,
      };

      if (editingGoalId) {
        await updateGoal(editingGoalId, payload);
        setFeedback('Goal updated successfully.');
      } else {
        if (form.source_recommendation_title) {
          payload.source_recommendation_title = form.source_recommendation_title;
        }
        if (form.source_recommendation_id) {
          payload.source_recommendation_id = form.source_recommendation_id;
        }
        await createGoal(payload);
        setFeedback('Sustainability goal created.');
      }

      closeForm();
      await loadGoals();
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setFormError(
        formatApiError(err, 'Unable to save goal. Please try again.')
      );
    } finally {
      setSavingForm(false);
    }
  };

  const handleSaveProgress = async (goalId, nextProgress) => {
    setError('');
    setFeedback('');
    setProgressSavingId(goalId);
    try {
      const updated = await updateGoalProgress(goalId, nextProgress);
      setFeedback(
        updated.status === 'Completed'
          ? `Goal "${updated.title}" completed!`
          : 'Goal progress updated.'
      );
      await loadGoals();
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setError(formatApiError(err, 'Unable to update goal progress.'));
    } finally {
      setProgressSavingId(null);
    }
  };

  const handleDeleteGoal = async (goalId) => {
    setError('');
    setFeedback('');
    setDeletingId(goalId);
    try {
      await deleteGoal(goalId);
      setFeedback('Goal deleted.');
      await loadGoals();
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setError(formatApiError(err, 'Unable to delete goal.'));
    } finally {
      setDeletingId(null);
    }
  };

  const filteredGoals = goals.filter((goal) => {
    const matchCategory = categoryFilter === 'all' || goal.category === categoryFilter;
    const matchStatus = statusFilter === 'all' || goal.status === statusFilter;
    return matchCategory && matchStatus;
  });

  const activeAndOverdueGoals = filteredGoals.filter((g) => g.status !== 'Completed');
  const completedGoals = filteredGoals.filter((g) => g.status === 'Completed');

  const formCategorySuggestion = targetSuggestions.find(
    (s) => s.category === form.category
  );

  return (
    <div className="space-y-6">
      {/* Header action bar */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 bg-white border border-slate-100 rounded-2xl p-6 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <Target className="text-green-700" size={20} />
            <h3 className="text-xl font-bold text-slate-900">
              My Sustainability Goals
            </h3>
          </div>
          <p className="text-sm text-slate-500 mt-1">
            Set measurable reduction targets, track progress, and turn AI advice into action.
          </p>
        </div>

        <button
          type="button"
          onClick={() => openCreateForm()}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-green-700 hover:bg-green-800 text-white px-5 py-3 text-sm font-semibold transition shrink-0"
        >
          <Plus size={18} />
          Create Goal
        </button>
      </div>

      {/* KPI summary cards */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
        <div className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm">
          <p className="text-sm text-slate-500">Total Goals</p>
          <h4 className="text-3xl font-bold text-slate-900 mt-1" data-testid="goals-total-count">
            {summary.total_goals}
          </h4>
          {summary.overdue_goals > 0 && (
            <p className="text-xs font-medium text-red-600 mt-2 inline-flex items-center gap-1">
              <AlertTriangle size={13} />
              {summary.overdue_goals} overdue
            </p>
          )}
        </div>

        <div className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm">
          <p className="text-sm text-slate-500">Active Goals</p>
          <h4 className="text-3xl font-bold text-green-700 mt-1" data-testid="goals-active-count">
            {summary.active_goals}
          </h4>
          <p className="text-xs text-slate-400 mt-2">In progress before deadline</p>
        </div>

        <div className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm">
          <p className="text-sm text-slate-500">Completed Goals</p>
          <h4 className="text-3xl font-bold text-emerald-700 mt-1" data-testid="goals-completed-count">
            {summary.completed_goals}
          </h4>
          <p className="text-xs text-slate-400 mt-2">Targets achieved</p>
        </div>

        <div className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm">
          <p className="text-sm text-slate-500">Overall Completion</p>
          <h4
            className="text-3xl font-bold text-slate-900 mt-1"
            data-testid="goals-overall-completion"
          >
            {Number(summary.overall_completion_percentage || 0).toFixed(1)}%
          </h4>
          <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-100">
            <div
              className="h-full rounded-full bg-green-600 transition-all duration-300"
              style={{
                width: `${Math.min(
                  100,
                  Math.max(0, Number(summary.overall_completion_percentage || 0))
                )}%`,
              }}
            />
          </div>
        </div>
      </section>

      {/* Feedback / Errors */}
      {feedback && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-xl border border-green-200 bg-green-50 p-3.5 text-sm text-green-800"
        >
          <CheckCircle2 size={18} className="shrink-0" />
          <span>{feedback}</span>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          <AlertCircle size={18} className="mt-0.5 shrink-0" />
          <div className="flex-1">
            <p>{error}</p>
            <button
              type="button"
              onClick={loadGoals}
              className="mt-1 font-semibold underline hover:text-red-900"
            >
              Retry
            </button>
          </div>
        </div>
      )}

      {/* Create / Edit Goal Form */}
      {formOpen && (
        <section className="bg-white rounded-2xl border border-green-200 p-6 shadow-sm">
          <div className="flex items-center justify-between mb-5">
            <div>
              <h4 className="font-bold text-lg text-slate-900">
                {editingGoalId ? 'Edit Sustainability Goal' : 'Create New Sustainability Goal'}
              </h4>
              {form.source_recommendation_title && (
                <p className="text-xs text-green-700 mt-1 inline-flex items-center gap-1">
                  <Sparkles size={13} />
                  Linked to AI recommendation: {form.source_recommendation_title}
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={closeForm}
              aria-label="Close goal form"
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
            >
              <X size={18} />
            </button>
          </div>

          <form onSubmit={handleSubmitForm} noValidate className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label htmlFor="goal-title" className="block text-sm font-medium mb-1.5">
                  Goal Title
                </label>
                <input
                  id="goal-title"
                  name="title"
                  type="text"
                  value={form.title}
                  onChange={handleFormChange}
                  placeholder="e.g. Cut daily electricity usage"
                  className="w-full rounded-xl border border-slate-200 p-3 text-sm outline-none focus:border-green-500"
                />
              </div>

              <div>
                <label htmlFor="goal-category" className="block text-sm font-medium mb-1.5">
                  Category
                </label>
                <select
                  id="goal-category"
                  name="category"
                  value={form.category}
                  onChange={handleFormChange}
                  className="w-full rounded-xl border border-slate-200 bg-white p-3 text-sm outline-none focus:border-green-500"
                >
                  {CATEGORY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label htmlFor="goal-description" className="block text-sm font-medium mb-1.5">
                Description
              </label>
              <textarea
                id="goal-description"
                name="description"
                rows={2}
                value={form.description}
                onChange={handleFormChange}
                placeholder="Describe how you plan to achieve this target"
                className="w-full rounded-xl border border-slate-200 p-3 text-sm outline-none focus:border-green-500"
              />
            </div>

            {formCategorySuggestion && !editingGoalId && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-green-50 border border-green-100 p-3 text-xs text-green-900">
                <span>
                  <span className="font-semibold">Suggested target from your usage: </span>
                  {formCategorySuggestion.suggested_target} {formCategorySuggestion.unit} —{' '}
                  {formCategorySuggestion.basis}
                </span>
                <button
                  type="button"
                  onClick={() => applySuggestionToForm(formCategorySuggestion)}
                  className="rounded-lg bg-green-700 hover:bg-green-800 text-white px-2.5 py-1 font-semibold shrink-0"
                >
                  Apply Suggestion
                </button>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label htmlFor="goal-target-value" className="block text-sm font-medium mb-1.5">
                  Target Value
                </label>
                <input
                  id="goal-target-value"
                  name="target_value"
                  type="number"
                  min="0"
                  step="any"
                  value={form.target_value}
                  onChange={handleFormChange}
                  placeholder="e.g. 3"
                  className="w-full rounded-xl border border-slate-200 p-3 text-sm outline-none focus:border-green-500"
                />
              </div>

              <div>
                <label htmlFor="goal-unit" className="block text-sm font-medium mb-1.5">
                  Unit
                </label>
                <input
                  id="goal-unit"
                  name="unit"
                  type="text"
                  value={form.unit}
                  onChange={handleFormChange}
                  placeholder="e.g. kWh/day"
                  className="w-full rounded-xl border border-slate-200 p-3 text-sm outline-none focus:border-green-500"
                />
              </div>

              <div>
                <label htmlFor="goal-current-progress" className="block text-sm font-medium mb-1.5">
                  Current Progress
                </label>
                <input
                  id="goal-current-progress"
                  name="current_progress"
                  type="number"
                  min="0"
                  step="any"
                  value={form.current_progress}
                  onChange={handleFormChange}
                  placeholder="0"
                  className="w-full rounded-xl border border-slate-200 p-3 text-sm outline-none focus:border-green-500"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="goal-start-date" className="block text-sm font-medium mb-1.5">
                  Start Date
                </label>
                <input
                  id="goal-start-date"
                  name="start_date"
                  type="date"
                  value={form.start_date}
                  onChange={handleFormChange}
                  className="w-full rounded-xl border border-slate-200 bg-white p-3 text-sm outline-none focus:border-green-500"
                />
              </div>

              <div>
                <label htmlFor="goal-deadline" className="block text-sm font-medium mb-1.5">
                  Deadline
                </label>
                <input
                  id="goal-deadline"
                  name="deadline"
                  type="date"
                  value={form.deadline}
                  onChange={handleFormChange}
                  className="w-full rounded-xl border border-slate-200 bg-white p-3 text-sm outline-none focus:border-green-500"
                />
              </div>
            </div>

            {formError && (
              <div
                role="alert"
                data-testid="goal-form-error"
                className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700"
              >
                <AlertCircle size={18} className="mt-0.5 shrink-0" />
                <span>{formError}</span>
              </div>
            )}

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={closeForm}
                className="rounded-xl border border-slate-200 px-4 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingForm}
                className="inline-flex items-center gap-2 rounded-xl bg-green-700 hover:bg-green-800 disabled:opacity-60 disabled:cursor-not-allowed text-white px-5 py-2.5 text-sm font-semibold transition"
              >
                {savingForm ? (
                  <>
                    <Loader2 size={16} className="animate-spin" />
                    Saving...
                  </>
                ) : editingGoalId ? (
                  'Save Changes'
                ) : (
                  'Save Goal'
                )}
              </button>
            </div>
          </form>
        </section>
      )}

      {/* Real-data Target Suggestions */}
      {targetSuggestions.length > 0 && !formOpen && (
        <section className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm">
          <div className="flex items-center gap-2 mb-3">
            <Sparkles size={18} className="text-green-700" />
            <h4 className="font-bold text-base text-slate-900">
              Suggested Targets from Your Usage Data
            </h4>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
            {targetSuggestions.map((suggestion) => {
              const meta = CATEGORY_MAP[suggestion.category] || CATEGORY_OPTIONS[0];
              const Icon = meta.icon;
              return (
                <div
                  key={suggestion.category}
                  className="rounded-xl bg-slate-50 border border-slate-100 p-4 flex flex-col justify-between gap-3"
                >
                  <div>
                    <div className="flex items-center gap-2 mb-2">
                      <span className={`p-1.5 rounded-lg ${meta.badge}`}>
                        <Icon size={14} />
                      </span>
                      <span className="text-xs font-semibold text-slate-700">
                        {meta.shortLabel}
                      </span>
                    </div>
                    <p className="text-lg font-bold text-slate-900">
                      {suggestion.suggested_target}{' '}
                      <span className="text-xs font-normal text-slate-500">
                        {suggestion.unit}
                      </span>
                    </p>
                    <p className="text-[11px] text-slate-500 mt-1">{suggestion.basis}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => openCreateForm(suggestion)}
                    className="w-full rounded-lg border border-green-200 bg-white hover:bg-green-50 px-3 py-1.5 text-xs font-semibold text-green-700 transition"
                  >
                    Use as Goal
                  </button>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Filters */}
      {goals.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setCategoryFilter('all')}
              className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                categoryFilter === 'all'
                  ? 'bg-green-700 text-white'
                  : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
              }`}
            >
              All ({goals.length})
            </button>
            {CATEGORY_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => setCategoryFilter(opt.value)}
                className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                  categoryFilter === opt.value
                    ? 'bg-green-700 text-white'
                    : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-50'
                }`}
              >
                {opt.shortLabel}
              </button>
            ))}
          </div>

          <select
            aria-label="Filter goals by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 outline-none focus:border-green-500"
          >
            <option value="all">All Statuses</option>
            <option value="Active">Active</option>
            <option value="Overdue">Overdue</option>
            <option value="Completed">Completed</option>
          </select>
        </div>
      )}

      {/* Goals list states */}
      {loading ? (
        <div className="bg-white rounded-2xl border border-slate-100 p-12 text-center shadow-sm">
          <Loader2 size={32} className="mx-auto mb-3 animate-spin text-green-700" />
          <p className="text-sm font-medium text-slate-600">
            Loading your sustainability goals...
          </p>
        </div>
      ) : goals.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-100 p-12 text-center shadow-sm">
          <div className="mx-auto mb-4 w-14 h-14 rounded-2xl bg-green-50 flex items-center justify-center">
            <Target size={28} className="text-green-700" />
          </div>
          <h4 className="text-lg font-bold text-slate-900">
            No sustainability goals yet
          </h4>
          <p className="text-sm text-slate-500 mt-2 max-w-md mx-auto">
            Create your first goal to track electricity, water, fuel, waste, carbon, or lifestyle improvements.
          </p>
          <button
            type="button"
            onClick={() => openCreateForm()}
            className="mt-5 inline-flex items-center gap-2 rounded-xl bg-green-700 hover:bg-green-800 text-white px-5 py-2.5 text-sm font-semibold transition"
          >
            <Plus size={17} />
            Create Your First Goal
          </button>
        </div>
      ) : filteredGoals.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-100 p-8 text-center text-sm text-slate-500 shadow-sm">
          No goals match the selected filters.
        </div>
      ) : (
        <div className="space-y-8">
          {/* Active & Overdue section */}
          {activeAndOverdueGoals.length > 0 && (
            <section>
              <h4 className="font-bold text-lg text-slate-900 mb-4">
                Active &amp; Overdue Goals ({activeAndOverdueGoals.length})
              </h4>
              <div
                className="grid grid-cols-1 lg:grid-cols-2 gap-5"
                data-testid="active-goals-list"
              >
                {activeAndOverdueGoals.map((goal) => (
                  <GoalCard
                    key={goal.id}
                    goal={goal}
                    onEdit={openEditForm}
                    onDelete={handleDeleteGoal}
                    onSaveProgress={handleSaveProgress}
                    progressSaving={progressSavingId === goal.id}
                    deleting={deletingId === goal.id}
                  />
                ))}
              </div>
            </section>
          )}

          {/* Completed Goals section */}
          {completedGoals.length > 0 && (
            <section data-testid="completed-goals-section">
              <div className="flex items-center gap-2 mb-4">
                <CheckCircle2 size={20} className="text-emerald-700" />
                <h4 className="font-bold text-lg text-slate-900">
                  Completed Goals ({completedGoals.length})
                </h4>
              </div>
              <div
                className="grid grid-cols-1 lg:grid-cols-2 gap-5"
                data-testid="completed-goals-list"
              >
                {completedGoals.map((goal) => (
                  <GoalCard
                    key={goal.id}
                    goal={goal}
                    onEdit={openEditForm}
                    onDelete={handleDeleteGoal}
                    onSaveProgress={handleSaveProgress}
                    progressSaving={progressSavingId === goal.id}
                    deleting={deletingId === goal.id}
                  />
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}

export default GoalsSection;
