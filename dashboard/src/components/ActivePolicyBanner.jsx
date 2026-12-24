import React from 'react';
import { AlertTriangle, CheckCircle2, Clock, ShieldCheck } from 'lucide-react';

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
  const hmacPreview = hmacRaw ? `${hmacRaw.slice(0, 12)}…` : 'Chưa ký';
  const algoLabel = meta.algorithm || 'Ed25519 / HMAC-SHA256';
  const rawUpdated = meta.updatedAt || 'Mới nhất';
  const parsedMs =
    rawUpdated && rawUpdated !== '—' && rawUpdated !== 'Mới nhất'
      ? Date.parse(rawUpdated)
      : NaN;
  const updatedAt = Number.isFinite(parsedMs)
    ? new Date(parsedMs).toLocaleString('vi-VN')
    : rawUpdated;

  return { policyId, isActive, version, hmacRaw, hmacPreview, algoLabel, updatedAt };
}

export default function ActivePolicyBanner({ activeChild, activeDevice, compact = false }) {
  if (!activeChild) return null;

  const allowedSlots = activeChild.schedule.matrix.reduce(
    (sum, row) => sum + row.reduce((acc, cell) => acc + (cell ? 1 : 0), 0),
    0
  );
  const blockedAppsCount = activeChild.apps.filter((a) => a.blocked).length;
  const blockedCatsCount = activeChild.webCategories.filter((c) => c.blocked).length;
  const customBlockedDomains = (activeChild.customDomains || []).filter(
    (d) => d.mode === 'block'
  ).length;
  const customAllowedDomains = (activeChild.customDomains || []).filter(
    (d) => d.mode === 'allow'
  ).length;

  const {
    policyId,
    isActive,
    version,
    hmacRaw,
    hmacPreview,
    algoLabel,
    updatedAt,
  } = resolvePolicyMeta(activeChild);

  const isDeviceSynced =
    Boolean(activeDevice) &&
    isActive &&
    (version == null || activeDevice.policyVersion === version);

  if (compact) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 flex-wrap">
          <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
          <span className="font-semibold text-slate-800">Policy đang áp dụng:</span>
          {isActive ? (
            <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200 font-semibold">
              {version != null ? `v${version} · Đang kích hoạt` : 'Đang kích hoạt'}
            </span>
          ) : (
            <span className="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200 font-semibold">
              Chưa kích hoạt
            </span>
          )}
          <code className="px-2 py-0.5 rounded bg-slate-100 font-mono text-slate-800">
            {policyId}
          </code>
          <span
            className={`px-2 py-0.5 rounded-full border font-semibold ${
              hmacRaw
                ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                : 'bg-slate-100 text-slate-600 border-slate-200'
            }`}
          >
            {hmacRaw ? `Integrity OK (${hmacPreview})` : 'Chưa ký'}
          </span>
        </div>
        <div className="text-slate-500 flex items-center gap-3 flex-wrap">
          <span>
            Thường {activeChild.schedule.weekdayLimitMin}p · Cuối tuần{' '}
            {activeChild.schedule.weekendLimitMin}p
          </span>
          <span>
            {activeDevice
              ? `${activeDevice.name} (${activeDevice.online ? 'Online' : 'Offline'} · v${activeDevice.policyVersion})`
              : 'Chưa ghép thiết bị'}
          </span>
        </div>
      </div>
    );
  }

  return (
    <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-3.5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center shrink-0">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-base font-bold text-slate-900">
                Thông tin Policy đang áp dụng
              </h2>
              {isActive ? (
                <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                  {version != null ? `v${version} · Đang kích hoạt` : 'Đang kích hoạt'}
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200">
                  Chưa kích hoạt
                </span>
              )}
              <code className="px-2 py-0.5 rounded bg-slate-100 text-xs font-mono font-semibold text-slate-800">
                {policyId}
              </code>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Cập nhật: {updatedAt} · {algoLabel}:{' '}
              <code className="font-mono text-slate-700">{hmacPreview}</code>
            </p>
          </div>
        </div>

        {!isActive ? (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200 self-start">
            <AlertTriangle className="w-3.5 h-3.5" />
            Chưa có Policy kích hoạt
          </span>
        ) : activeDevice ? (
          isDeviceSynced ? (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 self-start">
              <CheckCircle2 className="w-3.5 h-3.5" />
              Đã đồng bộ v{activeDevice.policyVersion} ({activeDevice.name} ·{' '}
              {activeDevice.online ? 'Online' : 'Offline'})
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200 self-start">
              <Clock className="w-3.5 h-3.5" />
              Chờ đồng bộ v{version} (Máy đang ở v{activeDevice.policyVersion})
            </span>
          )
        ) : (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200 self-start">
            <Clock className="w-3.5 h-3.5" />
            Sẵn sàng áp dụng{version != null ? ` v${version}` : ''} khi ghép thiết bị
          </span>
        )}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs pt-1">
        <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
          <span className="text-slate-500 block">Quota ngày</span>
          <strong className="text-slate-900 text-sm mt-0.5 block">
            {activeChild.schedule.weekdayLimitMin}p / {activeChild.schedule.weekendLimitMin}p
          </strong>
          <span className="text-[11px] text-slate-400">Ngày thường / Cuối tuần</span>
        </div>

        <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
          <span className="text-slate-500 block">Ma trận 7×48</span>
          <strong className="text-slate-900 text-sm mt-0.5 block">
            {allowedSlots} / 336 khung
          </strong>
          <span className="text-[11px] text-slate-400">
            {(allowedSlots * 0.5).toFixed(1).replace('.0', '')} giờ cho phép/tuần
          </span>
        </div>

        <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
          <span className="text-slate-500 block">Ứng dụng (SHA-256)</span>
          <strong className="text-slate-900 text-sm mt-0.5 block">
            Chặn {blockedAppsCount} / {activeChild.apps.length} app
          </strong>
          <span className="text-[11px] text-slate-400">Đối chiếu hash tệp .exe</span>
        </div>

        <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
          <span className="text-slate-500 block">Lọc Web &amp; SafeSearch</span>
          <strong className="text-slate-900 text-sm mt-0.5 block">
            Chặn {blockedCatsCount}/6 nhóm · {customBlockedDomains} chặn / {customAllowedDomains} mở
          </strong>
          <span className="text-[11px] text-slate-400">
            SafeSearch: {activeChild.safeSearchEnabled ? 'Bật' : 'Tắt'} · NT6 khóa cứng
          </span>
        </div>
      </div>
    </section>
  );
}

