import React, { useState } from 'react';
import {
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  ShieldCheck,
} from 'lucide-react';

function resolvePolicyMeta(activeChild) {
  const meta = activeChild?.policyMeta || {};
  const policyId = meta.policyId || `POL-${activeChild.id.toUpperCase()}-V01`;
  const isActive =
    typeof meta.isActive === 'boolean' ? meta.isActive : policyId !== 'Chưa kích hoạt';
  const parsedVersion = (() => {
    const m = String(policyId).match(/-V(\d+)$/i);
    return m ? Number(m[1]) : null;
  })();
  const version = meta.version ?? parsedVersion ?? null;
  const hmacRaw = meta.hmacDigest || '';
  const hmacPreview = hmacRaw ? `${hmacRaw.slice(0, 10)}…` : 'Chưa ký';
  const rawUpdated = meta.updatedAt || 'Mới nhất';
  const parsedMs =
    rawUpdated && rawUpdated !== '—' && rawUpdated !== 'Mới nhất'
      ? Date.parse(rawUpdated)
      : NaN;
  const updatedAt = Number.isFinite(parsedMs)
    ? new Date(parsedMs).toLocaleString('vi-VN')
    : rawUpdated;

  return { policyId, isActive, version, hmacRaw, hmacPreview, updatedAt };
}

export default function ActivePolicyBanner({ activeChild, activeDevice }) {
  const [expanded, setExpanded] = useState(false);

  if (!activeChild) return null;

  const allowedSlots = activeChild.schedule.matrix.reduce(
    (sum, row) => sum + row.reduce((acc, cell) => acc + (cell ? 1 : 0), 0),
    0
  );
  const blockedAppsCount = activeChild.apps.filter((a) => a.blocked).length;
  const blockedCatsCount = activeChild.webCategories.filter((c) => c.blocked).length;
  const blockedDomainsCount = (activeChild.customDomains || []).filter(
    (d) => d.mode !== 'allow'
  ).length;

  const { policyId, isActive, version, hmacPreview, updatedAt } = resolvePolicyMeta(activeChild);

  const hasSyncStatus = Boolean(activeDevice) && isActive && version != null;
  const isDeviceSynced = hasSyncStatus && activeDevice.policyVersion === version;
  const syncStatusText = hasSyncStatus
    ? isDeviceSynced
      ? `Đồng bộ v${version}`
      : `Chờ đồng bộ (v${activeDevice.policyVersion ?? 0} → v${version})`
    : `Quy tắc v${version}`;

  return (
    <div className="rounded-2xl border border-slate-200/90 bg-white/95 px-4 py-2.5 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 flex-wrap min-w-0">
          {isActive ? (
            <span className="inline-flex items-center gap-1.5 font-extrabold text-emerald-800">
              <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>Đang bảo vệ</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 font-extrabold text-amber-800">
              <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
              <span>Chưa kích hoạt quy tắc</span>
            </span>
          )}

          {version != null && (
            <>
              <span className="text-slate-300">·</span>
              <span
                className={`font-bold ${
                  hasSyncStatus
                    ? isDeviceSynced
                      ? 'text-emerald-700'
                      : 'text-amber-700'
                    : 'text-slate-600'
                }`}
              >
                {syncStatusText}
              </span>
            </>
          )}

          <span className="text-slate-300">·</span>

          {activeDevice ? (
            <span className="inline-flex items-center gap-1.5 font-bold text-slate-700 truncate">
              <span
                className={`w-2 h-2 rounded-full shrink-0 ${
                  activeDevice.online ? 'bg-emerald-500' : 'bg-slate-400'
                }`}
              />
              <span className="truncate">
                {activeDevice.name} ({activeDevice.online ? 'Trực tuyến' : 'Ngoại tuyến'})
              </span>
            </span>
          ) : (
            <span className="font-semibold text-slate-500">Chưa ghép máy tính</span>
          )}
        </div>

        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-xl text-xs font-bold text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition-colors shrink-0"
        >
          <span>{expanded ? 'Thu gọn' : 'Chi tiết'}</span>
          {expanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
        </button>
      </div>

      {expanded && (
        <div className="mt-3 pt-3 border-t border-slate-100 space-y-2.5 text-xs">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <div className="rounded-xl bg-sky-50/60 border border-sky-100 px-3 py-2">
              <span className="text-slate-500 font-semibold block">Hạn mức ngày</span>
              <strong className="text-slate-900 font-extrabold">
                {activeChild.schedule.weekdayLimitMin}p / {activeChild.schedule.weekendLimitMin}p
              </strong>
            </div>
            <div className="rounded-xl bg-sky-50/60 border border-sky-100 px-3 py-2">
              <span className="text-slate-500 font-semibold block">Khung giờ mở</span>
              <strong className="text-slate-900 font-extrabold">
                {(allowedSlots * 0.5).toFixed(1).replace('.0', '')} giờ/tuần
              </strong>
            </div>
            <div className="rounded-xl bg-sky-50/60 border border-sky-100 px-3 py-2">
              <span className="text-slate-500 font-semibold block">Ứng dụng chặn</span>
              <strong className="text-slate-900 font-extrabold">
                {blockedAppsCount} / {activeChild.apps.length}
              </strong>
            </div>
            <div className="rounded-xl bg-sky-50/60 border border-sky-100 px-3 py-2">
              <span className="text-slate-500 font-semibold block">Lọc web</span>
              <strong className="text-slate-900 font-extrabold">
                Chặn {blockedCatsCount}/6 nhóm · {blockedDomainsCount} tên miền · SafeSearch{' '}
                {activeChild.safeSearchEnabled ? 'Bật' : 'Tắt'}
              </strong>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500 px-1">
            <span>
              Mã quy tắc: <code className="font-mono text-slate-700">{policyId}</code> · Chữ ký số:{' '}
              <code className="font-mono text-slate-700">{hmacPreview}</code>
            </span>
            <span>Cập nhật: {updatedAt}</span>
          </div>
        </div>
      )}
    </div>
  );
}
