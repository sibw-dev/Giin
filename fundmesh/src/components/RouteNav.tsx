import React from 'react';
import { BarChart3, Network, ShieldCheck, UtensilsCrossed } from 'lucide-react';
import type { AppRoute } from '../types/graph';

interface RouteNavProps {
  activeRoute: AppRoute;
  onNavigate: (route: AppRoute, search?: string) => void;
}

const NAV_ITEMS: Array<{ route: AppRoute; href: string; label: string; icon: React.FC<{ className?: string }> }> = [
  { route: 'flow', href: '/', label: '資金フロー', icon: Network },
  { route: 'donors', href: '/donors', label: '寄附者分析', icon: BarChart3 },
  { route: 'venues', href: '/venues', label: '会合・飲食店', icon: UtensilsCrossed },
  { route: 'quality', href: '/quality', label: 'データ品質', icon: ShieldCheck },
];

export const RouteNav: React.FC<RouteNavProps> = ({ activeRoute, onNavigate }) => {
  return (
    <nav
      aria-label="コンテンツ切替"
      className="flex items-center p-0.5 rounded-xl border gap-0.5 w-full sm:w-auto overflow-x-auto"
      style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)' }}
    >
      {NAV_ITEMS.map(({ route, href, label, icon: Icon }) => {
        const isActive = activeRoute === route;
        return (
          <a
            key={route}
            href={href}
            aria-current={isActive ? 'page' : undefined}
            onClick={(e) => {
              if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
              e.preventDefault();
              onNavigate(route);
            }}
            className={`flex-1 sm:flex-none justify-center inline-flex items-center gap-1.5 px-1.5 sm:px-2.5 py-1 rounded-lg text-[11px] sm:text-xs font-medium transition-colors whitespace-nowrap ${
              isActive
                ? 'bg-blue-600 text-white shadow-sm'
                : 'hover:bg-slate-500/15'
            }`}
            style={!isActive ? { color: 'var(--text-secondary)' } : undefined}
          >
            <Icon className="w-3.5 h-3.5 hidden sm:block" />
            <span>{label}</span>
          </a>
        );
      })}
    </nav>
  );
};
