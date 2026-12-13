import React, { useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Edit3,
  Laptop,
  Loader2,
  Lock,
  PauseCircle,
  Plus,
  RefreshCw,
  Shield,
  ShieldCheck,
  Trash2,
  UserPlus,
  Users,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react';
import { apiClient } from '../services/apiClient';

export default function ChildrenAndDevices({
  state,
  activeChild,
  activeDevice,
  onSelectContext,
  onNavigateTab,
  onOpenPairingModal,
  onStateChange,
}) {
  const [childFilterId, setChildFilterId] = useState('all');

  // Create / Edit Child Modal
  const [childModalOpen, setChildModalOpen] = useState(false);
  const [editingChild, setEditingChild] = useState(null);
  const [childName, setChildName] = useState('');
  const [childAge, setChildAge] = useState(9);
  const [childSaving, setChildSaving] = useState(false);
  const [childModalError, setChildModalError] = useState('');

  // Delete Child Confirm Modal
  const [deletingChild, setDeletingChild] = useState(null);
  const [deleteChildLoading, setDeleteChildLoading] = useState(false);

  // Rename Device Modal
  const [renamingTarget, setRenamingTarget] = useState(null);
  const [renameInput, setRenameInput] = useState('');
  const [renameLoading, setRenameLoading] = useState(false);
  const [renameError, setRenameError] = useState('');

  // Revoke Device Confirm Modal
  const [revokingTarget, setRevokingTarget] = useState(null);
  const [revokeLoading, setRevokeLoading] = useState(false);

  // Ping / Refresh Status
  const [refreshingDeviceId, setRefreshingDeviceId] = useState(null);
  const [banner, setBanner] = useState(null);

  const allDevices = state.children.flatMap((child) =>
    child.devices.map((dev) => ({ ...dev, childId: child.id, childName: child.name, childAge: child.age }))
  );

  const visibleDevices =
    childFilterId === 'all'
      ? allDevices
      : allDevices.filter((d) => d.childId === childFilterId);

  const onlineCount = allDevices.filter((d) => d.online).length;
  const lockedOrPausedCount = allDevices.filter((d) => d.isLocked || d.pausedUntil).length;

  const openCreateChild = () => {
    setEditingChild(null);
    setChildName('');
    setChildAge(9);
    setChildModalError('');
    setChildModalOpen(true);
  };

  const openEditChild = (child) => {
    setEditingChild(child);
    setChildName(child.name);
    setChildAge(child.age);
    setChildModalError('');
    setChildModalOpen(true);
  };

  const handleSaveChild = async (e) => {
    e.preventDefault();
    setChildModalError('');
    setChildSaving(true);
    try {
      let res;
      if (editingChild) {
        res = await apiClient.updateChild(editingChild.id, { name: childName, age: childAge });
        setBanner({
          tone: 'success',
          text: `Đã cập nhật hồ sơ ${childName.trim()} (${childAge} tuổi).`,
        });
      } else {
        res = await apiClient.createChild({ name: childName, age: childAge });
        if (res.child) {
          onSelectContext(res.child.id, null);
        }
        setBanner({
          tone: 'success',
          text: `Đã tạo hồ sơ ${childName.trim()} và áp dụng chính sách mặc định phù hợp độ tuổi.`,
        });
      }
      if (res.state) onStateChange(res.state);
      setChildModalOpen(false);
    } catch (err) {
      setChildModalError(err.message || 'Không thể lưu hồ sơ trẻ.');
    } finally {
      setChildSaving(false);
    }
  };

  const handleConfirmDeleteChild = async () => {
    if (!deletingChild) return;
    setDeleteChildLoading(true);
    setBanner(null);
    try {
      const res = await apiClient.deleteChild(deletingChild.id);
      if (res.state) onStateChange(res.state);
      setBanner({
        tone: 'success',
        text: `Đã xóa hồ sơ ${deletingChild.name} và thu hồi token của các thiết bị liên quan.`,
      });
      setDeletingChild(null);
    } catch (err) {
      setBanner({ tone: 'error', text: err.message || 'Không thể xóa hồ sơ trẻ.' });
    } finally {
      setDeleteChildLoading(false);
    }
  };

  const handleRenameDevice = async (e) => {
    e.preventDefault();
    if (!renamingTarget) return;
    setRenameError('');
    setRenameLoading(true);
    try {
      const res = await apiClient.renameDevice(
        renamingTarget.childId,
        renamingTarget.id,
        renameInput
      );
      if (res.state) onStateChange(res.state);
      setBanner({
        tone: 'success',
        text: `Đã đổi tên thiết bị thành ${renameInput.trim()}.`,
      });
      setRenamingTarget(null);
    } catch (err) {
      setRenameError(err.message || 'Không thể đổi tên thiết bị.');
    } finally {
      setRenameLoading(false);
    }
  };

  const handleConfirmRevokeDevice = async () => {
    if (!revokingTarget) return;
    setRevokeLoading(true);
    setBanner(null);
    try {
      const res = await apiClient.revokeDevice(revokingTarget.childId, revokingTarget.id);
      if (res.state) onStateChange(res.state);
      setBanner({
        tone: 'success',
        text: `Đã gỡ thiết bị ${revokingTarget.name} và thu hồi access/refresh token (F5).`,
      });
      setRevokingTarget(null);
    } catch (err) {
      setBanner({ tone: 'error', text: err.message || 'Không thể gỡ thiết bị.' });
    } finally {
      setRevokeLoading(false);
    }
  };

  const handleRefreshDevice = async (dev) => {
    setRefreshingDeviceId(dev.id);
    setBanner(null);
    try {
      const latest = await apiClient.getDeviceStatus(dev.childId, dev.id);
      if (latest) {
        const nextChildren = state.children.map((c) =>
          c.id === dev.childId
            ? { ...c, devices: c.devices.map((d) => (d.id === dev.id ? latest : d)) }
            : c
        );
        onStateChange({ ...state, children: nextChildren });
      }
      setBanner({
        tone: 'success',
        text: `Đã đồng bộ trạng thái mới nhất từ ${dev.name}.`,
      });
    } catch (err) {
      setBanner({ tone: 'error', text: err.message || 'Không thể kiểm tra trạng thái thiết bị.' });
    } finally {
      setRefreshingDeviceId(null);
    }
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">
            Quản lý Hồ sơ Trẻ &amp; Thiết bị
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Mô hình 1 phụ huynh : n trẻ : m thiết bị · Ghép đôi có đồng thuận phụ huynh và thu hồi token khi gỡ máy.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={openCreateChild}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-slate-200 hover:bg-slate-50 text-slate-800 text-xs sm:text-sm font-semibold shadow-sm transition-colors"
          >
            <UserPlus className="w-4 h-4 text-indigo-600" />
            <span>Thêm hồ sơ trẻ</span>
          </button>

          <button
            type="button"
            disabled={state.children.length === 0}
            onClick={() => onOpenPairingModal(activeChild?.id)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs sm:text-sm font-semibold shadow-sm transition-colors"
          >
            <Plus className="w-4 h-4" />
            <span>Ghép thiết bị mới</span>
          </button>
        </div>
      </div>

      {/* Feedback Banner */}
      {banner && (
        <div
          role="status"
          className={`rounded-xl border p-3.5 text-xs sm:text-sm flex items-center justify-between gap-3 ${
            banner.tone === 'error'
              ? 'border-rose-200 bg-rose-50 text-rose-800'
              : 'border-emerald-200 bg-emerald-50 text-emerald-800'
          }`}
        >
          <div className="flex items-center gap-2">
            {banner.tone === 'error' ? (
              <AlertCircle className="w-4 h-4 shrink-0" />
            ) : (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            )}
            <span>{banner.text}</span>
          </div>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="p-1 rounded hover:bg-black/5"
            aria-label="Đóng thông báo"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* KPI Summary */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Hồ sơ trẻ</span>
          <p className="text-2xl font-bold text-slate-900 mt-1">{state.children.length}</p>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Tổng thiết bị đã ghép</span>
          <p className="text-2xl font-bold text-slate-900 mt-1">{allDevices.length}</p>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Đang trực tuyến (Online)</span>
          <p className="text-2xl font-bold text-emerald-600 mt-1">{onlineCount}</p>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
          <span className="text-xs font-medium text-slate-500">Đang khóa / Tạm nghỉ</span>
          <p className="text-2xl font-bold text-amber-600 mt-1">{lockedOrPausedCount}</p>
        </div>
      </div>

      {/* Section 1: Children Profiles */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
            <Users className="w-5 h-5 text-indigo-600" />
            Danh sách Hồ sơ Trẻ ({state.children.length})
          </h2>
        </div>

        {state.children.length === 0 ? (
          <div className="bg-white border border-dashed border-slate-300 rounded-xl p-8 text-center space-y-3">
            <div className="w-12 h-12 rounded-2xl bg-indigo-50 text-indigo-600 flex items-center justify-center mx-auto">
              <UserPlus className="w-6 h-6" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">Chưa có hồ sơ trẻ nào</h3>
              <p className="text-xs text-slate-500 mt-1 max-w-md mx-auto">
                Hãy tạo hồ sơ cho con để hệ thống khởi tạo chính sách an toàn mặc định và sinh mã ghép nối 8 ký tự cho máy tính Windows.
              </p>
            </div>
            <button
              type="button"
              onClick={openCreateChild}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs sm:text-sm font-semibold"
            >
              <UserPlus className="w-4 h-4" />
              Tạo hồ sơ trẻ đầu tiên
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {state.children.map((child) => {
              const isCurrent = activeChild?.id === child.id;
              const pct =
                child.dailyLimitMin > 0
                  ? Math.min(100, Math.round((child.usedTodayMin / child.dailyLimitMin) * 100))
                  : 0;
              const pendingReq = child.requests.filter((r) => r.status === 'pending').length;

              return (
                <div
                  key={child.id}
                  className={`bg-white rounded-xl p-5 shadow-sm border transition-colors space-y-4 ${
                    isCurrent ? 'border-indigo-400 ring-1 ring-indigo-100' : 'border-slate-200'
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="w-11 h-11 rounded-xl bg-indigo-50 text-indigo-700 font-bold text-sm flex items-center justify-center shrink-0">
                        {child.name.slice(0, 2).toUpperCase()}
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <h3 className="text-base font-bold text-slate-900 truncate">{child.name}</h3>
                          {isCurrent && (
                            <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-indigo-100 text-indigo-700">
                              Đang chọn
                            </span>
                          )}
                          {pendingReq > 0 && (
                            <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-800">
                              {pendingReq} yêu cầu NT3
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-slate-500 mt-0.5">
                          {child.age} tuổi · Nhóm chính sách: {child.age <= 11 ? '6–11 tuổi' : '12–17 tuổi'} ·{' '}
                          {child.devices.length} thiết bị
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => openEditChild(child)}
                        title="Chỉnh sửa hồ sơ"
                        className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:text-indigo-600 hover:bg-slate-50"
                      >
                        <Edit3 className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeletingChild(child)}
                        title="Xóa hồ sơ trẻ"
                        className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>

                  {/* Usage & Policy Snapshot */}
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-slate-600">
                        Hôm nay: <strong>{child.usedTodayMin}</strong> / {child.dailyLimitMin} phút
                      </span>
                      <span className="font-mono text-[11px] text-slate-500">
                        {child.policyMeta?.policyId || `POL-${child.id.toUpperCase()}-V01`}
                      </span>
                    </div>
                    <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
                      <div
                        className="h-full bg-indigo-600 rounded-full"
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
                    <button
                      type="button"
                      onClick={() => onOpenPairingModal(child.id)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-medium"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      Ghép máy cho {child.name}
                    </button>

                    <div className="flex items-center gap-2">
                      {!isCurrent && (
                        <button
                          type="button"
                          onClick={() => onSelectContext(child.id, child.devices[0]?.id || null)}
                          className="px-3 py-1.5 rounded-lg border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 text-xs font-semibold"
                        >
                          Chọn hồ sơ này
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          onSelectContext(child.id, child.devices[0]?.id || null);
                          onNavigateTab('schedule');
                        }}
                        className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold"
                      >
                        Cấu hình Policy
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Section 2: Paired Devices List */}
      <section className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <div className="p-5 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
              <Laptop className="w-5 h-5 text-indigo-600" />
              Danh sách Thiết bị Windows đã ghép ({visibleDevices.length})
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Theo dõi trạng thái Online/Offline, phiên bản Agent, phiên bản Policy đang chạy và thu hồi quyền thiết bị.
            </p>
          </div>

          {state.children.length > 0 && (
            <select
              aria-label="Lọc thiết bị theo hồ sơ trẻ"
              value={childFilterId}
              onChange={(e) => setChildFilterId(e.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs sm:text-sm font-medium text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              <option value="all">Tất cả hồ sơ ({allDevices.length} thiết bị)</option>
              {state.children.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.devices.length} thiết bị)
                </option>
              ))}
            </select>
          )}
        </div>

        {visibleDevices.length === 0 ? (
          <div className="p-8 text-center space-y-3">
            <p className="text-sm font-medium text-slate-600">
              Chưa có thiết bị nào được ghép nối trong mục này.
            </p>
            {state.children.length > 0 && (
              <button
                type="button"
                onClick={() =>
                  onOpenPairingModal(childFilterId !== 'all' ? childFilterId : activeChild?.id)
                }
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs sm:text-sm font-semibold"
              >
                <Plus className="w-4 h-4" />
                Tạo mã ghép 8 ký tự ngay
              </button>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs sm:text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th scope="col" className="px-4 py-3">Thiết bị &amp; Hồ sơ</th>
                  <th scope="col" className="px-4 py-3">Trạng thái</th>
                  <th scope="col" className="px-4 py-3">Agent &amp; Policy</th>
                  <th scope="col" className="px-4 py-3">Đồng bộ cuối</th>
                  <th scope="col" className="px-4 py-3 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {visibleDevices.map((dev) => {
                  const isActiveDev = activeDevice?.id === dev.id;
                  return (
                    <tr key={dev.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-slate-900">{dev.name}</span>
                          {isActiveDev && (
                            <span className="px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 text-[10px] font-semibold">
                              Đang điều khiển
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-slate-500">
                          {dev.childName} · {dev.os} · <span className="font-mono">{dev.ipAddress}</span>
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {dev.online ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                              <Wifi className="w-3 h-3" />
                              Online
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-600 border border-slate-200">
                              <WifiOff className="w-3 h-3" />
                              Offline
                            </span>
                          )}

                          {dev.isLocked ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200">
                              <Lock className="w-3 h-3" />
                              Đang khóa
                            </span>
                          ) : dev.pausedUntil ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200">
                              <PauseCircle className="w-3 h-3" />
                              Tạm nghỉ {dev.pausedUntil}
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold bg-indigo-50 text-indigo-700">
                              <ShieldCheck className="w-3 h-3" />
                              Đang bảo vệ
                            </span>
                          )}
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <div className="font-mono text-xs text-slate-800">{dev.agentVersion}</div>
                        <div className="text-[11px] font-mono text-emerald-700">
                          Policy v{dev.policyVersion} · HMAC
                        </div>
                      </td>

                      <td className="px-4 py-3 text-xs text-slate-600 whitespace-nowrap">
                        {dev.lastSync}
                      </td>

                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => handleRefreshDevice(dev)}
                            disabled={refreshingDeviceId === dev.id}
                            title="Đồng bộ trạng thái thiết bị"
                            className="p-1.5 rounded-lg border border-slate-200 text-slate-600 hover:text-indigo-600 hover:bg-slate-50"
                          >
                            <RefreshCw
                              className={`w-3.5 h-3.5 ${
                                refreshingDeviceId === dev.id ? 'animate-spin' : ''
                              }`}
                            />
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setRenamingTarget(dev);
                              setRenameInput(dev.name);
                              setRenameError('');
                            }}
                            title="Đổi tên thiết bị"
                            className="p-1.5 rounded-lg border border-slate-200 text-slate-600 hover:text-indigo-600 hover:bg-slate-50"
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              onSelectContext(dev.childId, dev.id);
                              onNavigateTab('overview');
                            }}
                            className="px-2.5 py-1.5 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-700 text-xs font-semibold"
                          >
                            Điều khiển
                          </button>
                          <button
                            type="button"
                            onClick={() => setRevokingTarget(dev)}
                            title="Gỡ thiết bị & thu hồi token"
                            className="p-1.5 rounded-lg border border-rose-200 text-rose-600 hover:bg-rose-50"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Create / Edit Child Modal */}
      {childModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="bg-white border border-slate-200 rounded-2xl shadow-xl w-full max-w-md overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">
                {editingChild ? `Chỉnh sửa hồ sơ ${editingChild.name}` : 'Thêm hồ sơ trẻ mới'}
              </h3>
              <button
                type="button"
                onClick={() => setChildModalOpen(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSaveChild} className="p-5 space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Tên hoặc biệt danh của trẻ
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={50}
                  value={childName}
                  onChange={(e) => setChildName(e.target.value)}
                  placeholder="VD: Bé An"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Độ tuổi (3 – 17 tuổi)
                </label>
                <input
                  type="number"
                  required
                  min={3}
                  max={17}
                  value={childAge}
                  onChange={(e) => setChildAge(e.target.value)}
                  className="w-32 rounded-xl border border-slate-200 px-3 py-2 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
                <p className="text-[11px] text-slate-500 mt-1">
                  Trẻ 6–11 tuổi được tự động áp dụng bộ lọc mạng xã hội và hạn mức khuyến nghị 90 phút ngày thường.
                </p>
              </div>

              {childModalError && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
                  {childModalError}
                </div>
              )}

              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setChildModalOpen(false)}
                  className="px-4 py-2 rounded-xl border border-slate-200 text-slate-700 text-sm font-medium hover:bg-slate-50"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={childSaving}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold"
                >
                  {childSaving && <Loader2 className="w-4 h-4 animate-spin" />}
                  {editingChild ? 'Lưu thay đổi' : 'Tạo hồ sơ'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Child Confirm Modal */}
      {deletingChild && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="bg-white border border-slate-200 rounded-2xl shadow-xl w-full max-w-md p-5 space-y-4">
            <h3 className="text-base font-bold text-slate-900">
              Xóa hồ sơ {deletingChild.name}?
            </h3>
            <p className="text-xs sm:text-sm text-slate-600 leading-relaxed">
              Thao tác này sẽ xóa hồ sơ <strong>{deletingChild.name}</strong>, toàn bộ{' '}
              <strong>{deletingChild.devices.length} thiết bị</strong> đã ghép và thu hồi token truy cập của Agent trên máy trẻ.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeletingChild(null)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-slate-700 text-sm font-medium hover:bg-slate-50"
              >
                Hủy
              </button>
              <button
                type="button"
                disabled={deleteChildLoading}
                onClick={handleConfirmDeleteChild}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 disabled:opacity-60 text-white text-sm font-semibold"
              >
                {deleteChildLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                Xóa hồ sơ
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Rename Device Modal */}
      {renamingTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="bg-white border border-slate-200 rounded-2xl shadow-xl w-full max-w-md overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">Đổi tên thiết bị</h3>
              <button
                type="button"
                onClick={() => setRenamingTarget(null)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <form onSubmit={handleRenameDevice} className="p-5 space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Tên thiết bị mới (hồ sơ {renamingTarget.childName})
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={40}
                  value={renameInput}
                  onChange={(e) => setRenameInput(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>
              {renameError && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
                  {renameError}
                </div>
              )}
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setRenamingTarget(null)}
                  className="px-4 py-2 rounded-xl border border-slate-200 text-slate-700 text-sm font-medium"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={renameLoading}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold"
                >
                  {renameLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                  Lưu tên
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Revoke Device Confirm Modal */}
      {revokingTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="bg-white border border-slate-200 rounded-2xl shadow-xl w-full max-w-md p-5 space-y-4">
            <div className="flex items-start gap-3">
              <div className="w-10 h-10 rounded-xl bg-rose-100 text-rose-600 flex items-center justify-center shrink-0">
                <Shield className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  Gỡ thiết bị {revokingTarget.name}?
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Hồ sơ: {revokingTarget.childName} · Bảo mật định danh thiết bị (F5)
                </p>
              </div>
            </div>
            <p className="text-xs sm:text-sm text-slate-600 leading-relaxed">
              Khi gỡ thiết bị, Access Token và Refresh Token gắn với <code>{revokingTarget.id}</code> sẽ được đưa vào danh sách thu hồi ngay lập tức. Muốn kết nối lại, bạn cần tạo mã ghép 8 ký tự mới.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRevokingTarget(null)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-slate-700 text-sm font-medium hover:bg-slate-50"
              >
                Hủy
              </button>
              <button
                type="button"
                disabled={revokeLoading}
                onClick={handleConfirmRevokeDevice}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 disabled:opacity-60 text-white text-sm font-semibold"
              >
                {revokeLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                Gỡ &amp; Thu hồi token
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

