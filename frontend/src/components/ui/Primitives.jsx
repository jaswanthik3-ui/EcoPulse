import { AlertCircle, Inbox, Loader2, TrendingDown, TrendingUp } from 'lucide-react';

export function KPIStatCard({
  label,
  value,
  unit,
  delta,
  deltaPositiveIsGood = true,
  note,
  icon: Icon,
  iconBg = 'bg-eco-100 text-eco-700',
  testId,
}) {
  const hasDelta = delta !== null && delta !== undefined && delta !== '';
  const numericDelta = typeof delta === 'number' ? delta : Number.parseFloat(delta);
  const isGood = Number.isFinite(numericDelta)
    ? deltaPositiveIsGood
      ? numericDelta >= 0
      : numericDelta <= 0
    : true;

  return (
    <div className="eco-card p-5 flex flex-col justify-between gap-3">
      <div className="flex items-start justify-between gap-3">
        <div className={`p-2.5 rounded-2xl shrink-0 ${iconBg}`}>
          {Icon && <Icon size={20} />}
        </div>
        {hasDelta && (
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
              isGood
                ? 'bg-emerald-50 text-emerald-700'
                : 'bg-amber-50 text-amber-700'
            }`}
          >
            {Number.isFinite(numericDelta) && (
              numericDelta < 0 ? <TrendingDown size={12} /> : <TrendingUp size={12} />
            )}
            {typeof delta === 'number' ? `${delta > 0 ? '+' : ''}${delta}%` : delta}
          </span>
        )}
      </div>

      <div>
        <p className="text-xs font-medium text-slate-500">{label}</p>
        <div className="mt-1 flex items-baseline gap-1.5 flex-wrap" data-testid={testId}>
          <span className="text-2xl font-extrabold text-slate-900 tracking-tight">
            {value}
          </span>
          {unit && <span className="text-xs font-medium text-slate-500">{unit}</span>}
        </div>
        {note && <p className="text-[11px] text-slate-400 mt-1">{note}</p>}
      </div>
    </div>
  );
}

export function CircularProgress({ percentage = 0, size = 104, stroke = 10, label, sublabel }) {
  const clamped = Math.min(100, Math.max(0, Number(percentage || 0)));
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference - (clamped / 100) * circumference;

  return (
    <div className="relative inline-flex items-center justify-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#dcfce7"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="url(#ecoRingGrad)"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          className="transition-all duration-500"
        />
        <defs>
          <linearGradient id="ecoRingGrad" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#16a34a" />
            <stop offset="100%" stopColor="#4ade80" />
          </linearGradient>
        </defs>
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="text-xl font-extrabold text-forest-900 leading-none">
          {label ?? `${Math.round(clamped)}%`}
        </span>
        {sublabel && <span className="text-[10px] font-medium text-slate-500 mt-1">{sublabel}</span>}
      </div>
    </div>
  );
}

export function SustainabilityScoreCard({ score, improvementPct, methodology, testId }) {
  const hasScore = score !== null && score !== undefined;
  return (
    <div className="eco-glass border-eco-200 p-4 px-5 flex items-center gap-4 min-w-[250px]">
      <CircularProgress
        percentage={hasScore ? score : 0}
        size={72}
        stroke={7}
        label={hasScore ? `${score}` : '—'}
        sublabel="/100"
      />
      <div className="min-w-0">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-eco-700">
          Your Sustainability Score
        </p>
        <p className="text-xl font-extrabold text-forest-900 leading-tight mt-0.5" data-testid={testId}>
          {hasScore ? `${score} / 100` : 'No data yet'}
        </p>
        <p className="text-[11px] text-slate-500 mt-0.5">
          {improvementPct !== null && improvementPct !== undefined
            ? `${improvementPct > 0 ? '+' : ''}${improvementPct}% vs previous 30d`
            : methodology || 'Log usage to calculate score'}
        </p>
      </div>
    </div>
  );
}

export function ChartCard({ title, subtitle, action, children, testId, className = '' }) {
  return (
    <section className={`eco-card p-6 ${className}`} data-testid={testId}>
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div>
          <h3 className="text-base font-bold text-slate-900">{title}</h3>
          {subtitle && <p className="text-xs text-slate-500 mt-0.5">{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function EmptyState({ icon: Icon = Inbox, title, description, action }) {
  return (
    <div className="eco-card p-10 text-center flex flex-col items-center">
      <div className="w-14 h-14 rounded-2xl bg-eco-50 text-eco-600 flex items-center justify-center mb-4">
        <Icon size={26} />
      </div>
      <h4 className="text-base font-bold text-slate-900">{title}</h4>
      {description && <p className="text-sm text-slate-500 mt-1.5 max-w-md">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function LoadingSkeleton({ label = 'Loading data...' }) {
  return (
    <div className="eco-card p-10 flex flex-col items-center justify-center text-slate-500 gap-3">
      <Loader2 size={28} className="animate-spin text-eco-600" />
      <p className="text-sm font-medium">{label}</p>
    </div>
  );
}

export function ErrorState({ message, onRetry, testId }) {
  return (
    <div
      role="alert"
      data-testid={testId}
      className="flex items-start gap-3 rounded-2xl border border-red-200 bg-red-50/90 p-4 text-sm text-red-700"
    >
      <AlertCircle size={18} className="mt-0.5 shrink-0" />
      <div className="flex-1">
        <p>{message}</p>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="mt-1.5 text-xs font-semibold underline hover:text-red-900"
          >
            Retry
          </button>
        )}
      </div>
    </div>
  );
}

export function FilterBar({ children }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 eco-card px-4 py-3">
      {children}
    </div>
  );
}
