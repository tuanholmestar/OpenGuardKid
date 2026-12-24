import React, { useEffect, useState } from 'react';
import {
  Check,
  Clock,
  Laptop,
  Loader2,
  Lock,
  MessageSquare,
  PauseCircle,
  Plus,
  RefreshCw,
  ShieldAlert,
  Unlock,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react';
import ActivePolicyBanner from '../components/ActivePolicyBanner';
import { apiClient } from '../services/apiClient';

export default function Overview({ activeChild, activeDevice, onOpenPairingModal, onStateChange }) {
  const [deviceStatus, setDeviceStatus] = useState(activeDevice);
  const [syncingStatus, setSyncingStatus] = useState(false);

  const [quickMessage, setQuickMessage] = useState('');
  const [commandLoading, setCommandLoading] = useState(null);
  const [commandFeedback, setCommandFeedback] = useState(null);

  const [replyMap, setReplyMap] = useState({});
  const [requestLoadingId, setRequestLoadingId] = useState(null);

  useEffect(() => {
    setDeviceStatus(activeDevice);
  }, [activeDevice]);

  // Tự động cập nhật trạng thái thiết bị mỗi 10 giây
  useEffect(() => {
    if (!activeDevice?.id) return undefined;
    let cancelled = false;
    const pollStatus = async () => {
      try {
        const latest = await apiClient.getDeviceStatus(activeChild.id, activeDevice.id);
        if (!cancelled && latest) {
          setDeviceStatus(latest);
        }
      } catch {
        // Bỏ qua lỗi tạm thời khi polling nền
      }
    };

    const intervalId = setInterval(pollStatus, 10000);
    return () => {
      cancelled = true;
      clearInterval(intervalId);
    };
  }, [activeChild.id, activeDevice?.id]);

  const handleManualRefresh = async () => {
    if (!activeDevice?.id) return;
    setSyncingStatus(true);
    try {
      const latest = await apiClient.getDeviceStatus(activeChild.id, activeDevice.id);
      if (latest) setDeviceStatus(latest);
    } catch (err) {
      setCommandFeedback({
        tone: 'rose',
        title: 'Không làm mới được trạng thái thiết bị',
        detail: err.message || 'Vui lòng thử lại sau ít giây.',
        time: new Date().toLocaleTimeString('vi-VN'),
      });
    } finally {
      setSyncingStatus(false);
    }
  };

  const handleEmergencyCommand = async (command) => {
    if (!activeDevice?.id) return;
    setCommandLoading(command);
    setCommandFeedback(null);
    try {
      const res = await apiClient.sendEmergencyCommand(
        activeChild.id,
        activeDevice.id,
        command,
        quickMessage
      );
      if (res.state) onStateChange(res.state);
      const tone =
        command === 'lock'
          ? 'rose'
          : command === 'pause_2h'
            ? 'slate'
            : 'emerald';
      setCommandFeedback({
        tone,
        title: res.feedbackTitle,
        detail: res.feedbackDetail,
        time: new Date().toLocaleTimeString('vi-VN'),
      });
      if (command === 'lock') {
        setQuickMessage('');
      }
    } catch (err) {
      setCommandFeedback({
        tone: 'rose',
        title: 'Không gửi được lệnh khẩn',
        detail: err.message,
        time: new Date().toLocaleTimeString('vi-VN'),
      });
    } finally {
      setCommandLoading(null);
    }
  };

  const handleRequestAction = async (reqId, action) => {
    setRequestLoadingId(reqId);
    try {
      const reply = replyMap[reqId] || '';
      const res = await apiClient.respondToRequest(activeChild.id, reqId, action, reply);
      if (res.state) onStateChange(res.state);
    } catch (err) {
      setCommandFeedback({
        tone: 'rose',
        title: 'Lỗi xử lý yêu cầu từ trẻ',
        detail: err.message,
        time: new Date().toLocaleTimeString('vi-VN'),
      });
    } finally {
      setRequestLoadingId(null);
    }
  };

  const pctRaw =
    activeChild.dailyLimitMin > 0
      ? Math.floor((activeChild.usedTodayMin / activeChild.dailyLimitMin) * 100)
      : 100;
  const pctClamped = Math.min(100, Math.max(0, pctRaw));
  const remainingMin = Math.max(0, activeChild.dailyLimitMin - activeChild.usedTodayMin);

  const isMockMode = apiClient.isMockMode;
  const activePolicyId = activeChild.policyMeta?.policyId || '';
  const isPolicyActive =
    typeof activeChild.policyMeta?.isActive === 'boolean'
      ? activeChild.policyMeta.isActive
      : activePolicyId !== 'Chưa kích hoạt';
  const parsedMockVersion = (() => {
    const m = String(activePolicyId).match(/-V(\d+)$/i);
    return m ? Number(m[1]) : null;
  })();
  const activePolicyVersion = activeChild.policyMeta?.version ?? parsedMockVersion ?? null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">
            Tổng quan &amp; Điều khiển khẩn
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Theo dõi thời lượng thực tế và gửi lệnh khẩn cấp tới máy của {activeChild.name} trong vòng dưới 5 giây.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 self-start">
          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold shadow-sm ${
              isMockMode
                ? 'bg-amber-50 border-amber-200 text-amber-800'
                : 'bg-emerald-50 border-emerald-200 text-emerald-700'
            }`}
          >
            <span
              className={`w-2 h-2 rounded-full ${
                isMockMode ? 'bg-amber-500' : 'bg-emerald-500 animate-pulse'
              }`}
            />
            {isMockMode ? 'Mock Mode (Giả lập)' : 'Live Server (Real API)'}
          </span>
          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs text-slate-600 shadow-sm">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            <span>WebSocket khẩn sẵn sàng · NT3 &amp; NT6 bật</span>
          </div>
        </div>
      </div>

      {/* Top Grid: Device Status + Today Screen Time */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Card 1: Device Status (Auto-refresh 10s) */}
        {!deviceStatus ? (
          <section className="bg-white border border-dashed border-slate-300 rounded-xl shadow-sm p-5 flex flex-col items-center justify-center text-center gap-3">
            <div className="w-11 h-11 rounded-2xl bg-indigo-50 text-indigo-600 flex items-center justify-center">
              <Laptop className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Chưa có thiết bị nào được ghép nối
              </h2>
              <p className="text-xs text-slate-500 mt-1 max-w-xs">
                Ghép máy tính Windows của {activeChild.name} bằng mã 8 ký tự để theo dõi trạng thái và gửi lệnh khẩn cấp.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onOpenPairingModal?.(activeChild.id)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs sm:text-sm font-semibold shadow-sm transition-colors"
            >
              <Plus className="w-4 h-4" />
              Ghép thiết bị mới
            </button>
          </section>
        ) : (
        <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 flex flex-col justify-between gap-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Trạng thái thiết bị
                </span>
                {deviceStatus.online ? (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                    <Wifi className="w-3.5 h-3.5" />
                    Online
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-600 border border-slate-200">
                    <WifiOff className="w-3.5 h-3.5" />
                    Offline
                  </span>
                )}
              </div>
              <h2 className="text-lg font-bold text-slate-900 mt-1.5 truncate">
                {deviceStatus.name}
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Hồ sơ: <strong className="text-slate-700">{activeChild.name}</strong> · {deviceStatus.os}
              </p>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {deviceStatus.isLocked ? (
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200">
                  <Lock className="w-3.5 h-3.5" />
                  Đang khóa
                </span>
              ) : deviceStatus.pausedUntil ? (
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200">
                  <PauseCircle className="w-3.5 h-3.5" />
                  Tạm nghỉ tới {deviceStatus.pausedUntil}
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                  Đang bảo vệ
                </span>
              )}
              <button
                type="button"
                onClick={handleManualRefresh}
                disabled={syncingStatus}
                title="Làm mới trạng thái ngay"
                className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:text-indigo-600 hover:bg-slate-50"
              >
                <RefreshCw className={`w-4 h-4 ${syncingStatus ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 pt-3 border-t border-slate-100 text-xs">
            <div className="bg-slate-50 rounded-lg p-2.5">
              <span className="block text-slate-500">Phiên bản Agent</span>
              <span className="font-mono font-semibold text-slate-800 mt-0.5 block">
                {deviceStatus.agentVersion}
              </span>
            </div>
            <div className="bg-slate-50 rounded-lg p-2.5">
              <span className="block text-slate-500">Đồng bộ lần cuối</span>
              <span className="font-semibold text-slate-800 mt-0.5 block">
                {deviceStatus.lastSync}
              </span>
            </div>
            <div className="bg-slate-50 rounded-lg p-2.5 col-span-2 sm:col-span-1">
              <span className="block text-slate-500">Chính sách &amp; Đồng hồ</span>
              {!isPolicyActive ? (
                <span className="font-semibold text-amber-700 mt-0.5 block">
                  Chưa kích hoạt policy
                </span>
              ) : activePolicyVersion != null &&
                deviceStatus.policyVersion !== activePolicyVersion ? (
                <span className="font-semibold text-amber-700 mt-0.5 block">
                  Máy v{deviceStatus.policyVersion} / Active v{activePolicyVersion}
                </span>
              ) : (
                <span className="font-semibold text-emerald-700 mt-0.5 block">
                  v{deviceStatus.policyVersion} · Đã khớp
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center justify-between text-[11px] text-slate-400">
            <span>Tự động cập nhật mỗi 10 giây (Heartbeat 60s)</span>
            <span className="font-mono">{deviceStatus.ipAddress}</span>
          </div>
        </section>
        )}

        {/* Card 2: Today's Screen Time */}
        <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 flex flex-col justify-between gap-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Thời gian sử dụng hôm nay
              </span>
              <div className="flex items-baseline gap-2 mt-1.5 flex-wrap">
                <span className="text-3xl font-bold tracking-tight text-slate-900">
                  {activeChild.usedTodayMin}
                </span>
                <span className="text-sm font-medium text-slate-500">
                  / {activeChild.dailyLimitMin} phút
                </span>
                {activeChild.bonusTodayMin > 0 && (
                  <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                    +{activeChild.bonusTodayMin}p thưởng
                  </span>
                )}
              </div>
            </div>

            <div className="text-right">
              <span className="text-xs text-slate-500 block">Còn lại</span>
              <span
                className={`text-base font-bold ${
                  remainingMin <= 10
                    ? 'text-rose-600'
                    : remainingMin <= 25
                      ? 'text-amber-600'
                      : 'text-emerald-600'
                }`}
              >
                {remainingMin} phút
              </span>
            </div>
          </div>

          <div>
            <div className="w-full h-3 bg-slate-100 rounded-full overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-300 ${
                  pctClamped >= 90
                    ? 'bg-rose-500'
                    : pctClamped >= 75
                      ? 'bg-amber-500'
                      : 'bg-indigo-600'
                }`}
                style={{ width: `${pctClamped}%` }}
              />
            </div>
            <div className="flex items-center justify-between text-xs text-slate-500 mt-1.5">
              <span>Đã dùng {pctRaw}% hạn mức</span>
              <span>Không đếm khi máy khóa / nghỉ &gt; 5p</span>
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2 pt-3 border-t border-slate-100 text-xs">
            <div className="bg-emerald-50/70 border border-emerald-100 rounded-lg p-2">
              <span className="block text-emerald-700">Học tập</span>
              <span className="font-bold text-emerald-900 text-sm">
                {activeChild.groupUsage.study}p
              </span>
            </div>
            <div className="bg-amber-50/70 border border-amber-100 rounded-lg p-2">
              <span className="block text-amber-700">Trò chơi</span>
              <span className="font-bold text-amber-900 text-sm">
                {activeChild.groupUsage.games}p
              </span>
            </div>
            <div className="bg-sky-50/70 border border-sky-100 rounded-lg p-2">
              <span className="block text-sky-700">Giải trí</span>
              <span className="font-bold text-sky-900 text-sm">
                {activeChild.groupUsage.entertainment}p
              </span>
            </div>
          </div>
        </section>
      </div>

      {/* Active Policy Banner */}
      <ActivePolicyBanner activeChild={activeChild} activeDevice={deviceStatus} />

      {/* Emergency Commands Cluster */}
      <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
              <ShieldAlert className="w-5 h-5 text-rose-600" />
              Cụm lệnh điều khiển khẩn cấp (&lt; 5 giây)
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Theo nguyên tắc NT6, khóa máy không bao giờ chặn cuộc gọi khẩn cấp của hệ điều hành hoặc cổng trường học.
            </p>
          </div>
          {deviceStatus?.isLocked && (
            <button
              type="button"
              disabled={commandLoading !== null}
              onClick={() => handleEmergencyCommand('unlock')}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-semibold self-start"
            >
              <Unlock className="w-3.5 h-3.5" />
              Mở khóa thiết bị ngay
            </button>
          )}
        </div>

        <div>
          <label htmlFor="quick-lock-msg" className="block text-xs font-medium text-slate-700 mb-1.5">
            Lời nhắn nhanh gửi xuống màn hình của con khi khóa máy (NT4)
          </label>
          <input
            id="quick-lock-msg"
            type="text"
            maxLength={160}
            disabled={!deviceStatus}
            value={quickMessage}
            onChange={(e) => setQuickMessage(e.target.value)}
            placeholder={
              deviceStatus
                ? 'VD: Đến giờ ăn tối rồi, con lưu bài và nghỉ ngơi nhé!'
                : 'Hãy ghép thiết bị trước khi gửi lệnh khẩn cấp...'
            }
            className="w-full rounded-xl border border-slate-200 bg-slate-50 disabled:opacity-60 focus:bg-white px-3.5 py-2.5 text-sm text-slate-800 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <button
            type="button"
            disabled={!deviceStatus || commandLoading !== null}
            onClick={() => handleEmergencyCommand('lock')}
            className="flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-rose-600 hover:bg-rose-700 disabled:opacity-60 text-white text-sm font-semibold shadow-sm transition-colors"
          >
            {commandLoading === 'lock' ? (
              <Loader2 className="w-5 h-5 animate-spin" />
            ) : (
              <Lock className="w-5 h-5" />
            )}
            <span>Khóa máy ngay</span>
          </button>

          <button
            type="button"
            disabled={!deviceStatus || commandLoading !== null}
            onClick={() => handleEmergencyCommand('bonus_15m')}
            className="flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white text-sm font-semibold shadow-sm transition-colors"
          >
            {commandLoading === 'bonus_15m' ? (
              <Loader2 className="w-5 h-5 animate-spin" />
            ) : (
              <Plus className="w-5 h-5" />
            )}
            <span>+15 phút thưởng</span>
          </button>

          <button
            type="button"
            disabled={!deviceStatus || commandLoading !== null}
            onClick={() => handleEmergencyCommand('pause_2h')}
            className="flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-slate-700 hover:bg-slate-800 disabled:opacity-60 text-white text-sm font-semibold shadow-sm transition-colors"
          >
            {commandLoading === 'pause_2h' ? (
              <Loader2 className="w-5 h-5 animate-spin" />
            ) : (
              <PauseCircle className="w-5 h-5" />
            )}
            <span>Tạm nghỉ 2 giờ</span>
          </button>
        </div>

        {commandFeedback && (
          <div
            role="status"
            className={`rounded-xl border p-3.5 text-sm ${
              commandFeedback.tone === 'rose'
                ? 'bg-rose-50 border-rose-200 text-rose-800'
                : commandFeedback.tone === 'slate'
                  ? 'bg-slate-100 border-slate-300 text-slate-800'
                  : 'bg-emerald-50 border-emerald-200 text-emerald-800'
            }`}
          >
            <p className="font-semibold">{commandFeedback.title}</p>
            <p className="text-xs mt-0.5 opacity-90">{commandFeedback.detail}</p>
            <p className="text-[11px] mt-1 opacity-75">
              Thực thi lúc {commandFeedback.time} · Đã ghi Nhật ký kiểm toán (NT5)
            </p>
          </div>
        )}
      </section>

      {/* Child Requests Inbox (NT3) */}
      <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
              <MessageSquare className="w-5 h-5 text-indigo-600" />
              Hộp thư Yêu cầu từ trẻ (Nguyên tắc NT3)
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Trẻ có quyền xin thêm giờ hoặc báo trang học tập bị chặn nhầm. Mọi yêu cầu đều được phản hồi minh bạch.
            </p>
          </div>
          <span className="text-xs font-medium text-slate-600 bg-slate-100 px-2.5 py-1 rounded-lg self-start">
            {activeChild.requests.length} yêu cầu
          </span>
        </div>

        {activeChild.requests.length === 0 ? (
          <div className="text-center py-8 text-sm text-slate-500 bg-slate-50 rounded-xl border border-dashed border-slate-200">
            Hiện chưa có yêu cầu nào từ {activeChild.name}.
          </div>
        ) : (
          <div className="space-y-3">
            {activeChild.requests.map((req) => {
              const isLoading = requestLoadingId === req.id;
              return (
                <div
                  key={req.id}
                  className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-3"
                >
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2">
                    <div className="flex items-center gap-2 flex-wrap">
                      {req.type === 'extra_time' ? (
                        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                          <Clock className="w-3.5 h-3.5" />
                          Xin thêm giờ ({req.requestedValue})
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200">
                          Báo chặn nhầm ({req.requestedValue})
                        </span>
                      )}
                      <span className="text-xs text-slate-400">{req.createdAt}</span>
                    </div>

                    {req.status === 'pending' && (
                      <span className="inline-flex self-start px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800">
                        Chờ phụ huynh duyệt
                      </span>
                    )}
                    {req.status === 'approved' && (
                      <span className="inline-flex self-start px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-100 text-emerald-800">
                        Đã đồng ý
                      </span>
                    )}
                    {req.status === 'rejected' && (
                      <span className="inline-flex self-start px-2.5 py-0.5 rounded-full text-xs font-medium bg-rose-100 text-rose-800">
                        Đã từ chối
                      </span>
                    )}
                  </div>

                  <div className="bg-slate-50 rounded-lg p-3 border border-slate-100">
                    <p className="text-xs font-medium text-slate-500">
                      Lời nhắn của {activeChild.name}:
                    </p>
                    <p className="text-sm text-slate-800 mt-1">“{req.reason}”</p>
                  </div>

                  {req.status === 'pending' ? (
                    <div className="space-y-2.5">
                      <input
                        type="text"
                        maxLength={200}
                        value={replyMap[req.id] || ''}
                        onChange={(e) =>
                          setReplyMap((prev) => ({ ...prev, [req.id]: e.target.value }))
                        }
                        placeholder="Nhập lời nhắn phản hồi gửi lại cho con (không bắt buộc)..."
                        className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                      />
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={isLoading}
                          onClick={() => handleRequestAction(req.id, 'approve')}
                          className="flex-1 sm:flex-none inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white text-xs sm:text-sm font-medium transition-colors"
                        >
                          {isLoading ? (
                            <Loader2 className="w-4 h-4 animate-spin" />
                          ) : (
                            <Check className="w-4 h-4" />
                          )}
                          Đồng ý
                        </button>
                        <button
                          type="button"
                          disabled={isLoading}
                          onClick={() => handleRequestAction(req.id, 'reject')}
                          className="flex-1 sm:flex-none inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-white border border-rose-200 text-rose-700 hover:bg-rose-50 disabled:opacity-60 text-xs sm:text-sm font-medium transition-colors"
                        >
                          <X className="w-4 h-4" />
                          Từ chối
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="flex items-center justify-between text-xs text-slate-600 bg-slate-50/80 rounded-lg px-3 py-2">
                      <span>
                        Phản hồi phụ huynh: <strong className="text-slate-800">{req.parentReply}</strong>
                      </span>
                      <span className="text-slate-400">{req.resolvedAt}</span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}

