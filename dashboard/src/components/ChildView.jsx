import React, { useState } from 'react';
import { ArrowLeft, CheckCircle2, Clock, Send, ShieldCheck } from 'lucide-react';
import { apiClient } from '../services/apiClient';

export default function ChildView({ activeChild, activeDevice, auditLogs, onBackToParent, onStateChange }) {
  const [reqType, setReqType] = useState('extra_time');
  const [requestedValue, setRequestedValue] = useState('+15 phút');
  const [reason, setReason] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState(null);

  const remaining = Math.max(0, activeChild.dailyLimitMin - activeChild.usedTodayMin);
  const isReal = apiClient.isMockMode === false;

  const handleSubmitRequest = async (e) => {
    e.preventDefault();
    if (!reason.trim()) return;
    setSubmitting(true);
    setFeedback(null);
    try {
      const res = await apiClient.submitChildRequest(
        activeChild.id,
        reqType,
        requestedValue,
        reason
      );
      if (res.state) onStateChange(res.state);
      setReason('');
      setFeedback('Đã gửi yêu cầu tới Bố/Mẹ thành công! Bố/Mẹ sẽ xem ngay ở màn hình Tổng quan.');
    } catch (err) {
      setFeedback(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800">
      <header className="bg-white border-b border-slate-200 sticky top-0 z-20">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-emerald-600 text-white text-sm font-bold flex items-center justify-center">
              {activeChild.name.slice(0, 2).toUpperCase()}
            </div>
            <div>
              <h1 className="text-sm sm:text-base font-bold text-slate-900">
                Xin chào {activeChild.name}!
              </h1>
              <p className="text-[11px] text-slate-500">
                Góc nhìn minh bạch dành cho con (NT1 · NT3 · NT5)
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onBackToParent}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs sm:text-sm font-medium transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            Quay lại Phụ huynh
          </button>
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-4 sm:px-6 py-6 space-y-6">
        {/* NT1: Ứng dụng này ghi nhận gì về em */}
        <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-3">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
              <ShieldCheck className="w-3.5 h-3.5" />
              Nguyên tắc NT1 &amp; NT2
            </span>
            <h2 className="text-base font-bold text-slate-900">
              Ứng dụng này ghi nhận gì về em?
            </h2>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs sm:text-sm">
            <div className="rounded-xl bg-emerald-50/70 border border-emerald-200 p-3.5 space-y-1.5">
              <p className="font-semibold text-emerald-900">Những gì hệ thống CÓ ghi:</p>
              <ul className="list-disc list-inside text-emerald-800 space-y-1">
                <li>Em đã dùng máy bao nhiêu phút hôm nay.</li>
                <li>Tên phần mềm em mở (ví dụ: Scratch, Chrome).</li>
                <li>Tên trang web chính (ví dụ: <code>vio.edu.vn</code>).</li>
              </ul>
            </div>

            <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 space-y-1.5">
              <p className="font-semibold text-slate-900">Những gì hệ thống KHÔNG BAO GIỜ xem:</p>
              <ul className="list-disc list-inside text-slate-600 space-y-1">
                <li>Không đọc tin nhắn, bài viết hay email của em.</li>
                <li>Không chụp ảnh màn hình hay ghi phím bấm.</li>
                <li>Không lưu đường link dài chi tiết em xem.</li>
              </ul>
            </div>
          </div>
        </section>

        {/* Hôm nay em đã dùng gì + NT3 */}
        <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                <Clock className="w-4 h-4 text-indigo-600" />
                Hôm nay em đã dùng gì?
              </h2>
              <p className="text-xs sm:text-sm text-slate-600 mt-1">
                Đã dùng <strong>{activeChild.usedTodayMin}</strong> /{' '}
                <strong>{activeChild.dailyLimitMin} phút</strong> · Còn lại{' '}
                <strong className="text-emerald-600">{remaining} phút</strong>
              </p>
            </div>
            <span className="text-xs font-medium text-indigo-700 bg-indigo-50 px-3 py-1 rounded-lg self-start">
              Máy: {activeDevice?.name || 'Chưa ghép thiết bị'}
            </span>
          </div>

          <div className="border-t border-slate-100 pt-4 space-y-3">
            <h3 className="text-sm font-bold text-slate-900">
              Gửi yêu cầu tới Bố/Mẹ (Nguyên tắc NT3)
            </h3>
            {isReal ? (
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs sm:text-sm text-amber-900 space-y-2">
                <p className="font-semibold">
                  Yêu cầu gửi qua OpenGuardKids Agent trên máy tính của em
                </p>
                <p>
                  Ở chế độ thật, con không gõ yêu cầu ở màn hình web này. Hãy mở tray OpenGuardKids trên máy tính,
                  chọn “Gửi yêu cầu” để nhờ Bố/Mẹ duyệt thêm giờ hoặc báo trang bị chặn nhầm. Chỉ khi Bố/Mẹ đồng ý,
                  quyền truy cập sẽ được cập nhật; nếu từ chối, con vẫn có thể hiểu lý do ở màn hình Tổng quan.
                </p>
              </div>
            ) : (
              <form onSubmit={handleSubmitRequest} className="grid grid-cols-1 sm:grid-cols-12 gap-3">
              <div className="sm:col-span-4">
                <select
                  value={reqType}
                  onChange={(e) => {
                    const nextType = e.target.value;
                    setReqType(nextType);
                    setRequestedValue(nextType === 'extra_time' ? '+15 phút' : 'olm.vn');
                  }}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                >
                  <option value="extra_time">Xin thêm giờ</option>
                  <option value="false_positive">Em nghĩ trang bị chặn nhầm</option>
                </select>
              </div>
              <div className="sm:col-span-3">
                <input
                  type="text"
                  required
                  maxLength={80}
                  value={requestedValue}
                  onChange={(e) => setRequestedValue(e.target.value)}
                  placeholder="VD: +15 phút hoặc olm.vn"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>
              <div className="sm:col-span-3">
                <input
                  type="text"
                  required
                  minLength={3}
                  maxLength={160}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Lý do của em..."
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>
              <div className="sm:col-span-2">
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold"
                >
                  <Send className="w-4 h-4" />
                  Gửi
                </button>
              </div>
            </form>
            )}
            {!isReal && feedback && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs sm:text-sm text-emerald-800 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>{feedback}</span>
              </div>
            )}
          </div>
        </section>

        {/* NT5: Audit Log minh bạch */}
        <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-slate-900">
              Nhật ký thay đổi luật của Bố/Mẹ (NT5)
            </h2>
            <span className="text-xs text-slate-500">Minh bạch hai chiều</span>
          </div>
          <div className="space-y-2">
            {auditLogs.slice(0, 6).map((log) => (
              <div
                key={log.id}
                className="rounded-xl bg-slate-50 border border-slate-100 p-3 text-xs sm:text-sm flex flex-col sm:flex-row sm:items-center justify-between gap-1"
              >
                <div>
                  <strong className="text-slate-800">{log.actor}</strong>:{' '}
                  <span className="text-slate-500">{log.oldValue}</span> →{' '}
                  <strong className="text-indigo-700">{log.newValue}</strong>
                </div>
                <span className="text-[11px] font-mono text-slate-400">{log.timestamp}</span>
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}

