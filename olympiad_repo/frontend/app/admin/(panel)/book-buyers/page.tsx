'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  Download,
  Eye,
  FileSpreadsheet,
  Loader2,
  Printer,
  Search,
  ShoppingBag,
  Users,
} from 'lucide-react';
import { apiClient, ApiError, buildApiUrl } from '@/lib/api-client';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';

interface UnifiedBuyerRow {
  buyer_key: string;
  buyer_name: string;
  buyer_phone: string;
  buyer_email: string;
  buyer_class: string;
  account_type: string;
  student_code: string;
  total_orders: number;
  paid_orders: number;
  total_spend_inr: number;
  books_bought: string[];
  last_order_at: string | null;
}

export default function AdminBookBuyersPage() {
  const [tab, setTab] = useState<'orders' | 'unified'>('orders');
  const [classFilter, setClassFilter] = useState('');
  const [bookFilter, setBookFilter] = useState('');
  const [packageFilter, setPackageFilter] = useState('');
  const [formatFilter, setFormatFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [search, setSearch] = useState('');

  const [classOptions, setClassOptions] = useState<Array<{ id: string; name: string; slug: string }>>([]);
  const [bookOptions, setBookOptions] = useState<Array<{ id: string; title: string; slug: string }>>([]);
  const [packageOptions, setPackageOptions] = useState<Array<{ id: string; title: string; slug: string }>>([]);

  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [cols, setCols] = useState<Array<{ key: string; label: string }>>([]);
  const [rows, setRows] = useState<Array<Record<string, string>>>([]);
  const [count, setCount] = useState(0);
  const [unifiedRows, setUnifiedRows] = useState<UnifiedBuyerRow[]>([]);

  useEffect(() => {
    Promise.all([
      fetch(buildApiUrl('/api/books/all-classes/')).then((r) => (r.ok ? r.json() : [])).catch(() => []),
      apiClient.get<Array<{ id: string; title: string; slug: string }>>('/admin/books/products/').catch(() => []),
      apiClient.get<Array<{ id: string; title: string; slug: string }>>('/admin/books/packages/').catch(() => []),
    ]).then(([cls, bks, pkgs]) => {
      setClassOptions(Array.isArray(cls) ? cls : []);
      setBookOptions(Array.isArray(bks) ? bks : []);
      setPackageOptions(Array.isArray(pkgs) ? pkgs : []);
    });
  }, []);

  const buildFilterQuery = useCallback(
    (extra: Record<string, string> = {}) => {
      const qs = new URLSearchParams();
      if (classFilter) qs.set('class', classFilter);
      if (bookFilter) qs.set('book', bookFilter);
      if (packageFilter) qs.set('package', packageFilter);
      if (formatFilter) qs.set('format', formatFilter);
      if (statusFilter) qs.set('status', statusFilter);
      if (dateFrom) qs.set('date_from', dateFrom);
      if (dateTo) qs.set('date_to', dateTo);
      if (search.trim()) qs.set('search', search.trim());
      Object.entries(extra).forEach(([k, v]) => qs.set(k, v));
      return qs.toString();
    },
    [classFilter, bookFilter, packageFilter, formatFilter, statusFilter, dateFrom, dateTo, search]
  );

  const loadPreview = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      if (tab === 'orders') {
        const res = await apiClient.get<{
          columns: Array<{ key: string; label: string }>;
          results: Array<Record<string, string>>;
          count: number;
        }>(`/admin/books/orders/buyers-preview/?${buildFilterQuery({ page: String(page) })}`);
        setCols(res.columns || []);
        setRows(res.results || []);
        setCount(res.count || 0);
      } else {
        const res = await apiClient.get<{ count: number; results: UnifiedBuyerRow[] }>(
          `/admin/books/orders/unified-buyers/?${buildFilterQuery()}`
        );
        setUnifiedRows(res.results || []);
        setCount(res.count || 0);
      }
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to load book buyers.');
    } finally {
      setLoading(false);
    }
  }, [buildFilterQuery, page, tab]);

  useEffect(() => {
    const t = setTimeout(() => {
      loadPreview();
    }, 200);
    return () => clearTimeout(t);
  }, [loadPreview]);

  const xlsxUrl = buildApiUrl(`/api/admin/books/orders/buyers-export/?${buildFilterQuery({ file_format: 'xlsx' })}`);
  const csvUrl = buildApiUrl(`/api/admin/books/orders/buyers-export/?${buildFilterQuery({ file_format: 'csv' })}`);

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-16">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2.5">
            <ShoppingBag className="w-6 h-6 text-amber-400" /> Book Buyers
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Preview, filter, and export book/package buyers (Excel &amp; CSV), or inspect merged Student + Guest buyer profiles.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={loadPreview}
            className="border-slate-700 text-slate-200 h-8 text-xs"
          >
            <Eye className="w-3.5 h-3.5 mr-1" /> Preview
          </Button>
          <a
            href={xlsxUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 px-3 h-8 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" /> Download Excel
          </a>
          <a
            href={csvUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 px-3 h-8 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold"
          >
            <Download className="w-3.5 h-3.5" /> Download CSV
          </a>
          <Button
            size="sm"
            variant="outline"
            onClick={() => window.print()}
            className="border-slate-700 text-slate-200 h-8 text-xs"
          >
            <Printer className="w-3.5 h-3.5 mr-1" /> Print
          </Button>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => {
            setPage(1);
            setTab('orders');
          }}
          className={`px-4 py-2 rounded-xl text-xs font-bold ${
            tab === 'orders' ? 'bg-indigo-600 text-white' : 'bg-slate-900 border border-slate-800 text-slate-400'
          }`}
        >
          Order Rows (Preview = Export)
        </button>
        <button
          type="button"
          onClick={() => setTab('unified')}
          className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold ${
            tab === 'unified' ? 'bg-amber-400 text-slate-950' : 'bg-slate-900 border border-slate-800 text-slate-400'
          }`}
        >
          <Users className="w-3.5 h-3.5" /> Unified Buyers (Merged Phone/Email)
        </button>
      </div>

      {/* Filters */}
      <Card className="p-4 bg-slate-900 border-slate-800 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
        <div className="relative">
          <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setPage(1);
              setSearch(e.target.value);
            }}
            placeholder="Search name, phone, email, invoice..."
            className="w-full h-9 pl-9 pr-3 rounded-lg bg-slate-950 border border-slate-800 text-slate-100 placeholder-slate-500"
          />
        </div>

        <select
          value={classFilter}
          onChange={(e) => {
            setPage(1);
            setClassFilter(e.target.value);
          }}
          className="h-9 px-3 rounded-lg bg-slate-950 border border-slate-800 text-slate-200"
        >
          <option value="">All Classes</option>
          {classOptions.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>

        <select
          value={bookFilter}
          onChange={(e) => {
            setPage(1);
            setBookFilter(e.target.value);
          }}
          className="h-9 px-3 rounded-lg bg-slate-950 border border-slate-800 text-slate-200"
        >
          <option value="">All Books</option>
          {bookOptions.map((b) => (
            <option key={b.id} value={b.slug}>
              {b.title}
            </option>
          ))}
        </select>

        <select
          value={packageFilter}
          onChange={(e) => {
            setPage(1);
            setPackageFilter(e.target.value);
          }}
          className="h-9 px-3 rounded-lg bg-slate-950 border border-slate-800 text-slate-200"
        >
          <option value="">All Packages</option>
          {packageOptions.map((p) => (
            <option key={p.id} value={p.slug}>
              {p.title}
            </option>
          ))}
        </select>

        <select
          value={formatFilter}
          onChange={(e) => {
            setPage(1);
            setFormatFilter(e.target.value);
          }}
          className="h-9 px-3 rounded-lg bg-slate-950 border border-slate-800 text-slate-200"
        >
          <option value="">All Formats</option>
          <option value="DIGITAL">Digital PDF</option>
          <option value="HARDCOPY">Hardcopy</option>
        </select>

        <select
          value={statusFilter}
          onChange={(e) => {
            setPage(1);
            setStatusFilter(e.target.value);
          }}
          className="h-9 px-3 rounded-lg bg-slate-950 border border-slate-800 text-slate-200"
        >
          <option value="">All Statuses</option>
          <option value="PAID">Paid</option>
          <option value="CREATED">Created</option>
          <option value="FAILED">Failed</option>
          <option value="REFUNDED">Refunded</option>
        </select>

        <input
          type="date"
          value={dateFrom}
          onChange={(e) => {
            setPage(1);
            setDateFrom(e.target.value);
          }}
          className="h-9 px-3 rounded-lg bg-slate-950 border border-slate-800 text-slate-200"
        />
        <input
          type="date"
          value={dateTo}
          onChange={(e) => {
            setPage(1);
            setDateTo(e.target.value);
          }}
          className="h-9 px-3 rounded-lg bg-slate-950 border border-slate-800 text-slate-200"
        />
      </Card>

      {errorMsg && (
        <div className="p-3 rounded-xl bg-rose-950/40 border border-rose-800 text-xs text-rose-300">{errorMsg}</div>
      )}

      <Card className="bg-slate-900 border-slate-800 overflow-hidden">
        {loading ? (
          <div className="p-12 text-center text-xs text-slate-400">
            <Loader2 className="w-6 h-6 animate-spin mx-auto mb-2 text-amber-400" /> Loading buyers...
          </div>
        ) : tab === 'orders' ? (
          <>
            <div className="overflow-x-auto max-h-[540px]">
              <table className="w-full text-left text-[11px] border-collapse">
                <thead className="bg-slate-950 text-slate-300 sticky top-0">
                  <tr>
                    {cols.map((c) => (
                      <th key={c.key} className="px-3 py-2.5 border-b border-slate-800 whitespace-nowrap font-bold">
                        {c.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {rows.length === 0 ? (
                    <tr>
                      <td colSpan={Math.max(1, cols.length)} className="p-8 text-center text-slate-400">
                        No matching book orders found.
                      </td>
                    </tr>
                  ) : (
                    rows.map((row, idx) => (
                      <tr key={idx} className="hover:bg-slate-800/30">
                        {cols.map((c) => (
                          <td key={c.key} className="px-3 py-2 text-slate-200 whitespace-nowrap">
                            {row[c.key] || '—'}
                          </td>
                        ))}
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
            <div className="px-4 py-2.5 border-t border-slate-800 flex items-center justify-between text-xs text-slate-400">
              <span>
                Page {page} of {Math.max(1, Math.ceil(count / 20))} ({count} rows)
              </span>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="border-slate-800 text-slate-200 h-7 px-2"
                >
                  Prev
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page * 20 >= count}
                  onClick={() => setPage((p) => p + 1)}
                  className="border-slate-800 text-slate-200 h-7 px-2"
                >
                  Next
                </Button>
              </div>
            </div>
          </>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead className="bg-slate-950 text-slate-300">
                <tr>
                  <th className="px-4 py-3 border-b border-slate-800">Buyer</th>
                  <th className="px-4 py-3 border-b border-slate-800">Class</th>
                  <th className="px-4 py-3 border-b border-slate-800">Account</th>
                  <th className="px-4 py-3 border-b border-slate-800">Orders</th>
                  <th className="px-4 py-3 border-b border-slate-800">Total Spend</th>
                  <th className="px-4 py-3 border-b border-slate-800">Books Bought</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {unifiedRows.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="p-8 text-center text-slate-400">
                      No matching buyers found.
                    </td>
                  </tr>
                ) : (
                  unifiedRows.map((u) => (
                    <tr key={u.buyer_key} className="hover:bg-slate-800/30">
                      <td className="px-4 py-3">
                        <div className="font-bold text-white">{u.buyer_name}</div>
                        <div className="text-[11px] text-slate-400">
                          {u.buyer_phone} · {u.buyer_email}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-slate-300">{u.buyer_class || '—'}</td>
                      <td className="px-4 py-3">
                        <Badge variant={u.account_type === 'Student' ? 'emerald' : 'slate'}>
                          {u.account_type}
                          {u.student_code ? ` (${u.student_code})` : ''}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-slate-200">
                        {u.paid_orders} paid / {u.total_orders} total
                      </td>
                      <td className="px-4 py-3 font-bold text-emerald-400">₹{u.total_spend_inr.toFixed(2)}</td>
                      <td className="px-4 py-3 text-slate-300 max-w-xs truncate">
                        {u.books_bought.join(', ') || '—'}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
