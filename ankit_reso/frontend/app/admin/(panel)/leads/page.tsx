'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  Download,
  Eye,
  FileSpreadsheet,
  Loader2,
  RefreshCw,
  Save,
  Search,
  Settings,
  Trash2,
  UserPlus,
  X,
} from 'lucide-react';
import { apiClient, buildApiUrl } from '@/lib/api-client';
import {
  Field,
  Notice,
  PageHeader,
  Pill,
  Toggle,
  errMsg,
  ghostBtn,
  inputClass,
  primaryBtn,
  useNotice,
} from '@/components/admin/ui';

interface LeadRecord {
  id: string;
  name: string;
  phone: string;
  email: string;
  class_display: string;
  city: string;
  interest: string;
  source_page: string;
  utm_source: string;
  utm_medium: string;
  utm_campaign: string;
  consent_given: boolean;
  consent_at: string | null;
  is_converted: boolean;
  converted_status: string;
  converted_user_email: string;
  converted_order_id: string;
  visitor_id: string;
  created_at: string;
  last_seen: string;
}

interface LeadTimelineEvent {
  id: string;
  event_type: string;
  path: string;
  entity_type: string;
  entity_id: string;
  created_at: string;
}

interface LeadSettingsData {
  is_enabled: boolean;
  delay_seconds: number;
  reask_days: number;
  retention_days: number;
  interest_options: string[];
}

export default function AdminVisitorLeadsPage() {
  const { notice, success, error, clear } = useNotice();
  const [tab, setTab] = useState<'leads' | 'settings'>('leads');

  // Leads state
  const [leads, setLeads] = useState<LeadRecord[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [convertedCount, setConvertedCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState<'xlsx' | 'csv' | null>(null);

  // Filters
  const [search, setSearch] = useState('');
  const [classFilter, setClassFilter] = useState('');
  const [interestFilter, setInterestFilter] = useState('');
  const [cityFilter, setCityFilter] = useState('');
  const [convertedFilter, setConvertedFilter] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [classOptions, setClassOptions] = useState<Array<{ id: string; name: string; slug: string }>>([]);

  // Detail modal
  const [detailLoading, setDetailLoading] = useState(false);
  const [selectedLead, setSelectedLead] = useState<LeadRecord | null>(null);
  const [timeline, setTimeline] = useState<LeadTimelineEvent[]>([]);

  // Settings state
  const [settings, setSettings] = useState<LeadSettingsData>({
    is_enabled: true,
    delay_seconds: 8,
    reask_days: 3,
    retention_days: 365,
    interest_options: ['Books', 'Courses', 'Both', 'Not sure'],
  });
  const [interestsInput, setInterestsInput] = useState('Books, Courses, Both, Not sure');
  const [savingSettings, setSavingSettings] = useState(false);
  const [purging, setPurging] = useState(false);

  const queryString = useMemo(() => {
    const p = new URLSearchParams();
    if (search.trim()) p.set('search', search.trim());
    if (classFilter) p.set('class', classFilter);
    if (interestFilter) p.set('interest', interestFilter);
    if (cityFilter.trim()) p.set('city', cityFilter.trim());
    if (convertedFilter) p.set('converted', convertedFilter);
    if (dateFrom) p.set('date_from', dateFrom);
    if (dateTo) p.set('date_to', dateTo);
    return p.toString();
  }, [search, classFilter, interestFilter, cityFilter, convertedFilter, dateFrom, dateTo]);

  const fetchLeads = useCallback(async () => {
    try {
      setLoading(true);
      const url = `/api/admin-panel/leads/${queryString ? `?${queryString}` : ''}`;
      const res = await apiClient.get<{
        results: LeadRecord[];
        total_count: number;
        converted_count: number;
      }>(url);
      setLeads(res.results || []);
      setTotalCount(res.total_count || 0);
      setConvertedCount(res.converted_count || 0);
    } catch (err) {
      error(errMsg(err, 'Failed to load visitor leads.'));
    } finally {
      setLoading(false);
    }
  }, [queryString, error]);

  const fetchSettingsAndClasses = useCallback(async () => {
    try {
      const [cfgRes, clsRes] = await Promise.all([
        apiClient.get<LeadSettingsData>('/api/admin-panel/leads/settings/'),
        apiClient.get<{ classes: Array<{ id: string; name: string; slug: string }> }>('/api/leads/config/'),
      ]);
      setSettings(cfgRes);
      setInterestsInput((cfgRes.interest_options || []).join(', '));
      setClassOptions(clsRes.classes || []);
    } catch {
      // non-fatal
    }
  }, []);

  useEffect(() => {
    fetchSettingsAndClasses();
  }, [fetchSettingsAndClasses]);

  useEffect(() => {
    fetchLeads();
  }, [fetchLeads]);

  const handleExport = async (fmt: 'xlsx' | 'csv') => {
    try {
      setExporting(fmt);
      const sep = queryString ? '&' : '';
      const url = buildApiUrl(`/api/admin-panel/leads/export/?${queryString}${sep}export_format=${fmt}`);
      const resp = await fetch(url, { credentials: 'include' });
      if (!resp.ok) throw new Error('Export failed');
      const blob = await resp.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = objUrl;
      a.download = `visitor_leads.${fmt}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objUrl);
      success(`Downloaded ${fmt.toUpperCase()} export (${leads.length} previewed rows).`);
    } catch (err) {
      error(errMsg(err, 'Failed to export leads.'));
    } finally {
      setExporting(null);
    }
  };

  const openDetail = async (lead: LeadRecord) => {
    setSelectedLead(lead);
    setTimeline([]);
    setDetailLoading(true);
    try {
      const res = await apiClient.get<{ lead: LeadRecord; timeline: LeadTimelineEvent[] }>(
        `/api/admin-panel/leads/${lead.id}/`,
      );
      setSelectedLead(res.lead);
      setTimeline(res.timeline || []);
    } catch (err) {
      error(errMsg(err, 'Failed to load lead timeline.'));
    } finally {
      setDetailLoading(false);
    }
  };

  const handleDeleteLead = async (leadId: string) => {
    try {
      await apiClient.delete(`/api/admin-panel/leads/${leadId}/`);
      setSelectedLead(null);
      success('Lead deleted.');
      fetchLeads();
    } catch (err) {
      error(errMsg(err, 'Failed to delete lead.'));
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsedInterests = interestsInput
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    if (parsedInterests.length === 0) {
      error('Provide at least one interest option.');
      return;
    }
    try {
      setSavingSettings(true);
      const res = await apiClient.put<LeadSettingsData>('/api/admin-panel/leads/settings/', {
        ...settings,
        interest_options: parsedInterests,
      });
      setSettings(res);
      setInterestsInput((res.interest_options || []).join(', '));
      success('Visitor popup settings saved.');
    } catch (err) {
      error(errMsg(err, 'Failed to save popup settings.'));
    } finally {
      setSavingSettings(false);
    }
  };

  const handlePurgeExpired = async () => {
    try {
      setPurging(true);
      const res = await apiClient.post<{ deleted: number }>('/api/admin-panel/leads/purge-expired/', {});
      success(`Retention cleanup complete: ${res.deleted} expired lead(s) removed.`);
      fetchLeads();
    } catch (err) {
      error(errMsg(err, 'Failed to purge expired leads.'));
    } finally {
      setPurging(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        icon={UserPlus}
        title="Visitor Leads"
        description="Manage visitor lead captures, activity timelines, exports, and popup settings."
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setTab('leads')}
              className={tab === 'leads' ? primaryBtn : ghostBtn}
            >
              Leads ({totalCount})
            </button>
            <button
              type="button"
              onClick={() => setTab('settings')}
              className={tab === 'settings' ? primaryBtn : ghostBtn}
            >
              <Settings className="w-4 h-4" />
              <span>Popup Settings</span>
            </button>
          </div>
        }
      />

      {notice && <Notice notice={notice} onClose={clear} />}

      {tab === 'settings' ? (
        <form
          onSubmit={handleSaveSettings}
          className="max-w-2xl rounded-2xl border border-slate-800 bg-slate-900/50 p-6 space-y-5"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-white">Lead Capture Popup &amp; Retention</h2>
            <Toggle
              checked={settings.is_enabled}
              onChange={(val) => setSettings((p) => ({ ...p, is_enabled: val }))}
              label={settings.is_enabled ? 'Popup Enabled' : 'Popup Disabled'}
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Field label="Delay (seconds)">
              <input
                type="number"
                min={0}
                max={300}
                value={settings.delay_seconds}
                onChange={(e) => setSettings((p) => ({ ...p, delay_seconds: Number(e.target.value) }))}
                className={inputClass}
              />
            </Field>
            <Field label="Re-ask after (days)">
              <input
                type="number"
                min={1}
                max={365}
                value={settings.reask_days}
                onChange={(e) => setSettings((p) => ({ ...p, reask_days: Number(e.target.value) }))}
                className={inputClass}
              />
            </Field>
            <Field label="Retention (days)">
              <input
                type="number"
                min={1}
                max={3650}
                value={settings.retention_days}
                onChange={(e) => setSettings((p) => ({ ...p, retention_days: Number(e.target.value) }))}
                className={inputClass}
              />
            </Field>
          </div>

          <Field label="Interest Options (comma-separated)">
            <input
              type="text"
              value={interestsInput}
              onChange={(e) => setInterestsInput(e.target.value)}
              className={inputClass}
              placeholder="Books, Courses, Both, Not sure"
            />
          </Field>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800">
            <button
              type="button"
              onClick={handlePurgeExpired}
              disabled={purging}
              className={ghostBtn}
            >
              {purging ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
              <span>Run Retention Cleanup</span>
            </button>

            <button type="submit" disabled={savingSettings} className={primaryBtn}>
              {savingSettings ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
              <span>Save Settings</span>
            </button>
          </div>
        </form>
      ) : (
        <>
          {/* Summary Pills + Export */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 flex-wrap">
              <Pill tone="indigo">Total: {totalCount}</Pill>
              <Pill tone="green">Converted: {convertedCount}</Pill>
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <button type="button" onClick={fetchLeads} className={ghostBtn}>
                <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
                <span>Refresh</span>
              </button>
              <button
                type="button"
                disabled={exporting !== null}
                onClick={() => handleExport('xlsx')}
                className={primaryBtn}
              >
                {exporting === 'xlsx' ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <FileSpreadsheet className="w-4 h-4" />
                )}
                <span>Export Excel</span>
              </button>
              <button
                type="button"
                disabled={exporting !== null}
                onClick={() => handleExport('csv')}
                className={ghostBtn}
              >
                {exporting === 'csv' ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Download className="w-4 h-4" />
                )}
                <span>Export CSV</span>
              </button>
            </div>
          </div>

          {/* Filters */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 rounded-2xl border border-slate-800 bg-slate-900/50 p-4">
            <div className="relative lg:col-span-2">
              <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search name, phone, email, city..."
                className={`${inputClass} pl-9`}
              />
            </div>
            <select
              value={classFilter}
              onChange={(e) => setClassFilter(e.target.value)}
              className={inputClass}
              aria-label="Filter by class"
            >
              <option value="">All Classes</option>
              {classOptions.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <select
              value={interestFilter}
              onChange={(e) => setInterestFilter(e.target.value)}
              className={inputClass}
              aria-label="Filter by interest"
            >
              <option value="">All Interests</option>
              {(settings.interest_options || []).map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={cityFilter}
              onChange={(e) => setCityFilter(e.target.value)}
              placeholder="City"
              className={inputClass}
            />
            <select
              value={convertedFilter}
              onChange={(e) => setConvertedFilter(e.target.value)}
              className={inputClass}
              aria-label="Filter by conversion"
            >
              <option value="">All Status</option>
              <option value="true">Converted</option>
              <option value="false">Lead Only</option>
            </select>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className={inputClass}
              aria-label="From date"
            />
            <input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className={inputClass}
              aria-label="To date"
            />
          </div>

          {/* Preview Table */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/50 overflow-x-auto">
            {loading && leads.length === 0 ? (
              <div className="p-12 text-center text-slate-400">
                <Loader2 className="w-7 h-7 animate-spin mx-auto text-indigo-500 mb-2" />
                <p className="text-sm">Loading visitor leads...</p>
              </div>
            ) : leads.length === 0 ? (
              <div className="p-12 text-center text-slate-400 text-sm">
                No visitor leads match the current filters.
              </div>
            ) : (
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-950/80 text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="p-3 font-semibold">Name</th>
                    <th className="p-3 font-semibold">Phone</th>
                    <th className="p-3 font-semibold">Email</th>
                    <th className="p-3 font-semibold">Class</th>
                    <th className="p-3 font-semibold">City</th>
                    <th className="p-3 font-semibold">Interest</th>
                    <th className="p-3 font-semibold">Source</th>
                    <th className="p-3 font-semibold">Converted</th>
                    <th className="p-3 font-semibold">Last Seen</th>
                    <th className="p-3 font-semibold text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {leads.map((lead) => (
                    <tr key={lead.id} className="hover:bg-slate-800/30">
                      <td className="p-3 font-semibold text-white">{lead.name}</td>
                      <td className="p-3 font-mono text-slate-200">{lead.phone}</td>
                      <td className="p-3 text-slate-300">{lead.email}</td>
                      <td className="p-3 text-slate-300">{lead.class_display || '—'}</td>
                      <td className="p-3 text-slate-300">{lead.city || '—'}</td>
                      <td className="p-3 text-slate-300">{lead.interest || '—'}</td>
                      <td className="p-3 text-slate-400 max-w-[140px] truncate">{lead.source_page || '/'}</td>
                      <td className="p-3">
                        <Pill tone={lead.is_converted ? 'green' : 'slate'}>
                          {lead.converted_status}
                        </Pill>
                      </td>
                      <td className="p-3 text-slate-400 whitespace-nowrap">
                        {lead.last_seen ? new Date(lead.last_seen).toLocaleDateString('en-IN') : '—'}
                      </td>
                      <td className="p-3 text-right">
                        <button
                          type="button"
                          onClick={() => openDetail(lead)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          <span>Timeline</span>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}

      {/* Detail & Activity Timeline Modal */}
      {selectedLead && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="max-w-2xl w-full max-h-[85vh] rounded-2xl border border-slate-800 bg-slate-900 flex flex-col overflow-hidden shadow-2xl">
            <div className="p-5 border-b border-slate-800 flex items-start justify-between gap-3">
              <div>
                <h3 className="text-base font-bold text-white">{selectedLead.name}</h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  {selectedLead.phone} • {selectedLead.email} • Visitor ID:{' '}
                  <span className="font-mono">{selectedLead.visitor_id || 'N/A'}</span>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedLead(null)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-5 text-xs">
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 rounded-xl bg-slate-950/60 border border-slate-800 p-4">
                <div>
                  <span className="text-slate-500 block">Class</span>
                  <span className="text-white font-semibold">{selectedLead.class_display || '—'}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">City</span>
                  <span className="text-white font-semibold">{selectedLead.city || '—'}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">Interest</span>
                  <span className="text-white font-semibold">{selectedLead.interest || '—'}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">Source Page</span>
                  <span className="text-slate-200">{selectedLead.source_page || '/'}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">UTM</span>
                  <span className="text-slate-200">
                    {[selectedLead.utm_source, selectedLead.utm_medium, selectedLead.utm_campaign]
                      .filter(Boolean)
                      .join(' / ') || '—'}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Converted</span>
                  <span className="text-emerald-300 font-semibold">{selectedLead.converted_status}</span>
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex items-center gap-2 text-sm font-bold text-white">
                  <Activity className="w-4 h-4 text-amber-400" />
                  <span>Linked Activity Timeline</span>
                </div>

                {detailLoading ? (
                  <div className="py-6 text-center text-slate-400">
                    <Loader2 className="w-5 h-5 animate-spin mx-auto" />
                  </div>
                ) : timeline.length === 0 ? (
                  <p className="text-slate-400 py-4">No linked activity events recorded yet.</p>
                ) : (
                  <div className="space-y-2">
                    {timeline.map((ev) => (
                      <div
                        key={ev.id}
                        className="flex items-center justify-between p-3 rounded-xl bg-slate-950/60 border border-slate-800"
                      >
                        <div>
                          <span className="font-bold text-indigo-300">{ev.event_type}</span>
                          <span className="ml-2 text-slate-300">{ev.path}</span>
                        </div>
                        <span className="text-slate-500 whitespace-nowrap">
                          {new Date(ev.created_at).toLocaleString('en-IN')}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="p-4 border-t border-slate-800 flex items-center justify-between">
              <button
                type="button"
                onClick={() => handleDeleteLead(selectedLead.id)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-rose-400 border border-rose-500/30 hover:bg-rose-500/10"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Delete Lead</span>
              </button>
              <button type="button" onClick={() => setSelectedLead(null)} className={ghostBtn}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
