import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Download,
  FileText,
  History,
  Loader2,
  RefreshCw,
  Trash2,
  X,
} from 'lucide-react';
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiClient } from '../services/apiClient';

const EVENT_TYPE_LABELS = {
  app_start: 'Mở ứng dụng',
  app_stop: 'Đóng ứng dụng',
  app_end: 'Đóng ứng dụng',
  blocked_app: 'Chặn ứng dụng',
  app_blocked: 'Chặn ứng dụng',
  domain_query: 'Truy cập web',
  domain_visit: 'Truy cập web',
  blocked_domain: 'Chặn trang web',
  domain_blocked: 'Chặn trang web',
  quota_warning: 'Nhắc sắp hết giờ',
  idle_start: 'Máy nghỉ',
  locked: 'Khóa máy',
  unlock_request: 'Bé gửi lời nhắn',
  override_granted: 'Bố/Mẹ thêm giờ',
};

const EVENT_FILTER_OPTIONS = [
  { value: 'all', label: 'Tất cả hoạt động' },
  { value: 'app_start', label: 'Mở ứng dụng' },
  { value: 'domain_query', label: 'Truy cập web' },
  { value: 'blocked_domain', label: 'Chặn trang web' },
  { value: 'blocked_app', label: 'Chặn ứng dụng' },
  { value: 'locked', label: 'Khóa máy' },
  { value: 'unlock_request', label: 'Bé gửi lời nhắn' },
  { value: 'override_granted', label: 'Bố/Mẹ thêm giờ' },
];

export default function ReportsAndAudit({ activeChild, activeDevice, auditLogs, onStateChange }) {
  const { report } = activeChild;
  const [subTab, setSubTab] = useState('stats'); // 'stats' | 'logs'

  // Event feed state
  const [events, setEvents] = useState([]);
  const [eventsLoading, setEventsLoading] = useState(false);
  const [eventsError, setEventsError] = useState('');
  const [eventTypeFilter, setEventTypeFilter] = useState('all');

  // Export & Delete state
  const [exportingType, setExportingType] = useState(null);
  const [actionError, setActionError] = useState('');

  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [deleteStep, setDeleteStep] = useState(1);
  const [ackChecked, setAckChecked] = useState(false);
  const [confirmPhrase, setConfirmPhrase] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [deleteFeedback, setDeleteFeedback] = useState(null);

  useEffect(() => {
    setDeleteFeedback(null);
    setActionError('');
    setDeleteModalOpen(false);
  }, [activeChild.id]);

  const loadEvents = useCallback(async () => {
    setEventsLoading(true);
    setEventsError('');
    try {
      const res = await apiClient.getEvents({
        childId: activeChild.id,
        type: eventTypeFilter,
        pageSize: 30,
      });
      setEvents(Array.isArray(res?.events) ? res.events : []);
    } catch (err) {
      setEventsError(err.message || 'Không tải được nhật ký hoạt động.');
    } finally {
      setEventsLoading(false);
    }
  }, [activeChild.id, eventTypeFilter]);

  useEffect(() => {
    loadEvents();
  }, [loadEvents]);

  const handleExport = async (kind) => {
    setActionError('');
    setExportingType(kind);
    try {
      if (kind === 'csv') {
        await apiClient.exportReportCsv(activeChild.id, activeChild);
      } else {
        await apiClient.exportReportPdf(activeChild.id, activeChild);
      }
    } catch (err) {
      setActionError(err.message || `Không xuất được tệp ${kind.toUpperCase()}.`);
    } finally {
      setExportingType(null);
    }
  };

  const openDeleteModal = () => {
    setActionError('');
    setDeleteStep(1);
    setAckChecked(false);
    setConfirmPhrase('');
    setDeleteModalOpen(true);
  };

  const handleConfirmDelete = async (e) => {
    e.preventDefault();
    if (confirmPhrase.trim() !== 'XOA DU LIEU') return;
    setDeleting(true);
    setActionError('');
    try {
      const res = await apiClient.deleteChildData(activeChild.id, activeDevice?.id || '');
      if (res.state) onStateChange(res.state);
      setEvents([]);
      setDeleteModalOpen(false);
      setDeleteFeedback(`Đã xóa toàn bộ lịch sử hoạt động của ${activeChild.name}.`);
    } catch (err) {
      setActionError(err.message || 'Không thể xóa dữ liệu lúc này.');
      setDeleteModalOpen(false);
    } finally {
      setDeleting(false);
    }
  };

  const maxAppMin = report.topApps.length > 0 ? Math.max(1, report.topApps[0].minutes) : 1;
  const maxDomMin = report.topDomains.length > 0 ? Math.max(1, report.topDomains[0].minutes) : 1;

  return (
    <div className="space-y-5">
      {/* Top Bar: 2 Clean Sub-Tabs (Thống kê | Nhật ký) + Context Action */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex p-1.5 rounded-2xl bg-white border-2 border-amber-200 shadow-2xs">
          <button
            type="button"
            onClick={() => setSubTab('stats')}
            className={`inline-flex items-center gap-2 px-5 py-2 rounded-xl text-sm font-black transition-all ${
              subTab === 'stats'
                ? 'bg-purple-600 text-white shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <BarChart3 className="w-4 h-4" />
            <span>Thống kê</span>
          </button>

          <button
            type="button"
            onClick={() => setSubTab('logs')}
            className={`inline-flex items-center gap-2 px-5 py-2 rounded-xl text-sm font-black transition-all ${
              subTab === 'logs'
                ? 'bg-purple-600 text-white shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <History className="w-4 h-4" />
            <span>Nhật ký</span>
          </button>
        </div>

        {subTab === 'stats' ? (
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={exportingType !== null}
              onClick={() => handleExport('csv')}
              className="btn-toy inline-flex items-center gap-1.5 px-4 py-2 bg-emerald-500 hover:bg-emerald-600 border-emerald-700 disabled:opacity-60 text-white text-xs sm:text-sm"
            >
              {exportingType === 'csv' ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Download className="w-4 h-4" />
              )}
              <span>Xuất CSV</span>
            </button>

            <button
              type="button"
              disabled={exportingType !== null}
              onClick={() => handleExport('pdf')}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-2xl bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 text-xs sm:text-sm font-extrabold transition-colors"
              title="Xuất PDF"
            >
              {exportingType === 'pdf' ? (
                <Loader2 className="w-4 h-4 animate-spin text-sky-600" />
              ) : (
                <FileText className="w-4 h-4 text-sky-600" />
              )}
              <span>PDF</span>
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={openDeleteModal}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-2xl bg-white border border-rose-200 hover:bg-rose-50 text-rose-700 text-xs sm:text-sm font-extrabold transition-colors"
          >
            <Trash2 className="w-4 h-4" />
            <span>Xóa dữ liệu</span>
          </button>
        )}
      </div>

      {actionError && (
        <div
          role="alert"
          className="rounded-2xl border border-rose-300 bg-rose-50 px-4 py-3 text-xs sm:text-sm font-bold text-rose-900 flex items-center justify-between gap-2"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
            <span>{actionError}</span>
          </div>
          <button type="button" onClick={() => setActionError('')} className="opacity-60 hover:opacity-100">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {deleteFeedback && (
        <div
          role="status"
          className="rounded-2xl border border-emerald-300 bg-emerald-50 px-4 py-3 text-xs sm:text-sm font-bold text-emerald-950 flex items-center justify-between gap-2"
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            <span>{deleteFeedback}</span>
          </div>
          <button type="button" onClick={() => setDeleteFeedback(null)} className="opacity-60 hover:opacity-100">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* SUB-TAB 1: THỐNG KÊ */}
      {subTab === 'stats' && (
        <div className="space-y-5">
          {/* 7-Day Usage Chart */}
          <section className="bg-white border-2 border-amber-200 rounded-3xl shadow-storybook p-5 sm:p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h1 className="text-lg sm:text-xl font-black text-slate-900">
                  7 ngày qua của {activeChild.name}
                </h1>
                <p className="text-xs font-semibold text-slate-500 mt-0.5">
                  Đã chặn {report.blockedCountWeek} lượt truy cập chưa phù hợp trong tuần.
                </p>
              </div>
              <div className="flex items-center gap-3 text-xs font-bold text-slate-600">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-3 h-3 rounded-sm bg-sky-500 inline-block" />
                  Đã dùng
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-4 h-0.5 bg-amber-500 inline-block" />
                  Hạn mức
                </span>
              </div>
            </div>

            {!report.dailyUsage || report.dailyUsage.length === 0 ? (
              <div className="h-44 sm:h-52 w-full rounded-2xl border-2 border-dashed border-amber-200 bg-amber-50/40 flex flex-col items-center justify-center text-center px-4 space-y-1.5">
                <BarChart3 className="w-7 h-7 text-amber-400" />
                <p className="text-xs sm:text-sm font-extrabold text-slate-700">
                  Chưa có dữ liệu thời gian dùng máy trong 7 ngày qua.
                </p>
                <p className="text-xs font-semibold text-slate-500">
                  Biểu đồ sẽ hiển thị khi máy tính của {activeChild.name} bắt đầu gửi nhật ký hoạt động.
                </p>
              </div>
            ) : (
              <div className="h-60 sm:h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart
                    data={report.dailyUsage}
                    margin={{ top: 10, right: 8, left: -16, bottom: 0 }}
                  >
                    <CartesianGrid strokeDasharray="4 4" stroke="#F1F5F9" />
                    <XAxis dataKey="day" tick={{ fontSize: 12, fontWeight: 700, fill: '#475569' }} />
                    <YAxis tick={{ fontSize: 12, fontWeight: 700, fill: '#475569' }} unit="p" />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#FFFFFF',
                        borderRadius: '14px',
                        border: '1px solid #FDE68A',
                        fontSize: '12px',
                        fontWeight: 700,
                      }}
                    />
                    <Bar
                      dataKey="minutes"
                      name="Đã dùng (phút)"
                      fill="#0EA5E9"
                      radius={[8, 8, 0, 0]}
                      maxBarSize={38}
                    />
                    <Line
                      type="monotone"
                      dataKey="limit"
                      name="Hạn mức (phút)"
                      stroke="#F59E0B"
                      strokeWidth={2.5}
                      strokeDasharray="5 4"
                      dot={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            )}
          </section>

          {/* Top Apps & Top Domains Side-by-Side */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <section className="bg-white border-2 border-sky-200/80 rounded-3xl shadow-storybook p-5 space-y-3.5">
              <h2 className="text-base font-black text-slate-900">Ứng dụng dùng nhiều</h2>

              {report.topApps.length === 0 ? (
                <p className="text-xs sm:text-sm font-semibold text-slate-400 py-6 text-center">
                  Chưa có dữ liệu ứng dụng.
                </p>
              ) : (
                <div className="space-y-3">
                  {report.topApps.slice(0, 6).map((item) => (
                    <div key={item.name} className="space-y-1">
                      <div className="flex items-center justify-between text-xs sm:text-sm">
                        <span className="font-extrabold text-slate-800 truncate">{item.name}</span>
                        <span className="font-black text-slate-700 shrink-0 ml-2">
                          {item.minutes}p
                        </span>
                      </div>
                      <div className="w-full h-2 bg-sky-100 rounded-full overflow-hidden">
                        <div
                          className="h-full bg-sky-500 rounded-full"
                          style={{ width: `${Math.round((item.minutes / maxAppMin) * 100)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="bg-white border-2 border-emerald-200/80 rounded-3xl shadow-storybook p-5 space-y-3.5">
              <h2 className="text-base font-black text-slate-900">Trang web ghé thăm</h2>

              {report.topDomains.length === 0 ? (
                <p className="text-xs sm:text-sm font-semibold text-slate-400 py-6 text-center">
                  Chưa có dữ liệu trang web.
                </p>
              ) : (
                <div className="space-y-3">
                  {report.topDomains.slice(0, 6).map((dom) => (
                    <div key={dom.domain} className="space-y-1">
                      <div className="flex items-center justify-between text-xs sm:text-sm">
                        <code className="font-mono font-extrabold text-slate-800 truncate">
                          {dom.domain}
                        </code>
                        <span className="font-black text-slate-700 shrink-0 ml-2">
                          {dom.unit === 'queries' ? `${dom.minutes} lượt` : `${dom.minutes}p`}
                        </span>
                      </div>
                      <div className="w-full h-2 bg-emerald-100 rounded-full overflow-hidden">
                        <div
                          className="h-full bg-emerald-500 rounded-full"
                          style={{ width: `${Math.round((dom.minutes / maxDomMin) * 100)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        </div>
      )}

      {/* SUB-TAB 2: NHẬT KÝ */}
      {subTab === 'logs' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* Recent Activity Timeline */}
          <section className="bg-white border-2 border-amber-200 rounded-3xl shadow-storybook p-5 space-y-4">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <h2 className="text-base font-black text-slate-900">Hoạt động trên máy</h2>
              <div className="flex items-center gap-1.5">
                <select
                  value={eventTypeFilter}
                  onChange={(e) => setEventTypeFilter(e.target.value)}
                  aria-label="Lọc hoạt động"
                  className="rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-bold text-slate-700 focus:outline-none focus:ring-2 focus:ring-sky-400"
                >
                  {EVENT_FILTER_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={loadEvents}
                  disabled={eventsLoading}
                  title="Tải lại"
                  className="p-1.5 rounded-xl border border-slate-200 text-slate-500 hover:text-sky-700 hover:bg-slate-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${eventsLoading ? 'animate-spin' : ''}`} />
                </button>
              </div>
            </div>

            {eventsLoading ? (
              <div className="py-8 text-center text-xs font-bold text-slate-500 flex items-center justify-center gap-2">
                <Loader2 className="w-4 h-4 animate-spin text-sky-600" />
                <span>Đang tải...</span>
              </div>
            ) : eventsError ? (
              <p className="py-6 text-center text-xs font-bold text-rose-600">{eventsError}</p>
            ) : events.length === 0 ? (
              <p className="py-8 text-center text-xs sm:text-sm font-semibold text-slate-400">
                Chưa có hoạt động nào.
              </p>
            ) : (
              <div className="divide-y divide-slate-100 max-h-96 overflow-y-auto pr-1">
                {events.map((ev, idx) => {
                  const isBlocked =
                    ev.type === 'app_blocked' ||
                    ev.type === 'domain_blocked' ||
                    ev.type === 'blocked_app' ||
                    ev.type === 'blocked_domain' ||
                    ev.type === 'locked';
                  const label = EVENT_TYPE_LABELS[ev.type] || ev.type;
                  const tsText =
                    typeof ev.ts === 'number'
                      ? new Date(ev.ts * 1000).toLocaleTimeString('vi-VN', {
                          hour: '2-digit',
                          minute: '2-digit',
                        })
                      : String(ev.ts || '').slice(0, 16);

                  return (
                    <div
                      key={ev.event_id || ev.id || idx}
                      className="py-2.5 flex items-center justify-between gap-2 text-xs"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span
                          className={`px-2 py-0.5 rounded-full font-extrabold shrink-0 ${
                            isBlocked
                              ? 'bg-rose-100 text-rose-800'
                              : 'bg-sky-50 text-sky-800'
                          }`}
                        >
                          {label}
                        </span>
                        <span className="font-bold text-slate-800 truncate">{ev.subject}</span>
                      </div>
                      <span className="text-[11px] font-semibold text-slate-400 shrink-0">
                        {tsText}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Clean Changes Timeline (Audit Log) */}
          <section className="bg-white border-2 border-purple-200/80 rounded-3xl shadow-storybook p-5 space-y-4">
            <h2 className="text-base font-black text-slate-900">Lịch sử thay đổi cài đặt</h2>

            {auditLogs.length === 0 ? (
              <p className="py-8 text-center text-xs sm:text-sm font-semibold text-slate-400">
                Chưa có thay đổi cài đặt nào.
              </p>
            ) : (
              <div className="divide-y divide-slate-100 max-h-96 overflow-y-auto pr-1">
                {auditLogs.map((log) => (
                  <div key={log.id} className="py-2.5 space-y-0.5 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-black text-slate-900">{log.actor}</span>
                      <span className="text-[11px] text-slate-400 shrink-0">{log.timestamp}</span>
                    </div>
                    <p className="text-slate-600 font-semibold">
                      <span className="text-slate-400 line-through mr-1">{log.oldValue}</span>
                      <span className="text-slate-400 mr-1">→</span>
                      <span className="text-sky-700 font-bold">{log.newValue}</span>
                    </p>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {/* 2-Step Confirmation Modal for Deleting Child Data */}
      {deleteModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-modal-title"
        >
          <div className="bg-white border-2 border-rose-200 rounded-3xl shadow-2xl w-full max-w-sm p-6 space-y-4 animate-pop-in">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="w-10 h-10 rounded-2xl bg-rose-100 text-rose-600 flex items-center justify-center shrink-0">
                  <AlertTriangle className="w-5 h-5" />
                </div>
                <h3 id="delete-modal-title" className="text-base font-black text-slate-900">
                  Xóa dữ liệu của {activeChild.name}?
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setDeleteModalOpen(false)}
                className="p-1 rounded-xl text-slate-400 hover:bg-slate-100"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {deleteStep === 1 ? (
              <div className="space-y-4">
                <p className="text-xs sm:text-sm font-semibold text-slate-600">
                  Toàn bộ biểu đồ thống kê và nhật ký hoạt động 7 ngày của {activeChild.name} sẽ bị xóa vĩnh viễn.
                </p>

                <label className="flex items-start gap-2 text-xs font-bold text-slate-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={ackChecked}
                    onChange={(e) => setAckChecked(e.target.checked)}
                    className="mt-0.5 rounded border-slate-300 text-rose-600"
                  />
                  <span>Tôi đồng ý xóa lịch sử hoạt động này.</span>
                </label>

                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setDeleteModalOpen(false)}
                    className="px-4 py-2 rounded-2xl border border-slate-200 text-slate-700 text-xs sm:text-sm font-bold"
                  >
                    Hủy
                  </button>
                  <button
                    type="button"
                    disabled={!ackChecked}
                    onClick={() => setDeleteStep(2)}
                    className="btn-toy px-4 py-2 bg-rose-500 hover:bg-rose-600 border-rose-700 disabled:opacity-40 text-white text-xs sm:text-sm"
                  >
                    Tiếp tục
                  </button>
                </div>
              </div>
            ) : (
              <form onSubmit={handleConfirmDelete} className="space-y-4">
                <div>
                  <label className="block text-xs font-extrabold text-slate-700 mb-1.5">
                    Nhập <code className="font-mono font-black text-rose-600">XOA DU LIEU</code> để xác nhận:
                  </label>
                  <input
                    type="text"
                    required
                    value={confirmPhrase}
                    onChange={(e) => setConfirmPhrase(e.target.value)}
                    placeholder="XOA DU LIEU"
                    className="w-full rounded-2xl border-2 border-slate-200 px-3.5 py-2 text-sm font-mono font-bold focus:outline-none focus:ring-2 focus:ring-rose-500"
                  />
                </div>

                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setDeleteModalOpen(false)}
                    className="px-4 py-2 rounded-2xl border border-slate-200 text-slate-700 text-xs sm:text-sm font-bold"
                  >
                    Hủy
                  </button>
                  <button
                    type="submit"
                    disabled={deleting || confirmPhrase.trim() !== 'XOA DU LIEU'}
                    className="btn-toy inline-flex items-center gap-1.5 px-4 py-2 bg-rose-500 hover:bg-rose-600 border-rose-700 disabled:opacity-40 text-white text-xs sm:text-sm"
                  >
                    {deleting && <Loader2 className="w-4 h-4 animate-spin" />}
                    <span>Xóa ngay</span>
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
