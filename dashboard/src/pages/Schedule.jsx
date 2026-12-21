import React, { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, Clock, Loader2, Save } from 'lucide-react';
import ActivePolicyBanner from '../components/ActivePolicyBanner';
import { apiClient } from '../services/apiClient';

const DAY_NAMES = ['Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7', 'Chủ nhật'];

function formatSlotRange(slotIdx) {
  const startMin = slotIdx * 30;
  const endMin = (slotIdx + 1) * 30;
  const fmt = (m) => {
    const hh = String(Math.floor(m / 60) % 24).padStart(2, '0');
    const mm = String(m % 60).padStart(2, '0');
    return `${hh}:${mm}`;
  };
  return `${fmt(startMin)}–${fmt(endMin)}`;
}

export default function Schedule({ activeChild, activeDevice, onStateChange }) {
  const [weekdayLimitMin, setWeekdayLimitMin] = useState(activeChild.schedule.weekdayLimitMin);
  const [weekendLimitMin, setWeekendLimitMin] = useState(activeChild.schedule.weekendLimitMin);
  const [studyUnlimited, setStudyUnlimited] = useState(activeChild.schedule.groupLimits.studyUnlimited);
  const [studyMin, setStudyMin] = useState(activeChild.schedule.groupLimits.studyMin);
  const [gamesMin, setGamesMin] = useState(activeChild.schedule.groupLimits.gamesMin);
  const [entertainmentMin, setEntertainmentMin] = useState(activeChild.schedule.groupLimits.entertainmentMin);

  const [matrix, setMatrix] = useState(activeChild.schedule.matrix);
  const [isDragging, setIsDragging] = useState(false);
  const [dragValue, setDragValue] = useState(1);

  const [savingQuotas, setSavingQuotas] = useState(false);
  const [savingMatrix, setSavingMatrix] = useState(false);
  const [dirtyQuotas, setDirtyQuotas] = useState(false);
  const [dirtyMatrix, setDirtyMatrix] = useState(false);
  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    setWeekdayLimitMin(activeChild.schedule.weekdayLimitMin);
    setWeekendLimitMin(activeChild.schedule.weekendLimitMin);
    setStudyUnlimited(activeChild.schedule.groupLimits.studyUnlimited);
    setStudyMin(activeChild.schedule.groupLimits.studyMin);
    setGamesMin(activeChild.schedule.groupLimits.gamesMin);
    setEntertainmentMin(activeChild.schedule.groupLimits.entertainmentMin);
    setMatrix(activeChild.schedule.matrix);
    setDirtyQuotas(false);
    setDirtyMatrix(false);
    setFeedback(null);
  }, [activeChild]);

  useEffect(() => {
    const handlePointerUp = () => setIsDragging(false);
    window.addEventListener('pointerup', handlePointerUp);
    return () => window.removeEventListener('pointerup', handlePointerUp);
  }, []);

  const allowedSlotsCount = useMemo(
    () => matrix.reduce((total, row) => total + row.reduce((s, cell) => s + (cell ? 1 : 0), 0), 0),
    [matrix]
  );

  const updateCell = (dayIdx, slotIdx, nextVal) => {
    setDirtyMatrix(true);
    setMatrix((prev) =>
      prev.map((row, rIdx) =>
        rIdx === dayIdx ? row.map((cell, cIdx) => (cIdx === slotIdx ? nextVal : cell)) : row
      )
    );
  };

  const handleCellPointerDown = (dayIdx, slotIdx, e) => {
    e.preventDefault();
    const nextVal = matrix[dayIdx][slotIdx] === 1 ? 0 : 1;
    setIsDragging(true);
    setDragValue(nextVal);
    updateCell(dayIdx, slotIdx, nextVal);
  };

  const handleCellPointerEnter = (dayIdx, slotIdx) => {
    if (!isDragging) return;
    updateCell(dayIdx, slotIdx, dragValue);
  };

  const toggleDayRow = (dayIdx) => {
    setDirtyMatrix(true);
    const hasZero = matrix[dayIdx].some((v) => v === 0);
    const targetVal = hasZero ? 1 : 0;
    setMatrix((prev) =>
      prev.map((row, rIdx) => (rIdx === dayIdx ? row.map(() => targetVal) : row))
    );
  };

  const applyPreset = (preset) => {
    setDirtyMatrix(true);
    setMatrix(
      Array.from({ length: 7 }, (_, day) =>
        Array.from({ length: 48 }, (__, slot) => {
          if (preset === 'school') return slot >= 14 && slot <= 41 ? 1 : 0;
          if (preset === 'evening') {
            return day >= 5 ? (slot >= 16 && slot <= 41 ? 1 : 0) : (slot >= 36 && slot <= 41 ? 1 : 0);
          }
          if (preset === 'sleep_lock') return slot >= 13 && slot <= 42 ? 1 : 0;
          return 0;
        })
      )
    );
  };

  const handleSaveQuotas = async (e) => {
    e.preventDefault();
    setSavingQuotas(true);
    setFeedback(null);
    try {
      const res = await apiClient.saveScheduleQuotas(
        activeChild.id,
        activeDevice?.id || '',
        {
          weekdayLimitMin: Number(weekdayLimitMin),
          weekendLimitMin: Number(weekendLimitMin),
          groupLimits: {
            studyUnlimited,
            studyMin: Number(studyMin),
            gamesMin: Number(gamesMin),
            entertainmentMin: Number(entertainmentMin),
          },
        },
        activeChild
      );
      if (res.state) onStateChange(res.state);
      setDirtyQuotas(false);
      setFeedback({
        title: 'Đã lưu hạn mức thời gian',
        detail: `Ngày thường ${weekdayLimitMin}p · Cuối tuần ${weekendLimitMin}p · Trò chơi ${gamesMin}p · Giải trí ${entertainmentMin}p.`,
        version: res.policyVersion,
      });
    } catch (err) {
      setFeedback({ title: 'Lỗi lưu hạn mức', detail: err.message, isError: true });
    } finally {
      setSavingQuotas(false);
    }
  };

  const handleSaveMatrix = async () => {
    setSavingMatrix(true);
    setFeedback(null);
    try {
      const res = await apiClient.saveScheduleMatrix(
        activeChild.id,
        activeDevice?.id || '',
        matrix,
        activeChild
      );
      if (res.state) onStateChange(res.state);
      setDirtyMatrix(false);
      setFeedback({
        title: 'Đã lưu ma trận lịch tuần 7×48',
        detail: `Tổng cộng ${res.totalSlots} khung 30 phút được phép dùng (${(res.totalSlots * 0.5).toFixed(1)} giờ/tuần).`,
        version: res.policyVersion,
      });
    } catch (err) {
      setFeedback({ title: 'Lỗi lưu ma trận', detail: err.message, isError: true });
    } finally {
      setSavingMatrix(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">
            Quản lý Thời gian &amp; Ma trận lịch tuần 7×48
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Thiết lập hạn mức ngày thường/cuối tuần, ngân sách theo nhóm ứng dụng và khung giờ 30 phút cho {activeChild.name}.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs text-slate-600 self-start">
          <Clock className="w-3.5 h-3.5 text-indigo-600" />
          Cảnh báo trước 10p · 5p · 1p (+60s ân hạn)
        </span>
      </div>

      {/* Active Policy Banner (compact) */}
      <ActivePolicyBanner activeChild={activeChild} activeDevice={activeDevice} compact />

      {/* Feedback Banner */}
      {feedback && (
        <div
          role="status"
          className={`rounded-xl border p-3.5 text-xs sm:text-sm flex items-center justify-between gap-3 ${feedback.isError
            ? 'border-rose-200 bg-rose-50 text-rose-800'
            : 'border-emerald-200 bg-emerald-50 text-emerald-800'
            }`}
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>
              <strong>{feedback.title}</strong> — {feedback.detail}
            </span>
          </div>
          {feedback.version && (
            <span className="text-[11px] font-mono bg-white/80 px-2 py-0.5 rounded border border-emerald-200 shrink-0">
              v{feedback.version} · HMAC OK
            </span>
          )}
        </div>
      )}

      {/* Quotas & Group Limits Form */}
      <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Hạn mức sử dụng hằng ngày &amp; Ngân sách theo nhóm
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Thay đổi có hiệu lực trên máy trẻ trong vòng 60 giây.
            </p>
          </div>
          {dirtyQuotas && (
            <span className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-800 border border-amber-200">
              Có thay đổi chưa lưu
            </span>
          )}
        </div>

        <form onSubmit={handleSaveQuotas} className="space-y-5">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
              <label htmlFor="weekday-limit" className="block text-sm font-semibold text-slate-800">
                Ngày thường (Thứ 2 – Thứ 6)
              </label>
              <p className="text-xs text-slate-500 mt-0.5 mb-2.5">Từ 15 đến 720 phút/ngày</p>
              <div className="flex items-center gap-2">
                <input
                  id="weekday-limit"
                  type="number"
                  required
                  min={15}
                  max={720}
                  step={5}
                  value={weekdayLimitMin}
                  onChange={(e) => {
                    setWeekdayLimitMin(e.target.value);
                    setDirtyQuotas(true);
                  }}
                  className="w-32 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
                <span className="text-sm text-slate-600">phút / ngày</span>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
              <label htmlFor="weekend-limit" className="block text-sm font-semibold text-slate-800">
                Cuối tuần (Thứ 7 – Chủ nhật)
              </label>
              <p className="text-xs text-slate-500 mt-0.5 mb-2.5">Từ 15 đến 720 phút/ngày</p>
              <div className="flex items-center gap-2">
                <input
                  id="weekend-limit"
                  type="number"
                  required
                  min={15}
                  max={720}
                  step={5}
                  value={weekendLimitMin}
                  onChange={(e) => {
                    setWeekendLimitMin(e.target.value);
                    setDirtyQuotas(true);
                  }}
                  className="w-32 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
                <span className="text-sm text-slate-600">phút / ngày</span>
              </div>
            </div>
          </div>

          <div>
            <h3 className="text-sm font-semibold text-slate-800 mb-2.5">
              Hạn mức riêng theo nhóm ứng dụng
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-3.5 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-emerald-900">Học tập</span>
                  <label className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-800 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={studyUnlimited}
                      onChange={(e) => {
                        setStudyUnlimited(e.target.checked);
                        setDirtyQuotas(true);
                      }}
                      className="rounded border-emerald-300 text-emerald-600 focus:ring-emerald-500"
                    />
                    Không giới hạn
                  </label>
                </div>
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    min={15}
                    max={720}
                    step={5}
                    disabled={studyUnlimited}
                    value={studyMin}
                    onChange={(e) => {
                      setStudyMin(e.target.value);
                      setDirtyQuotas(true);
                    }}
                    className="w-28 rounded-xl border border-slate-200 bg-white disabled:bg-slate-100 disabled:text-slate-400 px-3 py-1.5 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                  <span className="text-xs text-slate-600">phút / ngày</span>
                </div>
              </div>

              <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-3.5 space-y-2">
                <span className="block text-sm font-semibold text-amber-900">Trò chơi</span>
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    required
                    min={0}
                    max={360}
                    step={5}
                    value={gamesMin}
                    onChange={(e) => {
                      setGamesMin(e.target.value);
                      setDirtyQuotas(true);
                    }}
                    className="w-28 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-amber-500"
                  />
                  <span className="text-xs text-slate-600">phút / ngày</span>
                </div>
              </div>

              <div className="rounded-xl border border-sky-200 bg-sky-50/40 p-3.5 space-y-2">
                <span className="block text-sm font-semibold text-sky-900">Giải trí</span>
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    required
                    min={0}
                    max={360}
                    step={5}
                    value={entertainmentMin}
                    onChange={(e) => {
                      setEntertainmentMin(e.target.value);
                      setDirtyQuotas(true);
                    }}
                    className="w-28 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-sky-500"
                  />
                  <span className="text-xs text-slate-600">phút / ngày</span>
                </div>
              </div>
            </div>
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingQuotas}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold shadow-sm transition-colors"
            >
              {savingQuotas ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
              Lưu hạn mức
            </button>
          </div>
        </form>
      </section>

      {/* 7x48 Weekly Schedule Matrix */}
      <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Ma trận lịch tuần 7 × 48 (Khung 30 phút)
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Nhấn hoặc giữ chuột kéo (drag-to-select) để bật/tắt khung giờ cho phép dùng máy. Ngoài giờ cho phép, máy khóa trong 5 giây.
            </p>
          </div>
          <div className="flex items-center gap-4 text-xs shrink-0 flex-wrap">
            {dirtyMatrix && (
              <span className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-800 border border-amber-200">
                Ma trận chưa lưu
              </span>
            )}
            <span className="inline-flex items-center gap-1.5 text-slate-700">
              <span className="w-4 h-4 rounded bg-emerald-500 inline-block" />
              Cho phép dùng
            </span>
            <span className="inline-flex items-center gap-1.5 text-slate-700">
              <span className="w-4 h-4 rounded bg-slate-200 border border-slate-300 inline-block" />
              Khóa máy
            </span>
          </div>
        </div>

        {/* Presets */}
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-slate-500 mr-1">Mẫu nhanh:</span>
          <button
            type="button"
            onClick={() => applyPreset('school')}
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-medium text-slate-700"
          >
            Giờ học &amp; tối (07:00–21:00)
          </button>
          <button
            type="button"
            onClick={() => applyPreset('evening')}
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-medium text-slate-700"
          >
            Chỉ buổi tối (18:00–21:00)
          </button>
          <button
            type="button"
            onClick={() => applyPreset('sleep_lock')}
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-medium text-slate-700"
          >
            Khóa giờ ngủ (21:30–06:30)
          </button>
          <button
            type="button"
            onClick={() => applyPreset('clear')}
            className="px-2.5 py-1.5 rounded-lg border border-rose-200 bg-rose-50 hover:bg-rose-100 text-xs font-medium text-rose-700"
          >
            Khóa toàn bộ
          </button>
        </div>

        {/* Scrollable Grid */}
        <div className="matrix-scroll overflow-x-auto border border-slate-200 rounded-xl select-none">
          <div className="min-w-[840px] p-3 bg-white">
            {/* Hour Header Row */}
            <div
              className="grid items-center mb-1.5"
              style={{ gridTemplateColumns: '88px repeat(48, minmax(14px, 1fr))' }}
            >
              <div className="sticky left-0 bg-white z-10 text-[11px] font-semibold text-slate-500 pr-2">
                Ngày \ Giờ
              </div>
              {Array.from({ length: 24 }, (_, h) => (
                <div
                  key={h}
                  className="col-span-2 text-center text-[10px] font-mono text-slate-500 border-l border-slate-100"
                >
                  {String(h).padStart(2, '0')}
                </div>
              ))}
            </div>

            {/* 7 Day Rows */}
            <div className="space-y-1">
              {DAY_NAMES.map((dayName, dayIdx) => (
                <div
                  key={dayName}
                  className="grid items-center gap-0.5"
                  style={{ gridTemplateColumns: '88px repeat(48, minmax(14px, 1fr))' }}
                >
                  <button
                    type="button"
                    onClick={() => toggleDayRow(dayIdx)}
                    title={`Nhấn để bật/tắt cả ngày ${dayName}`}
                    className="sticky left-0 bg-white z-10 text-left text-xs font-semibold text-slate-700 hover:text-indigo-600 pr-2 py-1"
                  >
                    {dayName}
                  </button>

                  {matrix[dayIdx].map((cellVal, slotIdx) => {
                    const allowed = cellVal === 1;
                    return (
                      <button
                        key={slotIdx}
                        type="button"
                        onPointerDown={(e) => handleCellPointerDown(dayIdx, slotIdx, e)}
                        onPointerEnter={() => handleCellPointerEnter(dayIdx, slotIdx)}
                        title={`${dayName} · ${formatSlotRange(slotIdx)}`}
                        aria-label={`${dayName} ${formatSlotRange(slotIdx)}`}
                        className={`h-7 rounded-[4px] border transition-colors cursor-crosshair ${allowed
                          ? 'bg-emerald-500 border-emerald-600 hover:bg-emerald-600'
                          : 'bg-slate-200/80 border-slate-300/70 hover:bg-slate-300'
                          }`}
                      />
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
          <div className="text-xs text-slate-500">
            Tổng khung giờ cho phép trong tuần:{' '}
            <strong className="text-slate-800">
              {allowedSlotsCount} khung ({(allowedSlotsCount * 0.5).toFixed(1).replace('.0', '')} giờ/tuần)
            </strong>
          </div>
          <button
            type="button"
            disabled={savingMatrix}
            onClick={handleSaveMatrix}
            className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold shadow-sm transition-colors"
          >
            {savingMatrix ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
            Lưu thay đổi
          </button>
        </div>
      </section>
    </div>
  );
}

