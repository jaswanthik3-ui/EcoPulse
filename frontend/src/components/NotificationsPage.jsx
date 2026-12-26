import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bell,
  Calendar,
  CheckCheck,
  CheckCircle2,
  FileText,
  Trophy,
} from 'lucide-react';
import {
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '../api/client.js';
import { EmptyState, ErrorState, LoadingSkeleton } from './ui/Primitives.jsx';

const TYPE_ICON = {
  high_electricity: AlertTriangle,
  anomaly: AlertTriangle,
  missing_records: Calendar,
  goal_deadline: Calendar,
  goal_completed: Trophy,
  report_generated: FileText,
};

function NotificationsPage({ onAuthError, onUnreadChange }) {
  const [items, setItems] = useState([]);
  const [filter, setFilter] = useState('all');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchNotifications();
      const list = res?.notifications || [];
      setItems(list);
      onUnreadChange?.(res?.unread_count || 0);
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setError(err?.response?.data?.detail || 'Unable to load notifications.');
    } finally {
      setLoading(false);
    }
  }, [onAuthError, onUnreadChange]);

  useEffect(() => {
    load();
  }, [load]);

  const handleMarkRead = async (id) => {
    try {
      await markNotificationRead(id);
      setItems((prev) => {
        const next = prev.map((n) => (n.id === id ? { ...n, read: true } : n));
        onUnreadChange?.(next.filter((n) => !n.read).length);
        return next;
      });
    } catch {
      // Non-fatal
    }
  };

  const handleMarkAll = async () => {
    const unreadIds = items.filter((n) => !n.read).map((n) => n.id);
    if (unreadIds.length === 0) return;
    try {
      await markAllNotificationsRead(unreadIds);
      setItems((prev) => prev.map((n) => ({ ...n, read: true })));
      onUnreadChange?.(0);
    } catch {
      // Non-fatal
    }
  };

  const filtered = items.filter((item) => {
    if (filter === 'unread') return !item.read;
    if (filter === 'alerts') return item.type === 'anomaly' || item.type === 'high_electricity';
    if (filter === 'goals') return item.type === 'goal_completed' || item.type === 'goal_deadline';
    return true;
  });

  return (
    <div className="space-y-6">
      <section className="eco-card p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-extrabold text-slate-900 flex items-center gap-2">
            <Bell className="text-eco-600" size={22} />
            Notifications Center
          </h2>
          <p className="text-sm text-slate-500 mt-1">
            Live alerts generated from your anomalies, missing logs, goal deadlines, and generated reports.
          </p>
        </div>

        <button
          type="button"
          onClick={handleMarkAll}
          disabled={!items.some((n) => !n.read)}
          className="eco-btn-secondary text-xs shrink-0"
        >
          <CheckCheck size={15} />
          Mark All as Read
        </button>
      </section>

      <div className="flex flex-wrap gap-2">
        {[
          { id: 'all', label: `All (${items.length})` },
          { id: 'unread', label: `Unread (${items.filter((i) => !i.read).length})` },
          { id: 'alerts', label: 'Anomalies' },
          { id: 'goals', label: 'Goals' },
        ].map((f) => (
          <button
            key={f.id}
            type="button"
            onClick={() => setFilter(f.id)}
            className={`rounded-full px-4 py-1.5 text-xs font-semibold transition ${
              filter === f.id
                ? 'bg-eco-600 text-white'
                : 'bg-white border border-eco-100 text-slate-600 hover:bg-eco-50'
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {error && <ErrorState message={error} onRetry={load} />}
      {loading ? (
        <LoadingSkeleton label="Checking notifications..." />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={CheckCircle2}
          title="You're all caught up!"
          description="No notifications match the selected filter."
        />
      ) : (
        <div className="space-y-3">
          {filtered.map((n) => {
            const Icon = TYPE_ICON[n.type] || Bell;
            return (
              <div
                key={n.id}
                className={`eco-card p-5 flex items-start justify-between gap-4 ${
                  !n.read ? 'border-eco-300 bg-eco-50/40' : ''
                }`}
              >
                <div className="flex items-start gap-3">
                  <div
                    className={`p-2.5 rounded-xl shrink-0 ${
                      n.severity === 'High'
                        ? 'bg-red-100 text-red-600'
                        : n.severity === 'Medium'
                        ? 'bg-amber-100 text-amber-600'
                        : 'bg-eco-100 text-eco-700'
                    }`}
                  >
                    <Icon size={18} />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <h4 className="font-bold text-sm text-slate-900">{n.title}</h4>
                      {!n.read && <span className="h-2 w-2 rounded-full bg-eco-500" />}
                    </div>
                    <p className="text-xs text-slate-600 mt-0.5">{n.message}</p>
                    <p className="text-[11px] text-slate-400 mt-1">{String(n.timestamp).slice(0, 10)}</p>
                  </div>
                </div>

                {!n.read && (
                  <button
                    type="button"
                    onClick={() => handleMarkRead(n.id)}
                    className="text-xs font-semibold text-eco-700 hover:underline shrink-0"
                  >
                    Mark Read
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default NotificationsPage;
