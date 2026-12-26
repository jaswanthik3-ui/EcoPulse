import { useState } from 'react';
import { ChevronDown, ChevronRight, LogOut, X } from 'lucide-react';
import { EcoLeafLogo } from './Illustrations.jsx';

function Sidebar({
  navigation,
  groups,
  activeTab,
  onSelectTab,
  menuOpen,
  onCloseMobile,
  unreadCount = 0,
  user,
  workspaces = [],
  onSwitchWorkspace,
  onLogout,
}) {
  // Collapsible groups state (Overview & Consumption open by default to stay compact!)
  const [collapsed, setCollapsed] = useState({});

  const toggleGroup = (label) => {
    setCollapsed((prev) => ({ ...prev, [label]: !prev[label] }));
  };

  // Backward-compatible flat fallback if `groups` isn't passed
  const navGroups = groups && groups.length > 0
    ? groups
    : [{ label: 'Navigation', items: navigation || [] }];

  return (
    <>
      {menuOpen && (
        <div
          className="fixed inset-0 z-30 bg-forest-950/40 backdrop-blur-[1px] lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 w-[264px] bg-gradient-to-b from-forest-900 via-forest-800 to-forest-950 text-white flex flex-col shadow-xl transform transition-transform duration-200 lg:translate-x-0 ${
          menuOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Brand header */}
        <div className="px-5 pt-5 pb-3 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <EcoLeafLogo className="w-9 h-9 shrink-0" />
            <div>
              <h1 className="font-extrabold text-lg tracking-tight text-white leading-none">
                EcoPulse
              </h1>
              <p className="text-[10px] text-emerald-200/80 mt-0.5 uppercase tracking-wider font-semibold">
                {user?.account_type === 'organization' ? 'Organization Mode' : 'Household Mode'}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onCloseMobile}
            className="lg:hidden p-1.5 rounded-lg text-emerald-200 hover:bg-white/10"
            aria-label="Close navigation menu"
          >
            <X size={18} />
          </button>
        </div>

        {/* Conditional Workspace Switcher (shown ONLY when user has 2+ workspaces) */}
        {workspaces.length > 1 && onSwitchWorkspace && (
          <div className="px-3 pb-3">
            <label htmlFor="workspace-switcher" className="sr-only">Switch workspace</label>
            <select
              id="workspace-switcher"
              data-testid="workspace-switcher"
              value={workspaces.find((w) => w.is_active)?.id || ''}
              onChange={(e) => onSwitchWorkspace(e.target.value)}
              className="w-full rounded-xl bg-white/10 border border-white/15 px-3 py-2 text-xs font-semibold text-white focus:outline-none focus:ring-2 focus:ring-eco-400"
            >
              {workspaces.map((ws) => (
                <option key={ws.id} value={ws.id} className="text-slate-900">
                  {ws.label} ({ws.account_type})
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Collapsible Navigation Groups */}
        <nav className="flex-1 overflow-y-auto px-3 py-1 space-y-2" aria-label="Primary navigation">
          {navGroups.map((group) => {
            const isCollapsed = Boolean(collapsed[group.label]);
            const showHeader = navGroups.length > 1;
            return (
              <div key={group.label} className="space-y-0.5">
                {showHeader && (
                  <button
                    type="button"
                    onClick={() => toggleGroup(group.label)}
                    className="w-full flex items-center justify-between px-2.5 py-1.5 text-[10px] font-bold uppercase tracking-wider text-emerald-200/70 hover:text-white transition"
                    aria-expanded={!isCollapsed}
                  >
                    <span>{group.label}</span>
                    {isCollapsed ? <ChevronRight size={13} /> : <ChevronDown size={13} />}
                  </button>
                )}

                {!isCollapsed && group.items.map((item) => {
                  const Icon = item.icon;
                  const isActive = activeTab === item.name;
                  const showBadge = item.name === 'Notifications' && unreadCount > 0;

                  return (
                    <button
                      key={item.name}
                      type="button"
                      aria-current={isActive ? 'page' : undefined}
                      onClick={() => {
                        onSelectTab(item.name);
                        onCloseMobile();
                      }}
                      className={`w-full flex items-center justify-between gap-2.5 px-3 py-2 rounded-xl text-[12.5px] font-medium transition-[background-color,box-shadow] duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-eco-300/80 ${
                        isActive
                          ? 'bg-gradient-to-r from-eco-500 to-eco-400 text-forest-950 font-bold shadow-md'
                          : 'text-emerald-100/90 hover:bg-white/10 hover:text-white'
                      }`}
                    >
                      <span className="flex items-center gap-2.5 min-w-0">
                        <Icon size={16} className="shrink-0" />
                        <span className="truncate">{item.name}</span>
                      </span>
                      {showBadge && (
                        <span className="rounded-full bg-rose-500 text-white text-[10px] font-bold px-1.5 py-0.5 min-w-[18px] text-center">
                          {unreadCount > 99 ? '99+' : unreadCount}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            );
          })}
        </nav>

        {/* Profile & Logout footer */}
        <div className="p-3.5 border-t border-white/10 space-y-2.5">
          {user && (
            <div className="flex items-center gap-2.5 px-1">
              <div className="w-8 h-8 rounded-full bg-eco-400 text-forest-950 font-extrabold text-xs flex items-center justify-center shrink-0">
                {(user.name || 'U').charAt(0).toUpperCase()}
              </div>
              <div className="min-w-0">
                <p className="text-xs font-semibold text-white truncate" data-testid="sidebar-user-name">
                  {user.name}
                </p>
                <p className="text-[10px] text-emerald-200/75 truncate">{user.email}</p>
              </div>
            </div>
          )}

          <button
            type="button"
            onClick={onLogout}
            className="w-full flex items-center justify-center gap-2 rounded-xl bg-white/10 hover:bg-white/20 px-3 py-1.5 text-xs font-semibold text-white transition"
          >
            <LogOut size={14} />
            Sign Out
          </button>
        </div>
      </aside>
    </>
  );
}

export default Sidebar;
