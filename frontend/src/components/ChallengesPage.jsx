import { useCallback, useEffect, useState } from 'react';
import { Award, CheckCircle2, Droplets, Leaf, Lock, Sparkles, Trophy, Zap, Car } from 'lucide-react';
import { fetchAchievements } from '../api/client.js';
import { ChartCard, EmptyState, ErrorState, KPIStatCard, LoadingSkeleton } from './ui/Primitives.jsx';

function ChallengesPage({ onAuthError }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchAchievements();
      setData(res);
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setError(err?.response?.data?.detail || 'Unable to load challenges and achievements.');
    } finally {
      setLoading(false);
    }
  }, [onAuthError]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) return <LoadingSkeleton label="Checking your sustainability milestones..." />;
  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return null;

  const { challenges = [], badges = [], earned_count = 0, impact } = data;

  return (
    <div className="space-y-6">
      <section className="eco-card bg-gradient-to-r from-forest-900 via-forest-800 to-eco-700 p-7 text-white flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <p className="text-xs font-bold uppercase tracking-wider text-emerald-200 flex items-center gap-1.5">
            <Trophy size={14} /> Verified Challenges &amp; Rewards
          </p>
          <h2 className="text-2xl font-extrabold mt-1">Sustainability Achievements</h2>
          <p className="text-sm text-emerald-100 mt-1">
            Every badge and challenge below is calculated strictly from your real MongoDB activity — no unearned awards.
          </p>
        </div>
        <div className="rounded-2xl bg-white/15 backdrop-blur-sm px-5 py-3 text-center shrink-0">
          <p className="text-3xl font-extrabold">{earned_count} / {badges.length}</p>
          <p className="text-[11px] text-emerald-100 uppercase font-semibold">Badges Earned</p>
        </div>
      </section>

      {/* Environmental Impact Savings */}
      <ChartCard
        title="Environmental Impact Savings"
        subtitle="Measured comparison between your current 30-day period and prior 30-day baseline"
      >
        {!impact?.has_baseline ? (
          <EmptyState
            icon={Leaf}
            title="Baseline comparison not yet available"
            description="Log usage across both the current and previous 30-day windows to measure real CO₂e, electricity, water, and fuel reductions."
          />
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <KPIStatCard
              label="Measured CO₂e Change"
              value={impact.co2e_avoided}
              unit="kg CO₂e"
              note={impact.co2e_avoided >= 0 ? 'Lower than baseline' : 'Higher than baseline'}
              icon={Leaf}
            />
            <KPIStatCard
              label="Electricity Diff"
              value={impact.electricity_saved}
              unit="kWh"
              icon={Zap}
              iconBg="bg-amber-100 text-amber-600"
            />
            <KPIStatCard
              label="Water Diff"
              value={impact.water_saved}
              unit="Litres"
              icon={Droplets}
              iconBg="bg-sky-100 text-sky-600"
            />
            <KPIStatCard
              label="Fuel Diff"
              value={impact.fuel_saved}
              unit="Litres"
              icon={Car}
              iconBg="bg-purple-100 text-purple-600"
            />
          </div>
        )}
      </ChartCard>

      {/* Active Challenges */}
      <section>
        <h3 className="text-lg font-bold text-slate-900 mb-3">Active Challenges</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {challenges.map((ch) => (
            <div key={ch.id} className="eco-card p-6 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h4 className="font-bold text-slate-900">{ch.title}</h4>
                  <p className="text-xs text-slate-500 mt-0.5">{ch.description}</p>
                </div>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold shrink-0 ${
                    ch.completed
                      ? 'bg-emerald-100 text-emerald-800'
                      : 'bg-eco-50 text-eco-700'
                  }`}
                >
                  {ch.completed ? 'Completed' : `${ch.progress_pct}%`}
                </span>
              </div>

              <div className="h-2.5 w-full rounded-full bg-eco-100 overflow-hidden">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-eco-600 to-eco-400 transition-all duration-300"
                  style={{ width: `${ch.progress_pct}%` }}
                />
              </div>

              <p className="text-xs font-medium text-slate-600">
                {ch.current} / {ch.target} {ch.unit} achieved
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* Badges */}
      <section>
        <h3 className="text-lg font-bold text-slate-900 mb-3">Your Sustainability Badges</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
          {badges.map((badge) => (
            <div
              key={badge.id}
              className={`eco-card p-5 text-center flex flex-col items-center gap-2 ${
                badge.earned ? 'border-eco-300 bg-eco-50/50' : 'opacity-65 grayscale'
              }`}
            >
              <div
                className={`w-12 h-12 rounded-2xl flex items-center justify-center ${
                  badge.earned ? 'bg-gradient-to-br from-eco-500 to-eco-700 text-white' : 'bg-slate-200 text-slate-500'
                }`}
              >
                {badge.earned ? <Award size={24} /> : <Lock size={20} />}
              </div>
              <h4 className="font-bold text-sm text-slate-900">{badge.title}</h4>
              <p className="text-[11px] text-slate-500">{badge.description}</p>
              <span className="mt-auto inline-flex items-center gap-1 text-[10px] font-bold uppercase text-eco-700">
                {badge.earned ? <><CheckCircle2 size={12} /> Earned</> : 'Locked'}
              </span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

export default ChallengesPage;
