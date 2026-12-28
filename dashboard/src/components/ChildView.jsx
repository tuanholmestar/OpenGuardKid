import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Gift,
  Globe,
  Loader2,
  LogOut,
  Send,
  Sparkles,
  Star,
} from 'lucide-react';
import PlayfulMascot, { FloatingClouds, KidAvatar } from './PlayfulMascot';
import { apiClient, filterAuditLogsForChild } from '../services/apiClient';

const EXTRA_TIME_CHIPS = ['+15 phút', '+30 phút', '+45 phút'];
const DOMAIN_CHIPS = ['olm.vn', 'vio.edu.vn', 'scratch.mit.edu'];
const REASON_CHIPS = [
  'Con cần làm nốt bài tập ạ!',
  'Con đang xem bài giảng trên lớp ạ!',
  'Cho con chơi thêm một chút nhé Bố/Mẹ!',
];

export default function ChildView({
  activeChild,
  activeDevice,
  auditLogs,
  isChildAccount = false,
  onBackToParent,
  onLogout,
  onStateChange,
}) {
  const [reqType, setReqType] = useState('extra_time');
  const [requestedValue, setRequestedValue] = useState('+15 phút');
  const [reason, setReason] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [showHistory, setShowHistory] = useState(false);

  // F1 Reward Tasks state
  const [rewardTasks, setRewardTasks] = useState(activeChild.rewardTasks || []);
  const [tasksLoading, setTasksLoading] = useState(false);
  const [expandedTaskId, setExpandedTaskId] = useState(null);
  const [taskNoteDraft, setTaskNoteDraft] = useState('');
  const [submittingTaskId, setSubmittingTaskId] = useState(null);
  const [taskFeedback, setTaskFeedback] = useState(null);

  const loadRewardTasks = useCallback(async () => {
    setTasksLoading(true);
    try {
      const res = await apiClient.listRewardTasks(activeChild.id);
      setRewardTasks(Array.isArray(res?.tasks) ? res.tasks : []);
    } catch {
      // keep pre-hydrated tasks if any
    } finally {
      setTasksLoading(false);
    }
  }, [activeChild.id]);

  useEffect(() => {
    setFeedback(null);
    setTaskFeedback(null);
    setReason('');
    setExpandedTaskId(null);
    setTaskNoteDraft('');
    setRewardTasks(activeChild.rewardTasks || []);
    loadRewardTasks();
  }, [activeChild.id, loadRewardTasks]);

  const filteredLogs = filterAuditLogsForChild(auditLogs, activeChild.id);
  const childAuditLogs =
    filteredLogs.length > 0 ? filteredLogs : isChildAccount && Array.isArray(auditLogs) ? auditLogs : [];

  const handleSubmitRewardTask = async (taskId) => {
    setSubmittingTaskId(taskId);
    setTaskFeedback(null);
    try {
      const updated = await apiClient.submitRewardTask(activeChild.id, taskId, taskNoteDraft);
      setRewardTasks((prev) => prev.map((t) => (t.id === taskId ? updated : t)));
      setExpandedTaskId(null);
      setTaskNoteDraft('');
      setTaskFeedback({
        type: 'success',
        text: 'Giỏi lắm! Guardy đã báo cho Bố/Mẹ kiểm tra để cộng phút thưởng rồi nhé!',
      });
    } catch (err) {
      setTaskFeedback({
        type: 'error',
        text: err.message || 'Chưa gửi được báo cáo hoàn thành.',
      });
    } finally {
      setSubmittingTaskId(null);
    }
  };

  const remaining = Math.max(0, activeChild.dailyLimitMin - activeChild.usedTodayMin);
  const pctUsed =
    activeChild.dailyLimitMin > 0
      ? Math.min(100, Math.round((activeChild.usedTodayMin / activeChild.dailyLimitMin) * 100))
      : 100;
  const isReal = apiClient.isMockMode === false;

  const isLocked = Boolean(activeDevice?.isLocked);
  const isPaused = Boolean(activeDevice?.pausedUntil);

  const mascotMood = isLocked
    ? 'locked'
    : isPaused
      ? 'sleepy'
      : remaining <= 10
        ? 'wave'
        : 'celebrate';

  const handleSubmitRequest = async (e) => {
    e.preventDefault();
    if (!reason.trim() || !requestedValue.trim()) return;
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
      setFeedback({ type: 'success', text: 'Đã gửi lời nhắn tới Bố/Mẹ rồi nhé!' });
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || 'Không gửi được lời nhắn.' });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-kid-sky relative text-[#1E293B] overflow-x-hidden">
      <FloatingClouds />

      {/* Joyful Kid Header */}
      <header className="bg-white/90 backdrop-blur-md border-b border-amber-200 sticky top-0 z-20">
        <div className="max-w-2xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <KidAvatar name={activeChild.name} size="sm" />
            <span className="text-base sm:text-lg font-black text-slate-900">
              Chào {activeChild.name}!
            </span>
          </div>

          {isChildAccount ? (
            <button
              type="button"
              onClick={onLogout}
              className="btn-toy inline-flex items-center gap-1.5 px-3.5 py-2 bg-rose-500 hover:bg-rose-600 border-rose-700 text-white text-xs sm:text-sm"
            >
              <LogOut className="w-4 h-4" />
              <span>Đăng xuất</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={onBackToParent}
              className="btn-toy inline-flex items-center gap-1.5 px-3.5 py-2 bg-slate-800 hover:bg-slate-900 border-slate-950 text-white text-xs sm:text-sm"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Góc Bố/Mẹ</span>
            </button>
          )}
        </div>
      </header>

      <main className="relative z-10 max-w-2xl mx-auto px-4 sm:px-6 py-8 space-y-6">
        {/* Hero Guardy Card */}
        <section
          className={`rounded-3xl border-2 shadow-storybook p-7 sm:p-8 text-center space-y-5 ${
            isLocked || isPaused
              ? 'bg-gradient-to-b from-indigo-50 via-white to-amber-50/60 border-indigo-200'
              : 'bg-white border-amber-200'
          }`}
        >
          <div className="flex justify-center">
            <PlayfulMascot mood={mascotMood} size="xl" />
          </div>

          {isLocked || isPaused ? (
            <div className="space-y-2">
              <h1 className="text-2xl sm:text-3xl font-black text-indigo-950">
                Đến giờ nghỉ mắt rồi 🌙
              </h1>
              <p className="text-sm sm:text-base font-bold text-slate-600 max-w-md mx-auto">
                {isLocked && activeDevice?.lockMessage
                  ? `💌 Bố/Mẹ nhắn: “${activeDevice.lockMessage}”`
                  : isPaused
                    ? `Máy đang tạm nghỉ tới ${activeDevice.pausedUntil}. Em uống nước và thư giãn mắt nhé!`
                    : 'Em hãy uống nước và cho mắt nghỉ ngơi một lát nhé!'}
              </p>
            </div>
          ) : (
            <div className="space-y-2">
              {activeChild.bonusTodayMin > 0 && (
                <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-amber-100 border border-amber-300 text-xs font-black text-amber-950">
                  <Gift className="w-3.5 h-3.5 text-amber-600" />
                  Được thưởng +{activeChild.bonusTodayMin} phút!
                </span>
              )}
              <h1 className="text-2xl sm:text-4xl font-black text-slate-900">
                Bé còn <span className="text-emerald-600">{remaining} phút</span> hôm nay!
              </h1>
              <p className="text-xs sm:text-sm font-bold text-slate-500">
                Đã dùng {activeChild.usedTodayMin} / {activeChild.dailyLimitMin} phút
              </p>
            </div>
          )}

          {/* Colorful Progress Bar */}
          <div className="w-full h-5 bg-amber-100 border border-amber-200 rounded-full overflow-hidden p-0.5">
            <div
              className="h-full rounded-full bg-gradient-to-r from-emerald-400 via-sky-400 to-amber-400 transition-all duration-500"
              style={{ width: `${pctUsed}%` }}
            />
          </div>
        </section>

        {/* F1 Reward Tasks Card — Cheerful & Kid-Friendly */}
        <section className="bg-white border-2 border-amber-200 rounded-3xl shadow-storybook p-6 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-lg font-black text-slate-900 flex items-center gap-2">
              <Star className="w-5 h-5 text-amber-500 fill-amber-400" />
              <span>Nhiệm vụ thưởng giờ</span>
            </h2>
            {rewardTasks.filter((t) => t.status === 'assigned').length > 0 && (
              <span className="px-2.5 py-0.5 rounded-full bg-amber-100 border border-amber-300 text-xs font-black text-amber-950">
                {rewardTasks.filter((t) => t.status === 'assigned').length} việc cần làm
              </span>
            )}
          </div>

          {taskFeedback && (
            <div
              role={taskFeedback.type === 'error' ? 'alert' : 'status'}
              className={`rounded-2xl border p-3 text-xs sm:text-sm font-bold flex items-center gap-2 ${
                taskFeedback.type === 'error'
                  ? 'bg-rose-50 border-rose-300 text-rose-900'
                  : 'bg-emerald-50 border-emerald-300 text-emerald-950'
              }`}
            >
              {taskFeedback.type === 'error' ? (
                <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
              ) : (
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
              )}
              <span>{taskFeedback.text}</span>
            </div>
          )}

          {tasksLoading && rewardTasks.length === 0 ? (
            <div className="py-4 text-center text-xs font-bold text-slate-500 flex items-center justify-center gap-2">
              <Loader2 className="w-4 h-4 animate-spin text-amber-500" />
              <span>Đang tải nhiệm vụ...</span>
            </div>
          ) : rewardTasks.length === 0 ? (
            <p className="rounded-2xl bg-amber-50/50 border border-dashed border-amber-200 p-4 text-xs sm:text-sm font-bold text-slate-600 text-center">
              Hôm nay chưa có nhiệm vụ thưởng nào. Khi Bố/Mẹ giao việc, bé làm xong sẽ được cộng thêm phút nhé!
            </p>
          ) : (
            <div className="space-y-3">
              {rewardTasks.map((task) => {
                const isExpanded = expandedTaskId === task.id;
                const isSubmittingThis = submittingTaskId === task.id;
                return (
                  <div
                    key={task.id}
                    className={`rounded-2xl border-2 p-4 space-y-2.5 transition-colors ${
                      task.status === 'approved'
                        ? 'bg-emerald-50/50 border-emerald-200'
                        : task.status === 'submitted'
                          ? 'bg-sky-50/50 border-sky-200'
                          : task.status === 'rejected'
                            ? 'bg-slate-50 border-slate-200'
                            : 'bg-[#FFFDF7] border-amber-200'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 space-y-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-amber-200/90 text-amber-950 text-xs font-black">
                            <Gift className="w-3 h-3 text-amber-800" />
                            +{task.rewardMinutes} phút
                          </span>
                          <span className="text-sm sm:text-base font-black text-slate-900">
                            {task.title}
                          </span>
                        </div>
                        {task.description && (
                          <p className="text-xs font-semibold text-slate-600">{task.description}</p>
                        )}
                        {task.childNote && task.status !== 'assigned' && (
                          <p className="text-xs font-bold text-sky-800">
                            💌 Bé nhắn: “{task.childNote}”
                          </p>
                        )}
                        {task.parentNote && (
                          <p className="text-xs font-bold text-slate-700">
                            💬 Bố/Mẹ nhắn: “{task.parentNote}”
                          </p>
                        )}
                      </div>

                      <div className="shrink-0">
                        {task.status === 'assigned' && !isExpanded && (
                          <button
                            type="button"
                            onClick={() => {
                              setExpandedTaskId(task.id);
                              setTaskNoteDraft('');
                            }}
                            className="btn-toy px-3.5 py-2 bg-emerald-500 hover:bg-emerald-600 border-emerald-700 text-white text-xs"
                          >
                            Con đã làm xong!
                          </button>
                        )}
                        {task.status === 'submitted' && (
                          <span className="inline-block px-3 py-1 rounded-full bg-sky-100 text-sky-900 text-xs font-black">
                            Đang chờ duyệt
                          </span>
                        )}
                        {task.status === 'approved' && (
                          <span className="inline-block px-3 py-1 rounded-full bg-emerald-100 text-emerald-900 text-xs font-black">
                            Đã thưởng +{task.rewardMinutes}p
                          </span>
                        )}
                        {task.status === 'rejected' && (
                          <span className="inline-block px-3 py-1 rounded-full bg-rose-100 text-rose-800 text-xs font-black">
                            Chưa đạt
                          </span>
                        )}
                      </div>
                    </div>

                    {task.status === 'assigned' && isExpanded && (
                      <div className="pt-2 border-t border-amber-200/80 flex flex-col sm:flex-row gap-2 animate-pop-in">
                        <input
                          type="text"
                          maxLength={500}
                          value={taskNoteDraft}
                          onChange={(e) => setTaskNoteDraft(e.target.value)}
                          placeholder="Ghi chú cho Bố/Mẹ (không bắt buộc)..."
                          className="flex-1 rounded-xl border-2 border-amber-200 bg-white px-3 py-2 text-xs sm:text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-emerald-400"
                        />
                        <div className="flex gap-2 shrink-0">
                          <button
                            type="button"
                            disabled={isSubmittingThis}
                            onClick={() => handleSubmitRewardTask(task.id)}
                            className="btn-toy flex-1 sm:flex-none inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-emerald-500 hover:bg-emerald-600 border-emerald-700 disabled:opacity-60 text-white text-xs"
                          >
                            {isSubmittingThis ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <CheckCircle2 className="w-3.5 h-3.5" />
                            )}
                            <span>Gửi ngay</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setExpandedTaskId(null)}
                            className="px-3 py-2 rounded-xl bg-white border border-slate-200 text-xs font-bold text-slate-600"
                          >
                            Hủy
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Clean "Xin Bố/Mẹ" Card */}
        <section className="bg-white border-2 border-sky-200 rounded-3xl shadow-storybook p-6 space-y-4">
          <h2 className="text-lg font-black text-slate-900 flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-amber-500" />
            <span>Xin Bố/Mẹ</span>
          </h2>

          {isReal ? (
            <p className="rounded-2xl bg-amber-50 border border-amber-200 p-4 text-sm font-bold text-amber-950">
              Em hãy bấm vào biểu tượng Guardy ở góc dưới màn hình máy tính để gửi lời nhắn cho Bố/Mẹ nhé!
            </p>
          ) : (
            <form onSubmit={handleSubmitRequest} className="space-y-4">
              {/* 2 Big Icon Buttons */}
              <div className="grid grid-cols-2 gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setReqType('extra_time');
                    setRequestedValue('+15 phút');
                  }}
                  className={`p-3.5 rounded-2xl border-2 font-black text-sm flex items-center justify-center gap-2 transition-all ${
                    reqType === 'extra_time'
                      ? 'bg-sky-100 border-sky-400 text-sky-950'
                      : 'bg-slate-50 border-slate-200 text-slate-600 hover:bg-sky-50/50'
                  }`}
                >
                  <Clock className="w-5 h-5 text-sky-600" />
                  <span>Thêm giờ</span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setReqType('false_positive');
                    setRequestedValue('olm.vn');
                  }}
                  className={`p-3.5 rounded-2xl border-2 font-black text-sm flex items-center justify-center gap-2 transition-all ${
                    reqType === 'false_positive'
                      ? 'bg-amber-100 border-amber-400 text-amber-950'
                      : 'bg-slate-50 border-slate-200 text-slate-600 hover:bg-amber-50/50'
                  }`}
                >
                  <Globe className="w-5 h-5 text-amber-600" />
                  <span>Mở trang web</span>
                </button>
              </div>

              {/* Quick-Pick Chips */}
              <div className="space-y-2">
                <div className="flex flex-wrap gap-2">
                  {(reqType === 'extra_time' ? EXTRA_TIME_CHIPS : DOMAIN_CHIPS).map((chip) => (
                    <button
                      key={chip}
                      type="button"
                      onClick={() => setRequestedValue(chip)}
                      className={`px-3.5 py-1.5 rounded-full text-xs font-extrabold border transition-colors ${
                        requestedValue === chip
                          ? 'bg-sky-500 text-white border-sky-600'
                          : 'bg-amber-50 text-slate-800 border-amber-200 hover:bg-amber-100'
                      }`}
                    >
                      {chip}
                    </button>
                  ))}
                </div>

                {reqType === 'false_positive' && (
                  <input
                    type="text"
                    required
                    maxLength={80}
                    value={requestedValue}
                    onChange={(e) => setRequestedValue(e.target.value)}
                    placeholder="Nhập tên trang web (VD: olm.vn)"
                    className="w-full rounded-2xl border-2 border-slate-200 px-3.5 py-2 text-sm font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                  />
                )}
              </div>

              {/* Reason Chips + 1 Text Box */}
              <div className="space-y-2">
                <div className="flex flex-wrap gap-1.5">
                  {REASON_CHIPS.map((chip) => (
                    <button
                      key={chip}
                      type="button"
                      onClick={() => setReason(chip)}
                      className={`px-3 py-1 rounded-full text-xs font-bold border transition-colors ${
                        reason === chip
                          ? 'bg-emerald-500 text-white border-emerald-600'
                          : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-emerald-50'
                      }`}
                    >
                      {chip}
                    </button>
                  ))}
                </div>

                <input
                  type="text"
                  required
                  minLength={3}
                  maxLength={160}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Viết lời nhắn gửi Bố/Mẹ..."
                  className="w-full rounded-2xl border-2 border-slate-200 px-4 py-2.5 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full btn-toy inline-flex items-center justify-center gap-2 py-3 px-6 bg-sky-500 hover:bg-sky-600 border-sky-700 disabled:opacity-60 text-white text-sm"
              >
                <Send className="w-4 h-4" />
                <span>{submitting ? 'Đang gửi...' : 'Gửi ngay'}</span>
              </button>
            </form>
          )}

          {!isReal && feedback && (
            <div
              role={feedback.type === 'error' ? 'alert' : 'status'}
              className={`rounded-2xl border p-3 text-xs sm:text-sm font-bold flex items-center gap-2 ${
                feedback.type === 'error'
                  ? 'bg-rose-50 border-rose-300 text-rose-900'
                  : 'bg-emerald-50 border-emerald-300 text-emerald-950'
              }`}
            >
              {feedback.type === 'error' ? (
                <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
              ) : (
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
              )}
              <span>{feedback.text}</span>
            </div>
          )}

          {activeChild.requests?.length > 0 && (
            <div className="pt-2 border-t border-slate-100 space-y-1.5">
              {activeChild.requests.slice(0, 2).map((r) => (
                <div
                  key={r.id}
                  className="rounded-2xl bg-[#FFFDF7] border border-amber-100 px-3.5 py-2 text-xs flex items-center justify-between gap-2"
                >
                  <span className="font-bold text-slate-700 truncate">
                    <strong>{r.requestedValue}</strong>: “{r.reason}”
                  </span>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-black shrink-0 ${
                      r.status === 'approved'
                        ? 'bg-emerald-100 text-emerald-900'
                        : r.status === 'rejected'
                          ? 'bg-rose-100 text-rose-900'
                          : 'bg-amber-100 text-amber-900'
                    }`}
                  >
                    {r.status === 'approved'
                      ? 'Được đồng ý'
                      : r.status === 'rejected'
                        ? 'Hẹn lần sau'
                        : 'Đang chờ'}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Collapsed "Xem lịch sử" Toggle at the Bottom */}
        <div className="text-center">
          <button
            type="button"
            onClick={() => setShowHistory((prev) => !prev)}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-white/90 hover:bg-white border border-amber-200 text-xs font-extrabold text-slate-700 shadow-2xs transition-colors"
          >
            <span>{showHistory ? 'Ẩn lịch sử' : 'Xem lịch sử'}</span>
            {showHistory ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>
        </div>

        {showHistory && (
          <section className="bg-white border-2 border-amber-200 rounded-3xl shadow-storybook p-5 space-y-4 animate-pop-in">
            {activeChild.groupUsage && (
              <div className="grid grid-cols-3 gap-2 text-xs text-center">
                <div className="rounded-2xl bg-emerald-50 p-2.5">
                  <span className="block font-bold text-emerald-800">Học tập</span>
                  <strong className="text-sm font-black text-slate-900">
                    {activeChild.groupUsage.study}p
                  </strong>
                </div>
                <div className="rounded-2xl bg-amber-50 p-2.5">
                  <span className="block font-bold text-amber-800">Trò chơi</span>
                  <strong className="text-sm font-black text-slate-900">
                    {activeChild.groupUsage.games}p
                  </strong>
                </div>
                <div className="rounded-2xl bg-sky-50 p-2.5">
                  <span className="block font-bold text-sky-800">Giải trí</span>
                  <strong className="text-sm font-black text-slate-900">
                    {activeChild.groupUsage.entertainment}p
                  </strong>
                </div>
              </div>
            )}

            <p className="text-xs font-bold text-emerald-800 bg-emerald-50/70 rounded-2xl px-3.5 py-2.5 text-center">
              ✓ Guardy tôn trọng riêng tư: không đọc tin nhắn và không chụp màn hình của em.
            </p>

            {childAuditLogs.length > 0 && (
              <div className="space-y-2">
                <p className="text-xs font-extrabold text-slate-600">Thay đổi gần đây từ Bố/Mẹ:</p>
                {childAuditLogs.slice(0, 5).map((log) => (
                  <div
                    key={log.id}
                    className="rounded-xl bg-[#FFFDF7] border border-amber-100 px-3 py-2 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-1"
                  >
                    <span className="font-semibold text-slate-700">
                      <strong className="text-slate-900">{log.actor}</strong>: {log.newValue}
                    </span>
                    <span className="text-[11px] text-slate-400 shrink-0">{log.timestamp}</span>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
