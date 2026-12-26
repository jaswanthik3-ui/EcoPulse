import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Sliders,
  Sparkles,
  TrendingUp,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  acknowledgeAnomaly,
  fetchAnalytics,
  fetchAnomalies,
  fetchPredictions,
} from '../api/client.js';
import { ChartCard, EmptyState, ErrorState, LoadingSkeleton } from './ui/Primitives.jsx';

const FACTORS = {
  electricity: 0.716,
  water: 0.0003,
  petrol: 2.31,
};

function PredictionsPage({ onAuthError }) {
  const [horizon, setHorizon] = useState(7);
  const [predictions, setPredictions] = useState(null);
  const [anomalies, setAnomalies] = useState([]);
  const [baseline, setBaseline] = useState({ electricity: 0, water: 0, fuel: 0, emissions: 0 });
  const [sliders, setSliders] = useState({ electricity: 15, water: 15, fuel: 20 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadAll = useCallback(async (nextHorizon = horizon) => {
    setLoading(true);
    setError('');
    try {
      const [predRes, anomRes, anRes] = await Promise.all([
        fetchPredictions(nextHorizon),
        fetchAnomalies(),
        fetchAnalytics({ range: '30d' }),
      ]);
      setPredictions(predRes);
      setAnomalies(anomRes?.anomalies || []);
      setBaseline({
        electricity: Number(anRes?.kpis?.total_electricity || 0),
        water: Number(anRes?.kpis?.total_water || 0),
        fuel: Number(anRes?.kpis?.total_fuel || 0),
        emissions: Number(anRes?.kpis?.total_carbon_footprint || 0),
      });
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setError(err?.response?.data?.detail || 'Unable to load predictions and anomalies.');
    } finally {
      setLoading(false);
    }
  }, [horizon, onAuthError]);

  useEffect(() => {
    loadAll(horizon);
  }, [horizon, loadAll]);

  const handleAcknowledge = async (id) => {
    try {
      await acknowledgeAnomaly(id);
      setAnomalies((prev) => prev.map((a) => (a.id === id ? { ...a, acknowledged: true } : a)));
    } catch (err) {
      if (err?.response?.status === 401) onAuthError?.();
    }
  };

  // What-if simulator instant deterministic math
  const simElec = baseline.electricity * (1 - sliders.electricity / 100);
  const simWater = baseline.water * (1 - sliders.water / 100);
  const simFuel = baseline.fuel * (1 - sliders.fuel / 100);
  const simEmissions =
    simElec * FACTORS.electricity + simWater * FACTORS.water + simFuel * FACTORS.petrol;
  const currentEstEmissions =
    baseline.emissions > 0
      ? baseline.emissions
      : baseline.electricity * FACTORS.electricity +
        baseline.water * FACTORS.water +
        baseline.fuel * FACTORS.petrol;
  const avoided = Math.max(0, currentEstEmissions - simEmissions);
  const reductionPct = currentEstEmissions > 0 ? (avoided / currentEstEmissions) * 100 : 0;

  return (
    <div className="space-y-6">
      <section className="eco-card p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-extrabold text-slate-900 flex items-center gap-2">
            <TrendingUp className="text-eco-600" size={22} />
            AI Predictions, Anomalies &amp; What-if Simulator
          </h2>
          <p className="text-sm text-slate-500 mt-1">
            Statistical forecasts from your real history, spike monitoring, and interactive reduction simulations.
          </p>
        </div>

        <div className="inline-flex rounded-xl bg-eco-50 border border-eco-100 p-1 shrink-0">
          {[7, 30].map((d) => (
            <button
              key={d}
              type="button"
              onClick={() => setHorizon(d)}
              className={`rounded-lg px-4 py-1.5 text-xs font-semibold transition ${
                horizon === d ? 'bg-white text-eco-700 shadow-sm' : 'text-slate-600'
              }`}
            >
              Next {d} Days
            </button>
          ))}
        </div>
      </section>

      {error && <ErrorState message={error} onRetry={() => loadAll(horizon)} />}

      {loading ? (
        <LoadingSkeleton label="Running trend forecasts and anomaly checks..." />
      ) : (
        <>
          {/* Forecasting Chart */}
          <ChartCard
            title={`${horizon}-Day Consumption & Carbon Forecast`}
            subtitle={predictions?.methodology}
            action={
              predictions?.sufficient_data && (
                <span className="rounded-full bg-eco-100 text-eco-800 px-3 py-1 text-xs font-bold">
                  Confidence: {predictions.confidence} ({predictions.historical_days} days history)
                </span>
              )
            }
          >
            {!predictions?.sufficient_data ? (
              <EmptyState
                icon={Sparkles}
                title="Insufficient historical data for forecasting"
                description={predictions?.message || 'Add at least 3 distinct days of records to unlock real trend predictions.'}
              />
            ) : (
              <div className="space-y-4">
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                  <div className="rounded-xl bg-eco-50 p-3">
                    <p className="text-slate-500">Projected Electricity</p>
                    <p className="text-lg font-extrabold text-forest-900">{predictions.totals.electricity} kWh</p>
                  </div>
                  <div className="rounded-xl bg-sky-50 p-3">
                    <p className="text-slate-500">Projected Water</p>
                    <p className="text-lg font-extrabold text-sky-900">{predictions.totals.water} L</p>
                  </div>
                  <div className="rounded-xl bg-purple-50 p-3">
                    <p className="text-slate-500">Projected Fuel</p>
                    <p className="text-lg font-extrabold text-purple-900">{predictions.totals.fuel} L</p>
                  </div>
                  <div className="rounded-xl bg-emerald-50 p-3">
                    <p className="text-slate-500">Projected Emissions</p>
                    <p className="text-lg font-extrabold text-emerald-900">{predictions.totals.estimated_emissions} kg CO₂e</p>
                  </div>
                </div>

                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={predictions.forecast}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2f2e8" />
                      <XAxis dataKey="date" tickFormatter={(d) => d.slice(5)} tick={{ fontSize: 11, fill: '#64748b' }} />
                      <YAxis tick={{ fontSize: 11, fill: '#64748b' }} />
                      <Tooltip />
                      <Legend />
                      <Area type="monotone" dataKey="electricity_upper" name="Upper Band (kWh)" stroke="#fbbf24" fill="#fef3c7" fillOpacity={0.5} />
                      <Area type="monotone" dataKey="electricity" name="Forecast Electricity (kWh)" stroke="#d97706" fill="#fde68a" fillOpacity={0.4} />
                      <Area type="monotone" dataKey="estimated_emissions" name="Est. CO₂e (kg)" stroke="#15803d" fill="#bbf7d0" fillOpacity={0.5} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </ChartCard>

          {/* Intelligent Anomaly Detection */}
          <ChartCard
            title="Intelligent Anomaly Detection"
            subtitle="Unusual usage spikes detected against your own historical average"
          >
            {anomalies.length === 0 ? (
              <EmptyState
                icon={CheckCircle2}
                title="No anomalies detected"
                description="Your recorded resource usage is staying within expected historical ranges."
              />
            ) : (
              <div className="space-y-3">
                {anomalies.map((anom) => (
                  <div
                    key={anom.id}
                    className={`rounded-2xl border p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                      anom.acknowledged
                        ? 'bg-slate-50 border-slate-200 opacity-75'
                        : anom.severity === 'High'
                        ? 'bg-red-50/70 border-red-200'
                        : 'bg-amber-50/70 border-amber-200'
                    }`}
                  >
                    <div className="flex items-start gap-3">
                      <AlertTriangle
                        size={18}
                        className={`mt-0.5 shrink-0 ${
                          anom.severity === 'High' ? 'text-red-600' : 'text-amber-600'
                        }`}
                      />
                      <div>
                        <p className="text-sm font-bold text-slate-900">
                          {anom.resource_label} spike on {anom.date}{' '}
                          <span className="ml-1 text-xs font-semibold text-amber-700">
                            (+{anom.deviation_percentage}% · {anom.severity})
                          </span>
                        </p>
                        <p className="text-xs text-slate-600 mt-0.5">{anom.explanation}</p>
                        <p className="text-[11px] text-slate-500 mt-0.5">
                          Expected range: {anom.expected_low}–{anom.expected_high} {anom.unit}
                        </p>
                      </div>
                    </div>

                    {anom.acknowledged ? (
                      <span className="text-xs font-semibold text-slate-500 shrink-0">Acknowledged</span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => handleAcknowledge(anom.id)}
                        className="eco-btn-secondary text-xs py-1.5 px-3 shrink-0"
                      >
                        Acknowledge
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </ChartCard>

          {/* What-if Sustainability Simulator */}
          <ChartCard
            title="What-if Sustainability Simulator"
            subtitle="Simulated estimates based on your last 30 days — NOT measured actual savings"
            action={
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 border border-amber-200 px-2.5 py-1 text-[11px] font-bold text-amber-700">
                <Sliders size={12} /> Simulated Estimate
              </span>
            }
          >
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="space-y-4">
                {[
                  { key: 'electricity', label: 'Electricity Reduction' },
                  { key: 'water', label: 'Water Reduction' },
                  { key: 'fuel', label: 'Fuel Reduction' },
                ].map((item) => (
                  <div key={item.key}>
                    <div className="flex justify-between text-xs font-semibold text-slate-700 mb-1.5">
                      <span>{item.label}</span>
                      <span className="text-eco-700">{sliders[item.key]}%</span>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="60"
                      value={sliders[item.key]}
                      onChange={(e) =>
                        setSliders((p) => ({ ...p, [item.key]: Number(e.target.value) }))
                      }
                      className="w-full accent-eco-600"
                    />
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-xl bg-slate-50 border border-slate-200 p-4">
                  <p className="text-slate-500">Current Est. Emissions</p>
                  <p className="text-xl font-extrabold text-slate-900 mt-1">
                    {currentEstEmissions.toFixed(2)} kg CO₂e
                  </p>
                </div>
                <div className="rounded-xl bg-eco-50 border border-eco-200 p-4">
                  <p className="text-eco-700">Simulated Emissions</p>
                  <p className="text-xl font-extrabold text-eco-800 mt-1">
                    {simEmissions.toFixed(2)} kg CO₂e
                  </p>
                </div>
                <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-4 col-span-2 flex items-center justify-between">
                  <div>
                    <p className="text-emerald-800 font-semibold">Estimated Emissions Avoided</p>
                    <p className="text-2xl font-extrabold text-emerald-900 mt-0.5">
                      {avoided.toFixed(2)} kg CO₂e ({reductionPct.toFixed(1)}%)
                    </p>
                  </div>
                  <Sparkles className="text-emerald-600" size={28} />
                </div>
              </div>
            </div>
          </ChartCard>
        </>
      )}
    </div>
  );
}

export default PredictionsPage;
