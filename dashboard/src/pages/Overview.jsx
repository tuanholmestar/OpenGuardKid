import React, { useCallback, useEffect, useState } from 'react';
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
  Star,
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

  // F1 Reward Tasks state
  const [rewardTasks, setRewardTasks] = useState([]);
  const [tasksLoading, setTasksLoading] = useState(false);
  const [taskModalOpen, setTaskModalOpen] = useState(false);
  const [taskTitle, setTaskTitle] = useState('');
  const [taskMinutes, setTaskMinutes] = useState(15);
  const [taskDesc, setTaskDesc] = useState('');
  const [taskSaving, setTaskSaving] = useState(false);
  const [taskModalError, setTaskModalError] = useState('');
  const [reviewingTaskId, setReviewingTaskId] = useState(null);

  const loadRewardTasks = useCallback(async () => {
    setTasksLoading(true);
    try {
      const res = await apiClient.listRewardTasks(activeChild.id);
      setRewardTasks(Array.isArray(res?.tasks) ? res.tasks : []);
    } catch {
      // ignore initial load error gracefully
    } finally {
      setTasksLoading(false);
    }
  }, [activeChild.id]);

  useEffect(() => {
    setDeviceStatus(activeDevice);
    setShowLockBox(false);
  }, [activeDevice]);

  useEffect(() => {
    setCommandFeedback(null);
    setQuickMessage('');
    setShowLockBox(false);
    setTaskModalOpen(false);
    setTaskModalError('');
    loadRewardTasks();
  }, [activeChild.id, loadRewardTasks]);

  const handleCreateRewardTask = async (e) => {
    e.preventDefault();
    setTaskModalError('');
    setTaskSaving(true);
    try {
      const created = await apiClient.createRewardTask(activeChild.id, {
        title: taskTitle,
        rewardMinutes: Number(taskMinutes),
        description: taskDesc,
      });
      setRewardTasks((prev) => [created, ...prev]);
      setTaskTitle('');
      setTaskMinutes(15);
      setTaskDesc('');
      setTaskModalOpen(false);
      setCommandFeedback({
        tone: 'emerald',
        title: `Đã giao nhiệm vụ "${created.title}" (+${created.rewardMinutes} phút) cho ${activeChild.name}!`,
      });
    } catch (err) {
      setTaskModalError(err.message || 'Không giao được nhiệm vụ.');
    } finally {
      setTaskSaving(false);
    }
  };

  const handleReviewRewardTask = async (task, decision) => {
    setReviewingTaskId(task.id);
    setCommandFeedback(null);
    try {
      const updated = await apiClient.reviewRewardTask(activeChild.id, task.id, decision, '');
      setRewardTasks((prev) => prev.map((t) => (t.id === task.id ? updated : t)));
      if (decision === 'approve') {
        const refreshed = await apiClient.getDashboardState().catch(() => null);
        if (refreshed) onStateChange(refreshed);
        setCommandFeedback({
          tone: 'emerald',
          title: `Đã duyệt nhiệm vụ "${task.title}" và cộng +${task.rewardMinutes} phút cho ${activeChild.name}!`,
        });
      } else {
        setCommandFeedback({
          tone: 'amber',
          title: `Đã từ chối nhiệm vụ "${task.title}".`,
        });
      }
    } catch (err) {
      setCommandFeedback({
        tone: 'rose',
        title: err.message || 'Không xử lý được nhiệm vụ.',
      });
    } finally {
      setReviewingTaskId(null);
    }
  };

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
      <section className="bg-white border border-slate-200/90 rounded-3xl shadow-storybook p-6 sm:p-7 space-y-6">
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
                  <span className="px-2.5 py-0.5 rounded-full text-xs font-extrabold bg-sky-100 text-sky-900">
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
                <span className="px-2 py-0.5 rounded-full bg-sky-100 text-sky-800">
                  +{activeChild.bonusTodayMin}p thưởng
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Clean Progress Bar */}
        <div className="w-full h-4 bg-sky-100 rounded-full overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-500 ${
              pctClamped >= 90 ? 'bg-rose-500' : 'bg-sky-500'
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
              className="btn-toy flex items-center justify-center gap-2 py-3 px-4 bg-sky-600 hover:bg-sky-700 border-sky-800 disabled:opacity-50 text-white text-sm"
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
              className="btn-toy flex items-center justify-center gap-2 py-3 px-4 bg-rose-50 hover:bg-rose-100 border-rose-300 disabled:opacity-50 text-rose-700 text-sm"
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
            className={`btn-toy flex items-center justify-center gap-2 py-3 px-4 disabled:opacity-50 text-sm ${
              deviceStatus?.pausedUntil
                ? 'bg-sky-50 hover:bg-sky-100 border-sky-300 text-sky-900'
                : 'bg-white hover:bg-sky-50 border-slate-300 text-slate-800'
            }`}
          >
            {commandLoading === (deviceStatus?.pausedUntil ? 'unlock' : 'pause_2h') ? (
              <Loader2 className="w-4 h-4 animate-spin text-sky-600" />
            ) : (
              <PauseCircle className="w-4 h-4 text-sky-600" />
            )}
            <span>{deviceStatus?.pausedUntil ? 'Tiếp tục' : 'Tạm nghỉ 2h'}</span>
          </button>

          <button
            type="button"
            disabled={!deviceStatus || commandLoading !== null}
            onClick={() => handleEmergencyCommand('bonus_15m')}
            className="btn-toy flex items-center justify-center gap-2 py-3 px-4 bg-sky-50 hover:bg-sky-100 border-sky-300 disabled:opacity-50 text-sky-900 text-sm"
          >
            {commandLoading === 'bonus_15m' ? (
              <Loader2 className="w-4 h-4 animate-spin text-sky-600" />
            ) : (
              <Gift className="w-4 h-4 text-sky-600" />
            )}
            <span>+15 phút</span>
          </button>

          <button
            type="button"
            onClick={() => onOpenPairingModal?.(activeChild.id)}
            className="btn-toy flex items-center justify-center gap-2 py-3 px-4 bg-sky-600 hover:bg-sky-700 border-sky-800 text-white text-sm"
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
                  className="btn-toy flex-1 sm:flex-none inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-rose-600 hover:bg-rose-700 border-rose-800 text-white text-xs sm:text-sm"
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

      {/* Compact Cheerful Reward Tasks Card (F1) */}
      <section className="bg-white border border-slate-200/90 rounded-3xl shadow-storybook p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Star className="w-5 h-5 text-sky-600 fill-sky-100" />
            <h2 className="text-base sm:text-lg font-black text-slate-900">
              Nhiệm vụ thưởng giờ
            </h2>
            {rewardTasks.filter((t) => t.status === 'submitted').length > 0 && (
              <span className="px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-900 text-xs font-black">
                {rewardTasks.filter((t) => t.status === 'submitted').length} chờ duyệt
              </span>
            )}
          </div>

          <button
            type="button"
            onClick={() => {
              setTaskTitle('');
              setTaskMinutes(15);
              setTaskDesc('');
              setTaskModalError('');
              setTaskModalOpen(true);
            }}
            className="btn-toy inline-flex items-center gap-1.5 px-3.5 py-2 bg-sky-600 hover:bg-sky-700 border-sky-800 text-white text-xs"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Giao nhiệm vụ</span>
          </button>
        </div>

        {tasksLoading && rewardTasks.length === 0 ? (
          <div className="py-4 text-center text-xs font-bold text-slate-500 flex items-center justify-center gap-2">
            <Loader2 className="w-4 h-4 animate-spin text-sky-600" />
            <span>Đang tải nhiệm vụ...</span>
          </div>
        ) : rewardTasks.length === 0 ? (
          <p className="text-xs sm:text-sm font-semibold text-slate-500 py-1">
            Chưa có nhiệm vụ nào cho {activeChild.name}. Giao việc nhỏ để bé hoàn thành và nhận thêm phút thưởng nhé!
          </p>
        ) : (
          <div className="space-y-2.5">
            {[...rewardTasks]
              .sort((a, b) => {
                const order = { submitted: 0, assigned: 1, approved: 2, rejected: 3 };
                return (order[a.status] ?? 9) - (order[b.status] ?? 9);
              })
              .slice(0, 5)
              .map((task) => {
                const isBusy = reviewingTaskId === task.id;
                return (
                  <div
                    key={task.id}
                    className={`rounded-2xl border p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                      task.status === 'submitted'
                        ? 'bg-sky-50/70 border-sky-200'
                        : task.status === 'approved'
                          ? 'bg-emerald-50/40 border-emerald-200'
                          : 'bg-slate-50/70 border-slate-200/80'
                    }`}
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-sky-100 text-sky-900 text-xs font-black">
                          <Gift className="w-3 h-3 text-sky-700" />
                          +{task.rewardMinutes}p
                        </span>
                        <span className="text-sm font-black text-slate-900">{task.title}</span>
                      </div>
                      {task.description && (
                        <p className="text-xs font-semibold text-slate-500">{task.description}</p>
                      )}
                      {task.childNote && (
                        <p className="text-xs font-bold text-sky-800">
                          💌 {activeChild.name} nhắn: “{task.childNote}”
                        </p>
                      )}
                    </div>

                    {task.status === 'submitted' ? (
                      <div className="flex items-center gap-2 shrink-0 self-end sm:self-center">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleReviewRewardTask(task, 'approve')}
                          className="btn-toy inline-flex items-center gap-1 px-3.5 py-2 bg-sky-600 hover:bg-sky-700 border-sky-800 disabled:opacity-60 text-white text-xs"
                        >
                          {isBusy ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <Check className="w-3.5 h-3.5" />
                          )}
                          <span>Duyệt (+{task.rewardMinutes}p)</span>
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleReviewRewardTask(task, 'reject')}
                          className="btn-toy inline-flex items-center gap-1 px-3 py-2 bg-white hover:bg-rose-50 border-slate-200 text-slate-700 hover:text-rose-700 disabled:opacity-60 text-xs"
                        >
                          <X className="w-3.5 h-3.5" />
                          <span>Từ chối</span>
                        </button>
                      </div>
                    ) : (
                      <span
                        className={`px-3 py-1 rounded-full text-xs font-black shrink-0 self-start sm:self-center ${
                          task.status === 'approved'
                            ? 'bg-emerald-100 text-emerald-900'
                            : task.status === 'rejected'
                              ? 'bg-slate-100 text-slate-600'
                              : 'bg-sky-100 text-sky-900'
                        }`}
                      >
                        {task.status === 'approved'
                          ? `Đã thưởng +${task.rewardMinutes}p`
                          : task.status === 'rejected'
                            ? 'Đã từ chối'
                            : 'Đang làm'}
                      </span>
                    )}
                  </div>
                );
              })}
          </div>
        )}
      </section>

      {/* Clean Speech-Bubble Child Requests Card */}
      <section className="bg-white border border-slate-200/90 rounded-3xl shadow-storybook p-5 sm:p-6 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-base sm:text-lg font-black text-slate-900 flex items-center gap-2">
            <MessageCircleHeart className="w-5 h-5 text-sky-600" />
            <span>Lời nhắn của {activeChild.name}</span>
          </h2>
          {pendingRequests.length > 0 && (
            <span className="px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-900 text-xs font-black">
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
                  className="rounded-2xl bg-slate-50/70 border border-slate-200/80 p-3.5 sm:p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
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
                        className="btn-toy inline-flex items-center gap-1 px-3.5 py-2 bg-sky-600 hover:bg-sky-700 border-sky-800 disabled:opacity-60 text-white text-xs"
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
                        className="btn-toy inline-flex items-center gap-1 px-3.5 py-2 bg-white hover:bg-rose-50 border-slate-200 text-slate-700 hover:text-rose-700 disabled:opacity-60 text-xs"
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

      {/* Create Reward Task Modal (Progressive Disclosure) */}
      {taskModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/45 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="reward-task-modal-title"
        >
          <div className="bg-white border border-slate-200 rounded-3xl shadow-2xl w-full max-w-sm overflow-hidden animate-pop-in">
            <div className="px-6 py-4 bg-sky-50/70 border-b border-sky-100 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Star className="w-5 h-5 text-sky-600 fill-sky-100" />
                <h3 id="reward-task-modal-title" className="text-base font-black text-slate-900">
                  Giao nhiệm vụ cho {activeChild.name}
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setTaskModalOpen(false)}
                className="p-1.5 rounded-xl text-slate-500 hover:bg-white"
                aria-label="Đóng"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleCreateRewardTask} className="p-6 space-y-4">
              <div>
                <label className="block text-xs font-extrabold text-slate-700 mb-1">
                  Tên nhiệm vụ
                </label>
                <input
                  type="text"
                  required
                  maxLength={120}
                  value={taskTitle}
                  onChange={(e) => setTaskTitle(e.target.value)}
                  placeholder="VD: Hoàn thành bài tập Toán"
                  className="w-full rounded-2xl border-2 border-slate-200 px-3.5 py-2.5 text-sm font-bold focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
              </div>

              <div className="space-y-2">
                <label className="block text-xs font-extrabold text-slate-700">
                  Số phút thưởng (5 – 120 phút)
                </label>
                <div className="flex flex-wrap gap-1.5">
                  {[15, 20, 30, 45, 60].map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setTaskMinutes(m)}
                      className={`px-3 py-1 rounded-full text-xs font-extrabold border transition-colors ${
                        Number(taskMinutes) === m
                          ? 'bg-sky-600 text-white border-sky-600'
                          : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-sky-50'
                      }`}
                    >
                      +{m}p
                    </button>
                  ))}
                </div>
                <input
                  type="number"
                  required
                  min={5}
                  max={120}
                  value={taskMinutes}
                  onChange={(e) => setTaskMinutes(e.target.value)}
                  className="w-28 rounded-2xl border-2 border-slate-200 px-3.5 py-2 text-sm font-black text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
              </div>

              <div>
                <label className="block text-xs font-extrabold text-slate-700 mb-1">
                  Ghi chú thêm (không bắt buộc)
                </label>
                <input
                  type="text"
                  maxLength={500}
                  value={taskDesc}
                  onChange={(e) => setTaskDesc(e.target.value)}
                  placeholder="VD: Làm xong trước 19h nhé con!"
                  className="w-full rounded-2xl border-2 border-slate-200 px-3.5 py-2 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
              </div>

              {taskModalError && (
                <div className="rounded-2xl border border-rose-300 bg-rose-50 p-3 text-xs font-bold text-rose-800">
                  {taskModalError}
                </div>
              )}

              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setTaskModalOpen(false)}
                  className="px-4 py-2 rounded-2xl border border-slate-200 text-slate-700 text-xs sm:text-sm font-bold"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={taskSaving}
                  className="btn-toy inline-flex items-center gap-1.5 px-5 py-2 bg-sky-600 hover:bg-sky-700 border-sky-800 disabled:opacity-60 text-white text-xs sm:text-sm"
                >
                  {taskSaving && <Loader2 className="w-4 h-4 animate-spin" />}
                  <span>Giao ngay</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
