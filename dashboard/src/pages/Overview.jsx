import React, { useEffect, useState } from 'react';
import {
  Check,
  Clock,
  Gift,
  Loader2,
  Lock,
  MessageCircleHeart,
  PauseCircle,
  Plus,
  RefreshCw,
  Unlock,
  X,
} from 'lucide-react';
import ActivePolicyBanner from '../components/ActivePolicyBanner';
import { KidAvatar } from '../components/PlayfulMascot';
import { apiClient } from '../services/apiClient';

const QUICK_NOTES = [
  'Đến giờ ăn cơm rồi con nhé!',
  'Nghỉ mắt 15 phút uống nước nha!',
  'Đến giờ đi ngủ rồi, chúc con ngủ ngon!',
];

export default function Overview({ activeChild, activeDevice, onOpenPairingModal, onStateChange }) {
  const [deviceStatus, setDeviceStatus] = useState(activeDevice);
  const [syncingStatus, setSyncingStatus] = useState(false);

  const [showLockBox, setShowLockBox] = useState(false);
  const [quickMessage, setQuickMessage] = useState('');
  const [commandLoading, setCommandLoading] = useState(null);
  const [commandFeedback, setCommandFeedback] = useState(null);

  const [requestLoadingId, setRequestLoadingId] = useState(null);

  useEffect(() => {
    setDeviceStatus(activeDevice);
    setShowLockBox(false);
  }, [activeDevice]);

  useEffect(() => {
    setCommandFeedback(null);
    setQuickMessage('');
    setShowLockBox(false);
  }, [activeChild.id]);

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
        // ignore background poll errors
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
        title: err.message || 'Không làm mới được trạng thái máy.',
      });
    } finally {
      setSyncingStatus(false);
    }
  };

  const handleEmergencyCommand = async (command, msg = '') => {
    if (!activeDevice?.id) return;
    setCommandLoading(command);
    setCommandFeedback(null);
    try {
      const res = await apiClient.sendEmergencyCommand(
        activeChild.id,
        activeDevice.id,
        command,
        msg
      );
      if (res.state) onStateChange(res.state);
      const tone = command === 'lock' ? 'rose' : command === 'pause_2h' ? 'amber' : 'emerald';
      setCommandFeedback({
        tone,
        title: res.feedbackTitle,
      });
      if (command === 'lock') {
        setQuickMessage('');
        setShowLockBox(false);
      }
    } catch (err) {
      setCommandFeedback({
        tone: 'rose',
        title: err.message || 'Không gửi được lệnh.',
      });
    } finally {
      setCommandLoading(null);
    }
  };

  const handleRequestAction = async (reqId, action) => {
    setRequestLoadingId(reqId);
    try {
      const res = await apiClient.respondToRequest(activeChild.id, reqId, action, '');
      if (res.state) onStateChange(res.state);
    } catch (err) {
      setCommandFeedback({
        tone: 'rose',
        title: err.message || 'Không xử lý được lời nhắn.',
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
  const pendingRequests = activeChild.requests.filter((r) => r.status === 'pending');

  return (
    <div className="space-y-5">
      {/* Compact 1-line Policy Status Bar */}
      <ActivePolicyBanner activeChild={activeChild} activeDevice={deviceStatus} />

      {/* Main Hero Card: Greeting + Big Friendly Time Counter + Progress + Quick Actions */}
      <section className="bg-white border-2 border-amber-200 rounded-3xl shadow-storybook p-6 sm:p-7 space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <KidAvatar name={activeChild.name} size="lg" />
            <div>
              <h1 className="text-xl sm:text-2xl font-black text-slate-900">
                Hôm nay của {activeChild.name}
              </h1>
              <div className="flex items-center gap-2 flex-wrap mt-1">
                {deviceStatus ? (
                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-extrabold border ${
                      deviceStatus.online
                        ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                        : 'bg-slate-100 text-slate-600 border-slate-200'
                    }`}
                  >
                    <span
                      className={`w-2 h-2 rounded-full ${
                        deviceStatus.online ? 'bg-emerald-500' : 'bg-slate-400'
                      }`}
                    />
                    <span>
                      {deviceStatus.name} · {deviceStatus.online ? 'Trực tuyến' : 'Ngoại tuyến'}
                    </span>
                    <button
                      type="button"
                      onClick={handleManualRefresh}
                      disabled={syncingStatus}
                      title="Làm mới trạng thái"
                      className="ml-0.5 text-slate-400 hover:text-sky-700"
                    >
                      <RefreshCw className={`w-3 h-3 ${syncingStatus ? 'animate-spin' : ''}`} />
                    </button>
                  </span>
                ) : (
                  <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-50 text-amber-800 border border-amber-200">
                    Chưa ghép máy tính
                  </span>
                )}

                {deviceStatus?.isLocked && (
                  <span className="px-2.5 py-0.5 rounded-full text-xs font-extrabold bg-rose-100 text-rose-800">
                    Đang khóa máy
                  </span>
                )}
                {!deviceStatus?.isLocked && deviceStatus?.pausedUntil && (
                  <span className="px-2.5 py-0.5 rounded-full text-xs font-extrabold bg-indigo-100 text-indigo-800">
                    Tạm nghỉ tới {deviceStatus.pausedUntil}
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="sm:text-right">
            <div className="flex items-baseline sm:justify-end gap-1.5">
              <span className="text-3xl sm:text-4xl font-black tracking-tight text-slate-900">
                {activeChild.usedTodayMin}
              </span>
              <span className="text-base font-extrabold text-slate-400">
                / {activeChild.dailyLimitMin} phút
              </span>
            </div>
            <div className="flex items-center sm:justify-end gap-2 mt-0.5 text-xs font-extrabold">
              <span
                className={
                  remainingMin <= 10
                    ? 'text-rose-600'
                    : remainingMin <= 25
                      ? 'text-amber-600'
                      : 'text-emerald-700'
                }
              >
                Còn {remainingMin} phút
              </span>
              {activeChild.bonusTodayMin > 0 && (
                <span className="px-2 py-0.5 rounded-full bg-amber-100 text-amber-900">
                  +{activeChild.bonusTodayMin}p thưởng
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Clean Progress Bar */}
        <div className="w-full h-4 bg-amber-100/80 rounded-full overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-500 ${
              pctClamped >= 90
                ? 'bg-gradient-to-r from-amber-400 to-rose-500'
                : 'bg-gradient-to-r from-emerald-400 to-sky-500'
            }`}
            style={{ width: `${pctClamped}%` }}
          />
        </div>

        {/* 1 Clean Row of 4 Simple Quick Action Buttons */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1">
          {deviceStatus?.isLocked ? (
            <button
              type="button"
              disabled={commandLoading !== null}
              onClick={() => handleEmergencyCommand('unlock')}
              className="btn-toy flex items-center justify-center gap-2 py-3 px-4 bg-sky-500 hover:bg-sky-600 border-sky-700 disabled:opacity-50 text-white text-sm"
            >
              {commandLoading === 'unlock' ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Unlock className="w-4 h-4" />
              )}
              <span>Mở khóa</span>
            </button>
          ) : (
            <button
              type="button"
              disabled={!deviceStatus || commandLoading !== null}
              onClick={() => setShowLockBox((prev) => !prev)}
              className="btn-toy flex items-center justify-center gap-2 py-3 px-4 bg-rose-500 hover:bg-rose-600 border-rose-700 disabled:opacity-50 text-white text-sm"
            >
              <Lock className="w-4 h-4" />
              <span>Khóa máy</span>
            </button>
          )}

          <button
            type="button"
            disabled={!deviceStatus || commandLoading !== null}
            onClick={() =>
              handleEmergencyCommand(deviceStatus?.pausedUntil ? 'unlock' : 'pause_2h')
            }
            className="btn-toy flex items-center justify-center gap-2 py-3 px-4 bg-indigo-500 hover:bg-indigo-600 border-indigo-700 disabled:opacity-50 text-white text-sm"
          >
            {commandLoading === (deviceStatus?.pausedUntil ? 'unlock' : 'pause_2h') ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <PauseCircle className="w-4 h-4" />
            )}
            <span>{deviceStatus?.pausedUntil ? 'Tiếp tục' : 'Tạm nghỉ 2h'}</span>
          </button>

          <button
            type="button"
            disabled={!deviceStatus || commandLoading !== null}
            onClick={() => handleEmergencyCommand('bonus_15m')}
            className="btn-toy flex items-center justify-center gap-2 py-3 px-4 bg-emerald-500 hover:bg-emerald-600 border-emerald-700 disabled:opacity-50 text-white text-sm"
          >
            {commandLoading === 'bonus_15m' ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Gift className="w-4 h-4" />
            )}
            <span>+15 phút</span>
          </button>

          <button
            type="button"
            onClick={() => onOpenPairingModal?.(activeChild.id)}
            className="btn-toy flex items-center justify-center gap-2 py-3 px-4 bg-amber-300 hover:bg-amber-400 border-amber-500 text-slate-950 text-sm"
          >
            <Plus className="w-4 h-4" />
            <span>Ghép thiết bị</span>
          </button>
        </div>

        {/* Optional Lock Message Inline Row (shown ONLY when clicking Khóa máy) */}
        {showLockBox && deviceStatus && !deviceStatus.isLocked && (
          <div className="rounded-2xl bg-rose-50/70 border border-rose-200 p-3.5 space-y-2.5 animate-pop-in">
            <div className="flex flex-wrap gap-1.5">
              {QUICK_NOTES.map((note) => (
                <button
                  key={note}
                  type="button"
                  onClick={() => setQuickMessage(note)}
                  className="px-2.5 py-1 rounded-full bg-white hover:bg-rose-100 border border-rose-200 text-xs font-bold text-slate-700 transition-colors"
                >
                  {note}
                </button>
              ))}
            </div>
            <div className="flex flex-col sm:flex-row gap-2">
              <input
                type="text"
                maxLength={160}
                value={quickMessage}
                onChange={(e) => setQuickMessage(e.target.value)}
                placeholder="Lời nhắn cho con (không bắt buộc)..."
                className="flex-1 rounded-2xl border-2 border-rose-200 bg-white px-3.5 py-2 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-rose-400"
              />
              <div className="flex gap-2 shrink-0">
                <button
                  type="button"
                  disabled={commandLoading === 'lock'}
                  onClick={() => handleEmergencyCommand('lock', quickMessage)}
                  className="btn-toy flex-1 sm:flex-none inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-rose-500 hover:bg-rose-600 border-rose-700 text-white text-xs sm:text-sm"
                >
                  {commandLoading === 'lock' ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Lock className="w-4 h-4" />
                  )}
                  <span>Xác nhận khóa</span>
                </button>
                <button
                  type="button"
                  onClick={() => setShowLockBox(false)}
                  className="px-3 py-2 rounded-2xl bg-white border border-slate-200 text-xs font-bold text-slate-600 hover:bg-slate-50"
                >
                  Hủy
                </button>
              </div>
            </div>
          </div>
        )}

        {commandFeedback && (
          <div
            role="status"
            className={`rounded-2xl border px-4 py-2.5 text-xs sm:text-sm font-bold flex items-center justify-between gap-2 ${
              commandFeedback.tone === 'rose'
                ? 'bg-rose-50 border-rose-200 text-rose-900'
                : commandFeedback.tone === 'amber'
                  ? 'bg-amber-50 border-amber-200 text-amber-950'
                  : 'bg-emerald-50 border-emerald-200 text-emerald-950'
            }`}
          >
            <span>{commandFeedback.title}</span>
            <button
              type="button"
              onClick={() => setCommandFeedback(null)}
              className="opacity-60 hover:opacity-100"
              aria-label="Đóng"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        )}
      </section>

      {/* Clean Speech-Bubble Child Requests Card */}
      <section className="bg-white border-2 border-sky-200/80 rounded-3xl shadow-storybook p-5 sm:p-6 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-base sm:text-lg font-black text-slate-900 flex items-center gap-2">
            <MessageCircleHeart className="w-5 h-5 text-sky-600" />
            <span>Lời nhắn của {activeChild.name}</span>
          </h2>
          {pendingRequests.length > 0 && (
            <span className="px-2.5 py-0.5 rounded-full bg-amber-200 text-amber-950 text-xs font-black">
              {pendingRequests.length} chờ duyệt
            </span>
          )}
        </div>

        {activeChild.requests.length === 0 ? (
          <p className="text-xs sm:text-sm font-semibold text-slate-500 py-2">
            Chưa có lời nhắn nào từ {activeChild.name} hôm nay.
          </p>
        ) : (
          <div className="space-y-3">
            {activeChild.requests.slice(0, 5).map((req) => {
              const isLoading = requestLoadingId === req.id;
              return (
                <div
                  key={req.id}
                  className="rounded-2xl bg-[#FFFDF7] border border-amber-200/90 p-3.5 sm:p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="flex items-start gap-3 min-w-0">
                    <KidAvatar name={activeChild.name} size="sm" className="mt-0.5" />
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-extrabold bg-sky-100 text-sky-900">
                          <Clock className="w-3 h-3" />
                          <span>
                            {req.type === 'extra_time'
                              ? `Xin ${req.requestedValue}`
                              : `Xin mở ${req.requestedValue}`}
                          </span>
                        </span>
                        <span className="text-[11px] font-semibold text-slate-400">
                          {req.createdAt}
                        </span>
                      </div>
                      <p className="text-sm font-bold text-slate-800">“{req.reason}”</p>
                    </div>
                  </div>

                  {req.status === 'pending' ? (
                    <div className="flex items-center gap-2 shrink-0 self-end sm:self-center">
                      <button
                        type="button"
                        disabled={isLoading}
                        onClick={() => handleRequestAction(req.id, 'approve')}
                        className="btn-toy inline-flex items-center gap-1 px-3.5 py-2 bg-emerald-500 hover:bg-emerald-600 border-emerald-700 disabled:opacity-60 text-white text-xs"
                      >
                        {isLoading ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <Check className="w-3.5 h-3.5" />
                        )}
                        <span>Đồng ý</span>
                      </button>
                      <button
                        type="button"
                        disabled={isLoading}
                        onClick={() => handleRequestAction(req.id, 'reject')}
                        className="btn-toy inline-flex items-center gap-1 px-3.5 py-2 bg-white hover:bg-rose-50 border-rose-200 text-rose-700 disabled:opacity-60 text-xs"
                      >
                        <X className="w-3.5 h-3.5" />
                        <span>Từ chối</span>
                      </button>
                    </div>
                  ) : (
                    <span
                      className={`px-3 py-1 rounded-full text-xs font-black shrink-0 self-start sm:self-center ${
                        req.status === 'approved'
                          ? 'bg-emerald-100 text-emerald-900'
                          : 'bg-slate-100 text-slate-600'
                      }`}
                    >
                      {req.status === 'approved' ? 'Đã đồng ý' : 'Đã từ chối'}
                    </span>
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
