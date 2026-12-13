'use client';

import React from 'react';
import { Layers, Radio, CheckSquare, Hash, Sparkles } from 'lucide-react';
import { QuestionCounts, QuestionTypeFilter } from './types';

interface QuestionTypeTabsProps {
  activeTab: QuestionTypeFilter;
  onChangeTab: (tab: QuestionTypeFilter) => void;
  counts: QuestionCounts;
}

export const QuestionTypeTabs: React.FC<QuestionTypeTabsProps> = ({
  activeTab,
  onChangeTab,
  counts,
}) => {
  const tabs: Array<{
    id: QuestionTypeFilter;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    count: number;
    colorClasses: string;
    activeClasses: string;
  }> = [
    {
      id: 'ALL',
      label: 'All Questions',
      icon: Layers,
      count: counts.total,
      colorClasses: 'text-slate-400',
      activeClasses: 'bg-brand-500 text-white shadow-md shadow-brand-500/20',
    },
    {
      id: 'SINGLE',
      label: 'Single Correct',
      icon: Radio,
      count: counts.by_type.SINGLE,
      colorClasses: 'text-blue-400',
      activeClasses: 'bg-blue-600 text-white shadow-md shadow-blue-600/20',
    },
    {
      id: 'MULTIPLE',
      label: 'Multiple Correct',
      icon: CheckSquare,
      count: counts.by_type.MULTIPLE,
      colorClasses: 'text-purple-400',
      activeClasses: 'bg-purple-600 text-white shadow-md shadow-purple-600/20',
    },
    {
      id: 'NUMERICAL',
      label: 'Numerical',
      icon: Hash,
      count: counts.by_type.NUMERICAL,
      colorClasses: 'text-emerald-400',
      activeClasses: 'bg-emerald-600 text-white shadow-md shadow-emerald-600/20',
    },
    {
      id: 'PYQ',
      label: 'PYQ Only',
      icon: Sparkles,
      count: counts.pyq,
      colorClasses: 'text-amber-400',
      activeClasses: 'bg-amber-600 text-white shadow-md shadow-amber-600/20',
    },
  ];

  return (
    <div className="sticky top-0 z-20 bg-slate-950/80 backdrop-blur-md pb-2 pt-1 border-b border-slate-800/80">
      <div className="flex items-center gap-2 overflow-x-auto scrollbar-none pb-1">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.id;

          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => onChangeTab(tab.id)}
              className={`px-3.5 py-2 rounded-xl text-xs font-semibold whitespace-nowrap transition-all flex items-center gap-2 ${
                isActive
                  ? tab.activeClasses
                  : 'bg-slate-900/90 text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 border border-slate-800'
              }`}
            >
              <Icon className={`w-3.5 h-3.5 ${isActive ? 'text-white' : tab.colorClasses}`} />
              <span>{tab.label}</span>
              <span
                className={`text-[10px] px-1.5 py-0.5 rounded-full font-mono font-bold ${
                  isActive ? 'bg-white/20 text-white' : 'bg-slate-800 text-slate-400'
                }`}
              >
                {tab.count}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
};
