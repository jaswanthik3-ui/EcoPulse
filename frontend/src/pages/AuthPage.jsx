import { useState } from 'react';
import {
  AlertCircle,
  ArrowRight,
  Building2,
  Home,
  Leaf,
  Loader2,
  Lock,
  Mail,
  ShieldCheck,
  Sparkles,
  User,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext.jsx';
import { EcoGlobeIllustration, EcoLeafLogo } from '../components/ui/Illustrations.jsx';

const formatAuthError = (error, fallback) => {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((item) => item?.msg || 'Invalid input').join('; ');
  }
  return fallback;
};

function AuthPage({ health }) {
  const { login, register } = useAuth();
  const [mode, setMode] = useState(() =>
    typeof window !== 'undefined' && window.location.pathname === '/register'
      ? 'register'
      : 'login'
  );
  const [form, setForm] = useState({
    name: '',
    email: '',
    password: '',
    confirmPassword: '',
    account_type: 'household',
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const isRegister = mode === 'register';

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setError('');
    setForm((prev) => ({ ...prev, password: '', confirmPassword: '' }));
  };

  const handleChange = (e) => {
    const { name, value } = e.target;
    setForm((prev) => ({ ...prev, [name]: value }));
    if (error) setError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    const email = form.email.trim();
    const password = form.password;

    if (!email || !password) {
      setError('Please enter your email and password.');
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      setError('Please enter a valid email address.');
      return;
    }
    if (isRegister) {
      if (!form.name.trim()) {
        setError('Please enter your name.');
        return;
      }
      if (password.length < 8) {
        setError('Password must be at least 8 characters long.');
        return;
      }
      if (password !== form.confirmPassword) {
        setError('Passwords do not match.');
        return;
      }
    }

    setError('');
    setSubmitting(true);
    try {
      if (isRegister) {
        await register({
          name: form.name.trim(),
          email,
          password,
          account_type: form.account_type,
        });
      } else {
        await login({ email, password });
      }
    } catch (err) {
      setError(
        formatAuthError(
          err,
          isRegister
            ? 'Unable to create your account. Please try again.'
            : 'Unable to sign in. Please check your credentials and try again.'
        )
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col justify-center items-center p-5 relative overflow-hidden">
      <div className="w-full max-w-5xl grid grid-cols-1 lg:grid-cols-12 rounded-[26px] overflow-hidden bg-white/90 backdrop-blur-md border border-eco-100 shadow-soft">
        {/* Left Earthora-inspired hero panel */}
        <div className="lg:col-span-6 bg-gradient-to-br from-forest-900 via-forest-800 to-eco-700 p-8 md:p-10 text-white flex flex-col justify-between relative">
          <div>
            <div className="flex items-center gap-3 mb-8">
              <EcoLeafLogo className="w-11 h-11" />
              <div>
                <h1 className="font-extrabold text-2xl tracking-tight leading-none">EcoPulse</h1>
                <p className="text-xs text-emerald-200 mt-1">Measure. Predict. Act. Sustain.</p>
              </div>
            </div>

            <h2 className="text-3xl font-extrabold leading-tight">
              Build a Greener Future with Intelligent Sustainability.
            </h2>
            <p className="text-sm text-emerald-50/90 mt-3 leading-relaxed">
              Track electricity, water, fuel, and waste, calculate deterministic CO₂e emissions, explore forecasts, and get AI-powered action plans grounded in your real data.
            </p>
          </div>

          <div className="my-6 flex justify-center">
            <EcoGlobeIllustration className="w-52 h-52" />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 bg-white/15 rounded-full px-3.5 py-1.5 text-xs">
              <span
                className={`h-2 w-2 rounded-full ${
                  health === 'ok'
                    ? 'bg-emerald-300'
                    : health === 'loading'
                    ? 'bg-amber-300'
                    : 'bg-rose-300'
                }`}
              />
              {health === 'ok'
                ? 'API Connected'
                : health === 'loading'
                ? 'Connecting...'
                : 'API Offline'}
            </div>

            <div className="flex items-center gap-3 text-[11px] text-emerald-100">
              <span className="inline-flex items-center gap-1"><Sparkles size={12} /> Groq AI</span>
              <span className="inline-flex items-center gap-1"><ShieldCheck size={12} /> JWT Secured</span>
              <span className="inline-flex items-center gap-1"><Leaf size={12} /> Real CO₂e</span>
            </div>
          </div>
        </div>

        {/* Right auth card */}
        <div className="lg:col-span-6 p-8 md:p-11 flex flex-col justify-center bg-white">
          <div className="mb-6">
            <h3 className="text-2xl font-extrabold text-slate-900">
              {isRegister ? 'Create your account' : 'Welcome back'}
            </h3>
            <p className="text-sm text-slate-500 mt-1">
              {isRegister
                ? 'Start your personal sustainability workspace.'
                : 'Sign in to continue tracking your impact.'}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-1 rounded-2xl bg-eco-50 border border-eco-100 p-1 mb-6">
            <button
              type="button"
              onClick={() => switchMode('login')}
              className={`rounded-xl py-2.5 text-sm font-semibold transition ${
                !isRegister
                  ? 'bg-white text-eco-700 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => switchMode('register')}
              className={`rounded-xl py-2.5 text-sm font-semibold transition ${
                isRegister
                  ? 'bg-white text-eco-700 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Register
            </button>
          </div>

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {isRegister && (
              <div>
                <p className="block text-xs font-bold text-slate-800 mb-1.5">
                  How would you like to use EcoPulse?
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <button
                    type="button"
                    data-testid="select-account-organization"
                    onClick={() => setForm((prev) => ({ ...prev, account_type: 'organization' }))}
                    className={`flex items-start gap-2.5 rounded-2xl border p-3 text-left transition ${
                      form.account_type === 'organization'
                        ? 'border-eco-500 bg-eco-50 text-forest-900 shadow-sm ring-1 ring-eco-500/30'
                        : 'border-slate-200 bg-white text-slate-600 hover:border-eco-200'
                    }`}
                  >
                    <Building2 size={18} className="mt-0.5 shrink-0 text-eco-600" />
                    <span>
                      <span className="block text-xs font-bold leading-tight">Organization Account</span>
                      <span className="block text-[10px] text-slate-500 mt-0.5 leading-snug">
                        Companies, colleges, hospitals, industries &amp; offices
                      </span>
                    </span>
                  </button>
                  <button
                    type="button"
                    data-testid="select-account-household"
                    onClick={() => setForm((prev) => ({ ...prev, account_type: 'household' }))}
                    className={`flex items-start gap-2.5 rounded-2xl border p-3 text-left transition ${
                      form.account_type === 'household'
                        ? 'border-eco-500 bg-eco-50 text-forest-900 shadow-sm ring-1 ring-eco-500/30'
                        : 'border-slate-200 bg-white text-slate-600 hover:border-eco-200'
                    }`}
                  >
                    <Home size={18} className="mt-0.5 shrink-0 text-eco-600" />
                    <span>
                      <span className="block text-xs font-bold leading-tight">Household Account</span>
                      <span className="block text-[10px] text-slate-500 mt-0.5 leading-snug">
                        Individual users, families &amp; homeowners
                      </span>
                    </span>
                  </button>
                </div>
              </div>
            )}

            {isRegister && (
              <div>
                <label htmlFor="auth-name" className="block text-xs font-semibold text-slate-700 mb-1.5">
                  Full Name
                </label>
                <div className="relative">
                  <User size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
                  <input
                    id="auth-name"
                    type="text"
                    name="name"
                    autoComplete="name"
                    value={form.name}
                    onChange={handleChange}
                    placeholder="Enter your name"
                    className="eco-input pl-10"
                  />
                </div>
              </div>
            )}

            <div>
              <label htmlFor="auth-email" className="block text-xs font-semibold text-slate-700 mb-1.5">
                Email Address
              </label>
              <div className="relative">
                <Mail size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
                <input
                  id="auth-email"
                  type="email"
                  name="email"
                  autoComplete="email"
                  value={form.email}
                  onChange={handleChange}
                  placeholder="you@example.com"
                  className="eco-input pl-10"
                />
              </div>
            </div>

            <div>
              <label htmlFor="auth-password" className="block text-xs font-semibold text-slate-700 mb-1.5">
                Password
              </label>
              <div className="relative">
                <Lock size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
                <input
                  id="auth-password"
                  type="password"
                  name="password"
                  autoComplete={isRegister ? 'new-password' : 'current-password'}
                  value={form.password}
                  onChange={handleChange}
                  placeholder={isRegister ? 'At least 8 characters' : 'Enter your password'}
                  className="eco-input pl-10"
                />
              </div>
            </div>

            {isRegister && (
              <div>
                <label htmlFor="auth-confirm-password" className="block text-xs font-semibold text-slate-700 mb-1.5">
                  Confirm Password
                </label>
                <div className="relative">
                  <Lock size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
                  <input
                    id="auth-confirm-password"
                    type="password"
                    name="confirmPassword"
                    autoComplete="new-password"
                    value={form.confirmPassword}
                    onChange={handleChange}
                    placeholder="Re-enter your password"
                    className="eco-input pl-10"
                  />
                </div>
              </div>
            )}

            {error && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700"
              >
                <AlertCircle size={18} className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="eco-btn-primary w-full py-3"
            >
              {submitting ? (
                <>
                  <Loader2 size={18} className="animate-spin" />
                  {isRegister ? 'Creating Account...' : 'Signing In...'}
                </>
              ) : isRegister ? (
                <>
                  Create Account
                  <ArrowRight size={16} />
                </>
              ) : (
                <>
                  Sign In
                  <ArrowRight size={16} />
                </>
              )}
            </button>
          </form>

          <p className="text-center text-xs text-slate-500 mt-6">
            {isRegister ? 'Already have an account? ' : "Don't have an account? "}
            <button
              type="button"
              onClick={() => switchMode(isRegister ? 'login' : 'register')}
              className="font-bold text-eco-700 hover:underline"
            >
              {isRegister ? 'Sign in' : 'Create one'}
            </button>
          </p>
        </div>
      </div>

      <footer className="text-center text-xs text-slate-500 mt-6">
        EcoPulse · AI-Powered Sustainability Action Planner
      </footer>
    </div>
  );
}

export default AuthPage;
