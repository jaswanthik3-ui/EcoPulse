import { useState } from 'react';
import { Bell, ChevronDown, Menu, Plus, Search, Settings, LogOut } from 'lucide-react';

function TopNavbar({
  navigation,
  onSelectTab,
  onOpenMobile,
  unreadCount = 0,
  user,
  health,
  onLogout,
  onQuickRecord,
}) {
  const [search, setSearch] = useState('');
  const [dropdownOpen, setDropdownOpen] = useState(false);

  const trimmed = search.trim().toLowerCase();
  const matches = trimmed
    ? navigation.filter((item) => item.name.toLowerCase().includes(trimmed))
    : [];

  const todayFormatted = new Date().toLocaleDateString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });

  return (
    <header className="sticky top-0 z-20 mb-6 flex flex-wrap items-center justify-between gap-3 rounded-[20px] bg-white/85 backdrop-blur-md border border-eco-100 px-4 py-3 shadow-card">
      {/* Left: Mobile toggle + Global search */}
      <div className="flex items-center gap-3 flex-1 min-w-[200px] max-w-md relative">
        <button
          type="button"
          onClick={onOpenMobile}
          className="lg:hidden p-2 rounded-xl text-slate-600 hover:bg-eco-50"
          aria-label="Open navigation menu"
        >
          <Menu size={20} />
        </button>

        <div className="relative flex-1">
          <Search
            size={16}
            className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400"
          />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search pages, tools, analytics..."
            aria-label="Global search"
            className="w-full rounded-xl border border-eco-100 bg-eco-50/60 pl-9 pr-3.5 py-2 text-sm text-slate-800 placeholder:text-slate-400 outline-none focus:border-eco-400 focus:bg-white transition"
          />

          {matches.length > 0 && (
            <div className="absolute left-0 right-0 mt-1.5 rounded-xl bg-white border border-eco-100 shadow-soft py-1.5 z-50">
              {matches.map((item) => {
                const Icon = item.icon;
                return (
                  <button
                    key={item.name}
                    type="button"
                    onClick={() => {
                      onSelectTab(item.name);
                      setSearch('');
                    }}
                    className="w-full flex items-center gap-2.5 px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-eco-50 hover:text-eco-800"
                  >
                    <Icon size={14} />
                    {item.name}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Right: Date + API Status + Quick action + Bell + Profile dropdown */}
      <div className="flex items-center gap-2.5">
        <span className="hidden xl:inline text-xs font-medium text-slate-500 mr-1">
          {todayFormatted}
        </span>

        <div className="hidden sm:flex items-center gap-1.5 rounded-full bg-eco-50 border border-eco-100 px-3 py-1.5 text-xs font-medium text-slate-700">
          <span
            className={`h-2 w-2 rounded-full ${
              health === 'ok'
                ? 'bg-emerald-500'
                : health === 'loading'
                ? 'bg-amber-400'
                : 'bg-red-500'
            }`}
          />
          {health === 'ok' ? 'API Connected' : health === 'loading' ? 'Connecting...' : 'API Offline'}
        </div>

        <button
          type="button"
          onClick={onQuickRecord}
          className="hidden md:inline-flex items-center gap-1.5 rounded-xl bg-eco-600 hover:bg-eco-700 text-white px-3 py-2 text-xs font-semibold transition"
        >
          <Plus size={14} />
          Record Usage
        </button>

        <button
          type="button"
          onClick={() => onSelectTab('Notifications')}
          aria-label="Open notifications"
          className="relative p-2 rounded-xl border border-eco-100 bg-white hover:bg-eco-50 text-slate-600 transition"
        >
          <Bell size={18} />
          {unreadCount > 0 && (
            <span className="absolute -top-1 -right-1 rounded-full bg-rose-500 text-white text-[10px] font-bold px-1.5 py-0.2 min-w-[18px] text-center">
              {unreadCount > 9 ? '9+' : unreadCount}
            </span>
          )}
        </button>

        <div className="relative">
          <button
            type="button"
            onClick={() => setDropdownOpen((p) => !p)}
            className="flex items-center gap-2 rounded-xl border border-eco-100 bg-white hover:bg-eco-50 pl-1.5 pr-2.5 py-1.5 transition"
          >
            <div className="w-7 h-7 rounded-full bg-gradient-to-br from-eco-600 to-eco-400 text-white font-bold text-xs flex items-center justify-center">
              {(user?.name || 'U').charAt(0).toUpperCase()}
            </div>
            <span className="hidden sm:inline text-xs font-semibold text-slate-700 max-w-[110px] truncate">
              {user?.name}
            </span>
            <ChevronDown size={14} className="text-slate-400" />
          </button>

          {dropdownOpen && (
            <div className="absolute right-0 mt-1.5 w-48 rounded-xl bg-white border border-eco-100 shadow-soft py-1.5 z-50">
              <div className="px-3.5 py-2 border-b border-slate-100">
                <p className="text-xs font-bold text-slate-800 truncate">{user?.name}</p>
                <p className="text-[11px] text-slate-400 truncate">{user?.email}</p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setDropdownOpen(false);
                  onSelectTab('Settings');
                }}
                className="w-full flex items-center gap-2 px-3.5 py-2 text-xs text-slate-700 hover:bg-eco-50"
              >
                <Settings size={14} /> Settings
              </button>
              <button
                type="button"
                onClick={() => {
                  setDropdownOpen(false);
                  onLogout();
                }}
                className="w-full flex items-center gap-2 px-3.5 py-2 text-xs text-rose-600 hover:bg-rose-50"
              >
                <LogOut size={14} /> Sign Out
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

export default TopNavbar;
