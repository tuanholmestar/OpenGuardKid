import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Film,
  Gamepad2,
  Loader2,
  Minus,
  Plus,
  Save,
  X,
} from 'lucide-react';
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

function clampMinutes(val, min = 15, max = 720) {
  const n = Number(val);
  if (!Number.isFinite(n)) return min;
  return Math.min(max, Math.max(min, n));
}

export default function Schedule({ activeChild, activeDevice, onStateChange }) {
  const [weekdayLimitMin, setWeekdayLimitMin] = useState(activeChild.schedule.weekdayLimitMin);
  const [weekendLimitMin, setWeekendLimitMin] = useState(activeChild.schedule.weekendLimitMin);
  const [studyUnlimited, setStudyUnlimited] = useState(activeChild.schedule.groupLimits.studyUnlimited);
  const [studyMin, setStudyMin] = useState(activeChild.schedule.groupLimits.studyMin);
  const [gamesMin, setGamesMin] = useState(activeChild.schedule.groupLimits.gamesMin);
  const [entertainmentMin, setEntertainmentMin] = useState(activeChild.schedule.groupLimits.entertainmentMin);
  const [showGroupLimits, setShowGroupLimits] = useState(false);

  const [matrix, setMatrix] = useState(activeChild.schedule.matrix);
  const [isDragging, setIsDragging] = useState(false);
  const [dragValue, setDragValue] = useState(1);

  const [savingQuotas, setSavingQuotas] = useState(false);
  const [savingMatrix, setSavingMatrix] = useState(false);
  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    setWeekdayLimitMin(activeChild.schedule.weekdayLimitMin);
    setWeekendLimitMin(activeChild.schedule.weekendLimitMin);
    setStudyUnlimited(activeChild.schedule.groupLimits.studyUnlimited);
    setStudyMin(activeChild.schedule.groupLimits.studyMin);
    setGamesMin(activeChild.schedule.groupLimits.gamesMin);
    setEntertainmentMin(activeChild.schedule.groupLimits.entertainmentMin);
    setMatrix(activeChild.schedule.matrix);
    setFeedback(null);
  }, [activeChild]);

  useEffect(() => {
    const handlePointerUp = () => setIsDragging(false);
    window.addEventListener('pointerup', handlePointerUp);
    return () => window.removeEventListener('pointerup', handlePointerUp);
  }, []);

  const allowedHours = useMemo(() => {
    const slots = matrix.reduce(
      (total, row) => total + row.reduce((s, cell) => s + (cell ? 1 : 0), 0),
      0
    );
    return (slots * 0.5).toFixed(1).replace('.0', '');
  }, [matrix]);

  const updateCell = (dayIdx, slotIdx, nextVal) => {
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
    const hasZero = matrix[dayIdx].some((v) => v === 0);
    const targetVal = hasZero ? 1 : 0;
    setMatrix((prev) =>
      prev.map((row, rIdx) => (rIdx === dayIdx ? row.map(() => targetVal) : row))
    );
  };

  const applyPreset = (preset) => {
    setMatrix(
      Array.from({ length: 7 }, (_, day) =>
        Array.from({ length: 48 }, (__, slot) => {
          if (preset === 'school') {
            // Ngày học: 07:00 - 21:00
            return slot >= 14 && slot <= 41 ? 1 : 0;
          }
          if (preset === 'weekend') {
            // Ngày thường chỉ tối 18:00-21:00, Cuối tuần thoải mái 08:00-21:30
            return day >= 5
              ? slot >= 16 && slot <= 42
                ? 1
                : 0
              : slot >= 36 && slot <= 41
                ? 1
                : 0;
          }
          if (preset === 'open_all') {
            return 1;
          }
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
      setFeedback({ text: 'Đã lưu hạn mức thời gian!' });
    } catch (err) {
      setFeedback({ text: err.message || 'Không lưu được hạn mức.', isError: true });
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
      setFeedback({ text: 'Đã lưu lịch dùng máy trong tuần!' });
    } catch (err) {
      setFeedback({ text: err.message || 'Không lưu được lịch tuần.', isError: true });
    } finally {
      setSavingMatrix(false);
    }
  };

  return (
    <div className="space-y-5">
      <ActivePolicyBanner activeChild={activeChild} activeDevice={activeDevice} />

      {feedback && (
        <div
          role="status"
          className={`rounded-2xl border px-4 py-3 text-xs sm:text-sm font-bold flex items-center justify-between gap-3 ${
            feedback.isError
              ? 'border-rose-300 bg-rose-50 text-rose-900'
              : 'border-emerald-300 bg-emerald-50 text-emerald-950'
          }`}
        >
          <div className="flex items-center gap-2">
            {feedback.isError ? (
              <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
            ) : (
              <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            )}
            <span>{feedback.text}</span>
          </div>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="opacity-60 hover:opacity-100"
            aria-label="Đóng"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Clean 2-Column Daily Limits Bar + Collapsible Per-Group Limits */}
      <section className="bg-white border border-slate-200/90 rounded-3xl shadow-storybook p-5 sm:p-6">
        <form onSubmit={handleSaveQuotas} className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <h1 className="text-lg sm:text-xl font-black text-slate-900">
              Thời lượng mỗi ngày của {activeChild.name}
            </h1>
            <button
              type="submit"
              disabled={savingQuotas}
              className="btn-toy inline-flex items-center justify-center gap-1.5 px-5 py-2.5 bg-sky-600 hover:bg-sky-700 border-sky-800 disabled:opacity-60 text-white text-xs sm:text-sm self-start sm:self-auto"
            >
              {savingQuotas ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
              <span>Lưu hạn mức</span>
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {/* Weekday Stepper */}
            <div className="rounded-2xl border border-sky-200/80 bg-sky-50/50 p-4 flex items-center justify-between gap-3">
              <div>
                <label htmlFor="weekday-limit" className="block text-sm font-black text-slate-900">
                  Hạn mức ngày thường
                </label>
                <span className="text-xs font-semibold text-slate-500">Thứ 2 – Thứ 6</span>
              </div>
              <div className="inline-flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setWeekdayLimitMin((v) => clampMinutes(Number(v) - 15))}
                  className="w-8 h-8 rounded-xl bg-white border border-slate-200 hover:bg-sky-100 flex items-center justify-center text-slate-700"
                  aria-label="Giảm 15 phút ngày thường"
                >
                  <Minus className="w-3.5 h-3.5" />
                </button>
                <input
                  id="weekday-limit"
                  type="number"
                  required
                  min={15}
                  max={720}
                  step={5}
                  value={weekdayLimitMin}
                  onChange={(e) => setWeekdayLimitMin(e.target.value)}
                  className="w-20 text-center rounded-xl border-2 border-sky-200 bg-white px-2 py-1.5 text-sm font-black text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
                <button
                  type="button"
                  onClick={() => setWeekdayLimitMin((v) => clampMinutes(Number(v) + 15))}
                  className="w-8 h-8 rounded-xl bg-white border border-slate-200 hover:bg-sky-100 flex items-center justify-center text-slate-700"
                  aria-label="Tăng 15 phút ngày thường"
                >
                  <Plus className="w-3.5 h-3.5" />
                </button>
                <span className="text-xs font-bold text-slate-600">phút</span>
              </div>
            </div>

            {/* Weekend Stepper */}
            <div className="rounded-2xl border border-slate-200/90 bg-slate-50/70 p-4 flex items-center justify-between gap-3">
              <div>
                <label htmlFor="weekend-limit" className="block text-sm font-black text-slate-900">
                  Cuối tuần
                </label>
                <span className="text-xs font-semibold text-slate-500">Thứ 7 – Chủ nhật</span>
              </div>
              <div className="inline-flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setWeekendLimitMin((v) => clampMinutes(Number(v) - 15))}
                  className="w-8 h-8 rounded-xl bg-white border border-slate-200 hover:bg-sky-100 flex items-center justify-center text-slate-700"
                  aria-label="Giảm 15 phút cuối tuần"
                >
                  <Minus className="w-3.5 h-3.5" />
                </button>
                <input
                  id="weekend-limit"
                  type="number"
                  required
                  min={15}
                  max={720}
                  step={5}
                  value={weekendLimitMin}
                  onChange={(e) => setWeekendLimitMin(e.target.value)}
                  className="w-20 text-center rounded-xl border-2 border-slate-200 bg-white px-2 py-1.5 text-sm font-black text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
                <button
                  type="button"
                  onClick={() => setWeekendLimitMin((v) => clampMinutes(Number(v) + 15))}
                  className="w-8 h-8 rounded-xl bg-white border border-slate-200 hover:bg-sky-100 flex items-center justify-center text-slate-700"
                  aria-label="Tăng 15 phút cuối tuần"
                >
                  <Plus className="w-3.5 h-3.5" />
                </button>
                <span className="text-xs font-bold text-slate-600">phút</span>
              </div>
            </div>
          </div>

          {/* Collapsible Per-Group Limits Toggle */}
          <div>
            <button
              type="button"
              onClick={() => setShowGroupLimits((prev) => !prev)}
              className="inline-flex items-center gap-1.5 text-xs font-extrabold text-slate-600 hover:text-sky-700 transition-colors"
            >
              <span>Giới hạn theo nhóm ứng dụng</span>
              {showGroupLimits ? (
                <ChevronUp className="w-3.5 h-3.5" />
              ) : (
                <ChevronDown className="w-3.5 h-3.5" />
              )}
            </button>

            {showGroupLimits && (
              <div className="mt-3 grid grid-cols-1 md:grid-cols-3 gap-3 animate-pop-in">
                <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-black text-slate-900 flex items-center gap-1.5">
                      <BookOpen className="w-3.5 h-3.5 text-sky-600" />
                      Học tập
                    </span>
                    <label className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-700 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={studyUnlimited}
                        onChange={(e) => setStudyUnlimited(e.target.checked)}
                        className="rounded border-slate-300 text-sky-600"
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
                      onChange={(e) => setStudyMin(e.target.value)}
                      className="w-24 rounded-xl border border-slate-200 bg-white disabled:bg-slate-100 disabled:text-slate-400 px-3 py-1.5 text-xs font-black focus:outline-none focus:ring-2 focus:ring-sky-400"
                    />
                    <span className="text-xs font-bold text-slate-600">phút</span>
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-3.5 space-y-2">
                  <span className="text-xs font-black text-slate-900 flex items-center gap-1.5">
                    <Gamepad2 className="w-3.5 h-3.5 text-sky-600" />
                    Trò chơi
                  </span>
                  <div className="flex items-center gap-2">
                    <input
                      type="number"
                      required
                      min={0}
                      max={360}
                      step={5}
                      value={gamesMin}
                      onChange={(e) => setGamesMin(e.target.value)}
                      className="w-24 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-black focus:outline-none focus:ring-2 focus:ring-sky-400"
                    />
                    <span className="text-xs font-bold text-slate-600">phút</span>
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-3.5 space-y-2">
                  <span className="text-xs font-black text-slate-900 flex items-center gap-1.5">
                    <Film className="w-3.5 h-3.5 text-sky-600" />
                    Giải trí
                  </span>
                  <div className="flex items-center gap-2">
                    <input
                      type="number"
                      required
                      min={0}
                      max={360}
                      step={5}
                      value={entertainmentMin}
                      onChange={(e) => setEntertainmentMin(e.target.value)}
                      className="w-24 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-black focus:outline-none focus:ring-2 focus:ring-sky-400"
                    />
                    <span className="text-xs font-bold text-slate-600">phút</span>
                  </div>
                </div>
              </div>
            )}
          </div>
        </form>
      </section>

      {/* Clean 7x48 Schedule Matrix */}
      <section className="bg-white border border-slate-200/90 rounded-3xl shadow-storybook p-5 sm:p-6 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-black text-slate-900">Khung giờ được dùng máy</h2>
            <p className="text-xs font-semibold text-slate-500 mt-0.5">
              Kéo chuột trên lịch để chọn giờ · Tổng cộng {allowedHours} giờ/tuần
            </p>
          </div>

          {/* Clear 2-Item Legend: Xanh = Được dùng, Xám = Giờ nghỉ */}
          <div className="flex items-center gap-4 text-xs font-extrabold">
            <span className="inline-flex items-center gap-1.5 text-sky-800">
              <span className="w-4 h-4 rounded bg-sky-500 border border-sky-600 inline-block" />
              <span>Được dùng</span>
            </span>
            <span className="inline-flex items-center gap-1.5 text-slate-600">
              <span className="w-4 h-4 rounded bg-slate-200 border border-slate-300 inline-block" />
              <span>Giờ nghỉ</span>
            </span>
          </div>
        </div>

        {/* 3 Short Preset Chips */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => applyPreset('school')}
              className="px-3.5 py-1.5 rounded-full border border-slate-200 bg-white hover:bg-sky-50 hover:border-sky-300 text-xs font-extrabold text-slate-700 hover:text-sky-900 transition-colors"
            >
              Ngày học
            </button>
            <button
              type="button"
              onClick={() => applyPreset('weekend')}
              className="px-3.5 py-1.5 rounded-full border border-slate-200 bg-white hover:bg-sky-50 hover:border-sky-300 text-xs font-extrabold text-slate-700 hover:text-sky-900 transition-colors"
            >
              Cuối tuần
            </button>
            <button
              type="button"
              onClick={() => applyPreset('open_all')}
              className="px-3.5 py-1.5 rounded-full border border-slate-200 bg-white hover:bg-sky-50 hover:border-sky-300 text-xs font-extrabold text-slate-700 hover:text-sky-900 transition-colors"
            >
              Mở toàn bộ
            </button>
          </div>

          <button
            type="button"
            disabled={savingMatrix}
            onClick={handleSaveMatrix}
            className="btn-toy inline-flex items-center gap-1.5 px-5 py-2.5 bg-sky-600 hover:bg-sky-700 border-sky-800 disabled:opacity-60 text-white text-xs sm:text-sm"
          >
            {savingMatrix ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
            <span>Lưu lịch tuần</span>
          </button>
        </div>

        {/* Scrollable 7x48 Grid */}
        <div className="matrix-scroll overflow-x-auto border border-slate-200 rounded-2xl select-none bg-slate-50/40">
          <div className="min-w-[780px] p-3">
            <div
              className="grid items-center mb-1.5"
              style={{ gridTemplateColumns: '84px repeat(48, minmax(13px, 1fr))' }}
            >
              <div className="sticky left-0 bg-slate-50/40 z-10 text-[11px] font-bold text-slate-400">
                Giờ
              </div>
              {Array.from({ length: 24 }, (_, h) => (
                <div
                  key={h}
                  className="col-span-2 text-center text-[10px] font-mono font-bold text-slate-500 border-l border-slate-200/70"
                >
                  {h}h
                </div>
              ))}
            </div>

            <div className="space-y-1">
              {DAY_NAMES.map((dayName, dayIdx) => {
                const isWeekend = dayIdx >= 5;
                return (
                  <div
                    key={dayName}
                    className="grid items-center gap-0.5"
                    style={{ gridTemplateColumns: '84px repeat(48, minmax(13px, 1fr))' }}
                  >
                    <button
                      type="button"
                      onClick={() => toggleDayRow(dayIdx)}
                      title={`Bật/tắt cả ngày ${dayName}`}
                      className={`sticky left-0 z-10 text-left text-xs font-extrabold px-2 py-1 rounded-lg mr-1.5 transition-colors ${
                        isWeekend
                          ? 'bg-sky-50 text-sky-900 hover:bg-sky-100'
                          : 'bg-white text-slate-700 hover:bg-slate-100'
                      }`}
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
                          className={`h-7 rounded-[4px] transition-colors cursor-crosshair ${
                            allowed
                              ? 'bg-sky-500 hover:bg-sky-600'
                              : 'bg-slate-200/80 hover:bg-slate-300'
                          }`}
                        />
                      );
                    })}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
