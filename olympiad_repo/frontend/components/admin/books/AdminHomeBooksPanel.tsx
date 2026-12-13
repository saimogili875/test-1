'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  GripVertical,
  Laptop,
  Loader2,
  Plus,
  Save,
  Smartphone,
  Trash2,
} from 'lucide-react';
import { apiClient } from '@/lib/api-client';
import {
  Field,
  Toggle,
  errMsg,
  ghostBtn,
  inputClass,
  primaryBtn,
} from '@/components/admin/ui';
import {
  LandingBooksShowcase,
  LandingShowcasePackage,
  LandingShowcaseSettingsData,
} from '@/components/landing/LandingBooksShowcase';

interface ShowcaseAdminPackage extends LandingShowcasePackage {
  is_published: boolean;
}

interface ShowcaseAdminItem {
  id: string;
  package_id: string;
  position: number;
  is_visible: boolean;
  hidden_reason: string | null;
  package: ShowcaseAdminPackage;
}

interface AdminHomeBooksPanelProps {
  onSuccess: (msg: string) => void;
  onError: (msg: string) => void;
}

const DEFAULT_SETTINGS: LandingShowcaseSettingsData = {
  is_enabled: true,
  badge: 'Official Publications',
  heading: 'Study Books & Problem Banks by Ankit Sir',
  description:
    'Authored by Ankit Kumar Sir (B.Tech, IIT Kharagpur, 2019). Choose instant Digital PDF access or curated study packages. No login required.',
  cta_label: 'View All Official Publications & Study Packages',
  cta_url: '/books',
};

export function AdminHomeBooksPanel({ onSuccess, onError }: AdminHomeBooksPanelProps) {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [adding, setAdding] = useState(false);

  const [settings, setSettings] = useState<LandingShowcaseSettingsData>(DEFAULT_SETTINGS);
  const [savedSettings, setSavedSettings] = useState<LandingShowcaseSettingsData>(DEFAULT_SETTINGS);

  const [items, setItems] = useState<ShowcaseAdminItem[]>([]);
  const [savedOrderIds, setSavedOrderIds] = useState<string[]>([]);
  const [availablePackages, setAvailablePackages] = useState<ShowcaseAdminPackage[]>([]);
  const [selectedPkgId, setSelectedPkgId] = useState('');

  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [positionDrafts, setPositionDrafts] = useState<Record<string, string>>({});
  const [previewDevice, setPreviewDevice] = useState<'desktop' | 'mobile'>('desktop');

  const syncDraftPositions = useCallback((list: ShowcaseAdminItem[]) => {
    const drafts: Record<string, string> = {};
    list.forEach((it, idx) => {
      drafts[it.id] = String(idx + 1);
    });
    setPositionDrafts(drafts);
  }, []);

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      const [settingsRes, itemsRes] = await Promise.all([
        apiClient.get<LandingShowcaseSettingsData>('/api/admin/books/landing-showcase/settings/'),
        apiClient.get<{ items: ShowcaseAdminItem[]; available_packages: ShowcaseAdminPackage[] }>(
          '/api/admin/books/landing-showcase/items/',
        ),
      ]);
      const nextSettings: LandingShowcaseSettingsData = {
        is_enabled: Boolean(settingsRes.is_enabled),
        badge: settingsRes.badge || '',
        heading: settingsRes.heading || '',
        description: settingsRes.description || '',
        cta_label: settingsRes.cta_label || '',
        cta_url: settingsRes.cta_url || '',
      };
      setSettings(nextSettings);
      setSavedSettings(nextSettings);

      const loadedItems = itemsRes.items || [];
      setItems(loadedItems);
      setSavedOrderIds(loadedItems.map((it) => it.id));
      syncDraftPositions(loadedItems);

      const avail = itemsRes.available_packages || [];
      setAvailablePackages(avail);
      setSelectedPkgId((prev) => (avail.some((p) => p.id === prev) ? prev : avail[0]?.id || ''));
    } catch (err) {
      onError(errMsg(err, 'Failed to load Home Books settings.'));
    } finally {
      setLoading(false);
    }
  }, [onError, syncDraftPositions]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const currentOrderIds = useMemo(() => items.map((it) => it.id), [items]);

  const hasUnsavedChanges = useMemo(() => {
    const settingsChanged =
      settings.is_enabled !== savedSettings.is_enabled ||
      settings.badge !== savedSettings.badge ||
      settings.heading !== savedSettings.heading ||
      settings.description !== savedSettings.description ||
      settings.cta_label !== savedSettings.cta_label ||
      settings.cta_url !== savedSettings.cta_url;

    const orderChanged =
      currentOrderIds.length !== savedOrderIds.length ||
      currentOrderIds.some((id, idx) => id !== savedOrderIds[idx]);

    return settingsChanged || orderChanged;
  }, [settings, savedSettings, currentOrderIds, savedOrderIds]);

  useEffect(() => {
    if (!hasUnsavedChanges) return;
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [hasUnsavedChanges]);

  const hiddenItems = useMemo(() => items.filter((it) => !it.is_visible), [items]);
  const visiblePreviewPackages = useMemo(
    () => items.filter((it) => it.is_visible).map((it) => it.package),
    [items],
  );

  const moveItemLocally = (fromIndex: number, toIndex: number) => {
    if (toIndex < 0 || toIndex >= items.length || fromIndex === toIndex) return;
    const next = [...items];
    const [moved] = next.splice(fromIndex, 1);
    next.splice(toIndex, 0, moved);
    const renumbered = next.map((it, idx) => ({ ...it, position: idx + 1 }));
    setItems(renumbered);
    syncDraftPositions(renumbered);
  };

  const handleNumberMove = (itemId: string, rawValue: string) => {
    const parsed = parseInt(rawValue, 10);
    const currentIndex = items.findIndex((it) => it.id === itemId);
    if (currentIndex === -1) return;
    if (Number.isNaN(parsed) || parsed < 1 || parsed > items.length) {
      setPositionDrafts((prev) => ({ ...prev, [itemId]: String(currentIndex + 1) }));
      return;
    }
    moveItemLocally(currentIndex, parsed - 1);
  };

  const handleAddPackage = async () => {
    if (!selectedPkgId) return;
    try {
      setAdding(true);
      const res = await apiClient.post<{ items: ShowcaseAdminItem[] }>(
        '/api/admin/books/landing-showcase/items/',
        { package_id: selectedPkgId },
      );
      const nextItems = res.items || [];
      setItems(nextItems);
      setSavedOrderIds(nextItems.map((it) => it.id));
      syncDraftPositions(nextItems);
      setAvailablePackages((prev) => {
        const filtered = prev.filter((p) => p.id !== selectedPkgId);
        setSelectedPkgId(filtered[0]?.id || '');
        return filtered;
      });
      onSuccess('Package added to Home Books at position ' + nextItems.length + '.');
    } catch (err) {
      onError(errMsg(err, 'Failed to add package.'));
    } finally {
      setAdding(false);
    }
  };

  const handleRemoveItem = async (item: ShowcaseAdminItem) => {
    try {
      const res = await apiClient.delete<{ items: ShowcaseAdminItem[] }>(
        `/api/admin/books/landing-showcase/items/${item.id}/`,
      );
      const nextItems = res.items || [];
      setItems(nextItems);
      setSavedOrderIds(nextItems.map((it) => it.id));
      syncDraftPositions(nextItems);
      if (item.package.is_published) {
        setAvailablePackages((prev) => [...prev, item.package]);
        setSelectedPkgId((prev) => prev || item.package.id);
      }
      onSuccess(`Removed "${item.package.title}" from Home Books.`);
    } catch (err) {
      onError(errMsg(err, 'Failed to remove package.'));
    }
  };

  const handleSave = async () => {
    try {
      setSaving(true);
      const orderChanged =
        currentOrderIds.length !== savedOrderIds.length ||
        currentOrderIds.some((id, idx) => id !== savedOrderIds[idx]);

      const settingsPromise = apiClient.put<LandingShowcaseSettingsData>(
        '/api/admin/books/landing-showcase/settings/',
        settings,
      );

      const reorderPromise = orderChanged
        ? apiClient.post<{ items: ShowcaseAdminItem[] }>(
            '/api/admin/books/landing-showcase/items/reorder/',
            { ordered_ids: currentOrderIds },
          )
        : Promise.resolve(null);

      const [savedSettingsRes, reorderRes] = await Promise.all([settingsPromise, reorderPromise]);

      const nextSettings: LandingShowcaseSettingsData = {
        is_enabled: Boolean(savedSettingsRes.is_enabled),
        badge: savedSettingsRes.badge || '',
        heading: savedSettingsRes.heading || '',
        description: savedSettingsRes.description || '',
        cta_label: savedSettingsRes.cta_label || '',
        cta_url: savedSettingsRes.cta_url || '',
      };
      setSettings(nextSettings);
      setSavedSettings(nextSettings);

      if (reorderRes?.items) {
        setItems(reorderRes.items);
        setSavedOrderIds(reorderRes.items.map((it) => it.id));
        syncDraftPositions(reorderRes.items);
      } else {
        setSavedOrderIds(currentOrderIds);
      }

      onSuccess('Home Books showcase saved and public cache refreshed.');
    } catch (err) {
      onError(errMsg(err, 'Failed to save Home Books showcase.'));
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-12 text-center text-slate-400">
        <Loader2 className="w-7 h-7 animate-spin mx-auto text-indigo-500 mb-3" />
        <p className="text-sm">Loading Home Books showcase...</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Sticky Save + Unsaved Changes Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex items-center gap-3">
          <Toggle
            checked={settings.is_enabled}
            onChange={(val) => setSettings((prev) => ({ ...prev, is_enabled: val }))}
            label={settings.is_enabled ? 'Landing Section Enabled' : 'Landing Section Hidden'}
          />
          {hasUnsavedChanges && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30">
              <AlertTriangle className="w-3.5 h-3.5" />
              Unsaved changes
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={handleSave}
          disabled={saving}
          className={primaryBtn}
        >
          {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
          <span>{saving ? 'Saving...' : 'Save Showcase'}</span>
        </button>
      </div>

      {/* Auto-hide Warnings */}
      {hiddenItems.length > 0 && (
        <div className="rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 space-y-2">
          <div className="flex items-center gap-2 text-amber-300 font-bold text-sm">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>
              {hiddenItems.length} featured {hiddenItems.length === 1 ? 'package is' : 'packages are'} currently hidden from the landing page
            </span>
          </div>
          <ul className="space-y-1 text-xs text-amber-200/90 pl-6 list-disc">
            {hiddenItems.map((it) => (
              <li key={it.id}>
                <strong>{it.package.title}</strong>: {it.hidden_reason || 'Unavailable'}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Column: Section Texts + Featured Packages Order */}
        <div className="lg:col-span-5 space-y-6">
          <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-4">
            <h3 className="text-sm font-bold text-white">Section Texts &amp; CTA</h3>

            <Field label="Badge Text">
              <input
                type="text"
                value={settings.badge}
                onChange={(e) => setSettings((prev) => ({ ...prev, badge: e.target.value }))}
                className={inputClass}
                placeholder="Official Publications"
              />
            </Field>

            <Field label="Heading">
              <input
                type="text"
                value={settings.heading}
                onChange={(e) => setSettings((prev) => ({ ...prev, heading: e.target.value }))}
                className={inputClass}
                placeholder="Study Books & Problem Banks by Ankit Sir"
              />
            </Field>

            <Field label="Description">
              <textarea
                rows={3}
                value={settings.description}
                onChange={(e) => setSettings((prev) => ({ ...prev, description: e.target.value }))}
                className={inputClass}
                placeholder="Section subtitle..."
              />
            </Field>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Field label="Bottom Button Label">
                <input
                  type="text"
                  value={settings.cta_label}
                  onChange={(e) => setSettings((prev) => ({ ...prev, cta_label: e.target.value }))}
                  className={inputClass}
                  placeholder="View All Official Publications"
                />
              </Field>
              <Field label="Bottom Button Link">
                <input
                  type="text"
                  value={settings.cta_url}
                  onChange={(e) => setSettings((prev) => ({ ...prev, cta_url: e.target.value }))}
                  className={inputClass}
                  placeholder="/books"
                />
              </Field>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-white">Featured Packages (1..n Order)</h3>
              <span className="text-xs text-slate-400">{items.length} selected</span>
            </div>

            {/* Add published package picker */}
            <div className="flex items-center gap-2">
              <select
                value={selectedPkgId}
                onChange={(e) => setSelectedPkgId(e.target.value)}
                disabled={availablePackages.length === 0 || adding}
                className={inputClass}
              >
                {availablePackages.length === 0 ? (
                  <option value="">All published packages are featured</option>
                ) : (
                  availablePackages.map((pkg) => (
                    <option key={pkg.id} value={pkg.id}>
                      {pkg.title} (₹{pkg.package_price})
                    </option>
                  ))
                )}
              </select>
              <button
                type="button"
                onClick={handleAddPackage}
                disabled={!selectedPkgId || adding}
                className={primaryBtn}
              >
                {adding ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
                <span>Add</span>
              </button>
            </div>

            {items.length === 0 ? (
              <p className="text-xs text-slate-400 py-6 text-center border border-dashed border-slate-800 rounded-xl">
                No packages featured yet. When empty, the Official Publications section is hidden on the landing page.
              </p>
            ) : (
              <div className="space-y-2">
                {items.map((item, idx) => (
                  <div
                    key={item.id}
                    draggable
                    onDragStart={() => setDraggedId(item.id)}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={() => {
                      if (!draggedId || draggedId === item.id) return;
                      const fromIdx = items.findIndex((it) => it.id === draggedId);
                      if (fromIdx !== -1) moveItemLocally(fromIdx, idx);
                      setDraggedId(null);
                    }}
                    onDragEnd={() => setDraggedId(null)}
                    className={`flex items-center gap-2.5 p-3 rounded-xl border bg-slate-950/70 transition-colors ${
                      draggedId === item.id
                        ? 'border-indigo-500/70 opacity-70'
                        : !item.is_visible
                          ? 'border-amber-500/40'
                          : 'border-slate-800'
                    }`}
                  >
                    <GripVertical className="w-4 h-4 text-slate-500 cursor-grab shrink-0" />

                    <input
                      type="number"
                      min={1}
                      max={items.length}
                      aria-label={`Position for ${item.package.title}`}
                      value={positionDrafts[item.id] ?? String(idx + 1)}
                      onChange={(e) =>
                        setPositionDrafts((prev) => ({ ...prev, [item.id]: e.target.value }))
                      }
                      onBlur={(e) => handleNumberMove(item.id, e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault();
                          handleNumberMove(item.id, (e.target as HTMLInputElement).value);
                        }
                      }}
                      className="w-14 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs font-bold text-center text-white"
                    />

                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-bold text-white truncate">{item.package.title}</p>
                      <p className="text-[11px] text-slate-400">
                        ₹{item.package.package_price}
                        {!item.is_visible && (
                          <span className="ml-2 text-amber-300 font-semibold">
                            • Hidden ({item.hidden_reason})
                          </span>
                        )}
                      </p>
                    </div>

                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        aria-label={`Move ${item.package.title} up`}
                        disabled={idx === 0}
                        onClick={() => moveItemLocally(idx, idx - 1)}
                        className="p-1.5 rounded-lg border border-slate-800 text-slate-300 hover:text-white disabled:opacity-30"
                      >
                        <ArrowUp className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Move ${item.package.title} down`}
                        disabled={idx === items.length - 1}
                        onClick={() => moveItemLocally(idx, idx + 1)}
                        className="p-1.5 rounded-lg border border-slate-800 text-slate-300 hover:text-white disabled:opacity-30"
                      >
                        <ArrowDown className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Remove ${item.package.title}`}
                        onClick={() => handleRemoveItem(item)}
                        className="p-1.5 rounded-lg border border-rose-500/30 text-rose-400 hover:bg-rose-500/10"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Live Preview (Laptop / Mobile) */}
        <div className="lg:col-span-7 rounded-2xl border border-slate-800 bg-slate-900/50 p-5 space-y-4">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div>
              <h3 className="text-sm font-bold text-white">Live Landing Preview</h3>
              <p className="text-xs text-slate-400">
                Shows exactly how Official Publications renders on the home page.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setPreviewDevice('desktop')}
                className={`${ghostBtn} ${
                  previewDevice === 'desktop' ? 'border-indigo-500 text-white bg-indigo-600/20' : ''
                }`}
              >
                <Laptop className="w-4 h-4" />
                <span>Laptop</span>
              </button>
              <button
                type="button"
                onClick={() => setPreviewDevice('mobile')}
                className={`${ghostBtn} ${
                  previewDevice === 'mobile' ? 'border-indigo-500 text-white bg-indigo-600/20' : ''
                }`}
              >
                <Smartphone className="w-4 h-4" />
                <span>Mobile</span>
              </button>
            </div>
          </div>

          <div
            className={`rounded-2xl border border-slate-800 bg-[#040712] p-4 sm:p-6 overflow-auto ${
              previewDevice === 'mobile' ? 'max-w-[390px] mx-auto' : 'w-full'
            }`}
          >
            {!settings.is_enabled ? (
              <div className="py-12 text-center text-xs text-slate-400">
                Section is toggled OFF and will not be shown on the landing page.
              </div>
            ) : visiblePreviewPackages.length === 0 ? (
              <div className="py-12 text-center text-xs text-slate-400">
                No visible packages. The section stays hidden on the landing page until at least one valid published package is featured.
              </div>
            ) : (
              <LandingBooksShowcase
                settings={settings}
                packages={visiblePreviewPackages}
                previewMode={previewDevice}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
