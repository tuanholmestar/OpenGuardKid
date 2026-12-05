import React, { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileText,
  Loader2,
  Shield,
  Trash2,
  X,
} from 'lucide-react';
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiClient } from '../services/apiClient';

export default function ReportsAndAudit({ activeChild, activeDevice, auditLogs, onStateChange }) {
  const { report } = activeChild;

  // 2-step delete confirmation Modal state
  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [deleteStep, setDeleteStep] = useState(1);
  const [ackChecked, setAckChecked] = useState(false);
  const [confirmPhrase, setConfirmPhrase] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [deleteFeedback, setDeleteFeedback] = useState(null);

  const openDeleteModal = () => {
    setDeleteStep(1);
    setAckChecked(false);
    setConfirmPhrase('');
    setDeleteModalOpen(true);
  };

  const handleConfirmDelete = async (e) => {
    e.preventDefault();
    if (confirmPhrase.trim() !== 'XOA DU LIEU') return;
    setDeleting(true);
    try {
      const res = await apiClient.deleteChildData(activeChild.id, activeDevice.id);
      if (res.state) onStateChange(res.state);
      setDeleteModalOpen(false);
      setDeleteFeedback(
        `Đã xóa toàn bộ lịch sử hoạt động của ${activeChild.name} trên OGK-Server và xếp hàng lệnh xóa bộ đệm SQLite trên ${activeDevice.name}.`
      );
    } finally {
      setDeleting(false);
    }
  };

  const maxAppMin = report.topApps.length > 0 ? Math.max(1, report.topApps[0].minutes) : 1;
  const maxDomMin = report.topDomains.length > 0 ? Math.max(1, report.topDomains[0].minutes) : 1;

  return (
    <div className="space-y-6">
      {/* Header & Export / Delete Actions */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">
            Báo cáo &amp; Nhật ký kiểm toán minh bạch
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Thống kê 7 ngày của {activeChild.name} · Tối thiểu dữ liệu (NT2) và minh bạch hai chiều (NT5).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => apiClient.exportReportCsv(activeChild.id)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 text-xs sm:text-sm font-medium shadow-sm transition-colors"
          >
            <Download className="w-4 h-4 text-emerald-600" />
            Xuất báo cáo CSV
          </button>

          <button
            type="button"
            onClick={() => apiClient.exportReportPdf(activeChild.id)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 text-xs sm:text-sm font-medium shadow-sm transition-colors"
          >
            <FileText className="w-4 h-4 text-indigo-600" />
            Xuất báo cáo PDF
          </button>

          <button
            type="button"
            onClick={openDeleteModal}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs sm:text-sm font-semibold shadow-sm transition-colors"
          >
            <Trash2 className="w-4 h-4" />
            Xóa toàn bộ dữ liệu của con tôi
          </button>
        </div>
      </div>

      {/* Delete Feedback Banner */}
      {deleteFeedback && (
        <div
          role="status"
          className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs sm:text-sm text-emerald-900 flex items-start gap-2.5"
        >
          <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
          <div>
            <p className="font-bold">Đã hoàn tất xóa dữ liệu (NT2 &amp; Nghị định 13/2023)</p>
            <p className="mt-0.5">{deleteFeedback}</p>
          </div>
        </div>
      )}

      {/* NT2 Data Minimization Notice */}
      <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-4 text-xs sm:text-sm text-indigo-950 flex items-start gap-3">
        <Shield className="w-5 h-5 text-indigo-600 shrink-0 mt-0.5" />
        <div>
          <strong className="font-semibold">
            Nguyên tắc tối thiểu dữ liệu (NT2 · Tự động xóa sau 90 ngày):
          </strong>{' '}
          Chỉ lưu tên ứng dụng, tên miền cấp 2 (VD: <code>vio.edu.vn</code>), thời lượng và dấu thời gian. Tuyệt đối{' '}
          <strong>không lưu URL đầy đủ</strong>, tiêu đề cửa sổ, gõ phím hay ảnh chụp màn hình.
        </div>
      </div>

      {/* 7-Day Usage Chart (Recharts) */}
      <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
        <div>
          <h2 className="text-base font-bold text-slate-900">
            Thời lượng sử dụng 7 ngày qua (phút/ngày)
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Tổng số lần bị chặn trong tuần: <strong>{report.blockedCountWeek}</strong> lần.
          </p>
        </div>

        <div className="h-64 sm:h-72 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={report.dailyUsage} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis dataKey="day" tick={{ fontSize: 12, fill: '#64748b' }} />
              <YAxis tick={{ fontSize: 12, fill: '#64748b' }} unit="p" />
              <Tooltip
                contentStyle={{
                  borderRadius: '12px',
                  border: '1px solid #e2e8f0',
                  fontSize: '12px',
                }}
              />
              <Legend wrapperStyle={{ fontSize: '12px' }} />
              <Bar
                dataKey="minutes"
                name="Thực tế (phút)"
                fill="#4f46e5"
                radius={[6, 6, 0, 0]}
                maxBarSize={38}
              />
              <Line
                type="monotone"
                dataKey="limit"
                name="Hạn mức ngày (phút)"
                stroke="#f59e0b"
                strokeWidth={2}
                strokeDasharray="5 4"
                dot={{ r: 3 }}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>

      {/* Top 10 Apps & Top 10 Second-Level Domains */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Top 10 Apps */}
        <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-slate-900">
              Top 10 Ứng dụng sử dụng nhiều nhất
            </h2>
            <span className="text-xs text-slate-500">7 ngày qua</span>
          </div>

          {report.topApps.length === 0 ? (
            <p className="text-sm text-slate-500 py-8 text-center">Chưa có dữ liệu ứng dụng.</p>
          ) : (
            <div className="space-y-3">
              {report.topApps.slice(0, 10).map((item, idx) => (
                <div key={item.name} className="space-y-1">
                  <div className="flex items-center justify-between text-xs sm:text-sm">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="w-5 text-xs font-mono text-slate-400">#{idx + 1}</span>
                      <span className="font-medium text-slate-800 truncate">{item.name}</span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-slate-100 text-slate-600 shrink-0">
                        {item.group}
                      </span>
                    </div>
                    <span className="font-semibold text-slate-900 shrink-0 ml-2">
                      {item.minutes} phút
                    </span>
                  </div>
                  <div className="w-full h-1.5 bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-indigo-500 rounded-full"
                      style={{ width: `${Math.round((item.minutes / maxAppMin) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Top 10 Second-Level Domains */}
        <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Top 10 Tên miền cấp 2 (Chỉ tên miền gốc)
              </h2>
              <p className="text-[11px] text-slate-500 mt-0.5">
                Tuân thủ NT2: tuyệt đối không lưu hay hiển thị URL chi tiết.
              </p>
            </div>
            <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 shrink-0">
              NT2 An toàn
            </span>
          </div>

          {report.topDomains.length === 0 ? (
            <p className="text-sm text-slate-500 py-8 text-center">Chưa có dữ liệu tên miền.</p>
          ) : (
            <div className="space-y-3">
              {report.topDomains.slice(0, 10).map((dom, idx) => (
                <div key={dom.domain} className="space-y-1">
                  <div className="flex items-center justify-between text-xs sm:text-sm">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="w-5 text-xs font-mono text-slate-400">#{idx + 1}</span>
                      <code className="font-mono font-medium text-slate-800 truncate">
                        {dom.domain}
                      </code>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-medium shrink-0 ${
                          dom.category === 'Giáo dục'
                            ? 'bg-emerald-50 text-emerald-700'
                            : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {dom.category}
                      </span>
                    </div>
                    <span className="font-semibold text-slate-900 shrink-0 ml-2">
                      {dom.minutes} phút
                    </span>
                  </div>
                  <div className="w-full h-1.5 bg-slate-100 rounded-full overflow-hidden">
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

      {/* Audit Log Table (NT5) */}
      <section className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <div className="p-5 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Nhật ký kiểm toán minh bạch (Audit Log — Nguyên tắc NT5)
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Ghi nhận mọi thay đổi cấu hình: Ai sửa – Lúc nào – Từ IP nào – Giá trị cũ → Giá trị mới. Trẻ được quyền xem cùng nhật ký này.
            </p>
          </div>
          <span className="text-xs font-medium text-slate-500 bg-slate-100 px-2.5 py-1 rounded-lg self-start">
            {auditLogs.length} bản ghi
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs sm:text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th scope="col" className="px-4 py-3">Ai sửa</th>
                <th scope="col" className="px-4 py-3">Lúc nào</th>
                <th scope="col" className="px-4 py-3">Từ IP nào</th>
                <th scope="col" className="px-4 py-3">Giá trị cũ → Giá trị mới</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {auditLogs.map((log) => (
                <tr key={log.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3 font-medium text-slate-900 whitespace-nowrap">
                    {log.actor}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-600 whitespace-nowrap">
                    {log.timestamp}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-500 whitespace-nowrap">
                    {log.ip}
                  </td>
                  <td className="px-4 py-3 text-slate-700">
                    <span className="text-slate-500 line-through mr-1.5">{log.oldValue}</span>
                    <span className="text-slate-400 mr-1.5">→</span>
                    <span className="font-semibold text-indigo-700">{log.newValue}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 2-Step Confirmation Modal for Deleting Child Data */}
      {deleteModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-modal-title"
        >
          <div className="bg-white border border-slate-200 rounded-2xl shadow-xl w-full max-w-md p-5 space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                <div className="w-10 h-10 rounded-xl bg-rose-100 text-rose-600 flex items-center justify-center shrink-0">
                  <AlertTriangle className="w-5 h-5" />
                </div>
                <div>
                  <h3 id="delete-modal-title" className="text-base font-bold text-slate-900">
                    Xóa toàn bộ dữ liệu của {activeChild.name}?
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Xác nhận 2 bước ({deleteStep}/2) · Không thể khôi phục
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setDeleteModalOpen(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {deleteStep === 1 ? (
              <div className="space-y-4">
                <p className="text-xs sm:text-sm text-slate-600 leading-relaxed bg-rose-50/60 border border-rose-200 rounded-xl p-3.5">
                  Hành động này sẽ xóa vĩnh viễn toàn bộ nhật ký sử dụng ứng dụng và tên miền trên máy chủ OGK-Server, đồng thời gửi lệnh xóa bộ đệm cục bộ SQLite trên máy <strong>{activeDevice.name}</strong>.
                </p>

                <label className="flex items-start gap-2.5 text-xs sm:text-sm text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={ackChecked}
                    onChange={(e) => setAckChecked(e.target.checked)}
                    className="mt-0.5 rounded border-slate-300 text-rose-600 focus:ring-rose-500"
                  />
                  <span>
                    Tôi hiểu dữ liệu thống kê 7 ngày của {activeChild.name} sẽ bị xóa đồng thời trên Server và Agent.
                  </span>
                </label>

                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setDeleteModalOpen(false)}
                    className="px-4 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-sm font-medium"
                  >
                    Hủy bỏ
                  </button>
                  <button
                    type="button"
                    disabled={!ackChecked}
                    onClick={() => setDeleteStep(2)}
                    className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 disabled:opacity-40 text-white text-sm font-semibold"
                  >
                    Tiếp tục (Bước 2)
                  </button>
                </div>
              </div>
            ) : (
              <form onSubmit={handleConfirmDelete} className="space-y-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1.5">
                    Nhập chính xác chữ <code className="font-mono font-bold text-rose-600">XOA DU LIEU</code> để xác nhận xóa:
                  </label>
                  <input
                    type="text"
                    required
                    value={confirmPhrase}
                    onChange={(e) => setConfirmPhrase(e.target.value)}
                    placeholder="XOA DU LIEU"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-rose-500"
                  />
                </div>

                <div className="flex justify-between items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setDeleteStep(1)}
                    className="text-xs font-medium text-slate-500 hover:text-slate-700"
                  >
                    ← Quay lại bước 1
                  </button>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => setDeleteModalOpen(false)}
                      className="px-4 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-sm font-medium"
                    >
                      Hủy
                    </button>
                    <button
                      type="submit"
                      disabled={deleting || confirmPhrase.trim() !== 'XOA DU LIEU'}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 disabled:opacity-40 text-white text-sm font-semibold"
                    >
                      {deleting && <Loader2 className="w-4 h-4 animate-spin" />}
                      Xóa vĩnh viễn
                    </button>
                  </div>
                </div>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

