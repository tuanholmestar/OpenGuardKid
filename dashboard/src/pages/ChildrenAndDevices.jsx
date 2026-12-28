import React, { useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Edit3,
  Eye,
  EyeOff,
  Laptop,
  Loader2,
  Plus,
  RefreshCw,
  ShieldOff,
  Trash2,
  UserCheck,
  UserPlus,
  X,
} from 'lucide-react';
import PlayfulMascot, { KidAvatar } from '../components/PlayfulMascot';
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

  const [refreshingDeviceId, setRefreshingDeviceId] = useState(null);
  const [banner, setBanner] = useState(null);

  // F5 Delegated Child-View Accounts Drawer/Modal
  const [cvModalChild, setCvModalChild] = useState(null);
  const [cvAccounts, setCvAccounts] = useState([]);
  const [cvLoading, setCvLoading] = useState(false);
  const [cvError, setCvError] = useState('');
  const [cvNotice, setCvNotice] = useState('');
  const [cvShowForm, setCvShowForm] = useState(false);
  const [cvEmail, setCvEmail] = useState('');
  const [cvPassword, setCvPassword] = useState('');
  const [cvFullName, setCvFullName] = useState('');
  const [cvShowPassword, setCvShowPassword] = useState(false);
  const [cvSubmitting, setCvSubmitting] = useState(false);
  const [cvRevokingId, setCvRevokingId] = useState(null);

  const openChildViewModal = async (child) => {
    setCvModalChild(child);
    setCvAccounts([]);
    setCvError('');
    setCvNotice('');
    setCvShowForm(false);
    setCvEmail('');
    setCvPassword('');
    setCvFullName('');
    setCvShowPassword(false);
    setCvLoading(true);
    try {
      const res = await apiClient.listChildViewAccounts(child.id);
      setCvAccounts(Array.isArray(res?.accounts) ? res.accounts : []);
    } catch (err) {
      setCvError(err.message || 'Không tải được danh sách tài khoản xem của bé.');
    } finally {
      setCvLoading(false);
    }
  };

  const handleCreateChildViewAccount = async (e) => {
    e.preventDefault();
    if (!cvModalChild) return;
    setCvError('');
    setCvNotice('');
    setCvSubmitting(true);
    try {
      const created = await apiClient.createChildViewAccount(cvModalChild.id, {
        email: cvEmail,
        password: cvPassword,
        fullName: cvFullName,
      });
      setCvAccounts((prev) => [created, ...prev]);
      setCvEmail('');
      setCvPassword('');
      setCvFullName('');
      setCvShowForm(false);
      setCvNotice(`Đã tạo tài khoản xem ${created.email} cho ${cvModalChild.name}.`);
    } catch (err) {
      setCvError(err.message || 'Không tạo được tài khoản xem của bé.');
    } finally {
      setCvSubmitting(false);
    }
  };

  const handleRevokeChildViewAccount = async (account) => {
    if (!cvModalChild) return;
    setCvError('');
    setCvNotice('');
    setCvRevokingId(account.id);
    try {
      await apiClient.revokeChildViewAccount(cvModalChild.id, account.id);
      setCvAccounts((prev) =>
        prev.map((a) => (a.id === account.id ? { ...a, isActive: false } : a))
      );
      setCvNotice(`Đã thu hồi ngay tài khoản ${account.email} và đăng xuất mọi phiên cũ.`);
    } catch (err) {
      setCvError(err.message || 'Không thể thu hồi tài khoản xem của bé.');
    } finally {
      setCvRevokingId(null);
    }
  };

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
        if (res.state) onStateChange(res.state, editingChild.id);
        setBanner({ tone: 'success', text: `Đã cập nhật hồ sơ ${childName.trim()}.` });
      } else {
        res = await apiClient.createChild({ name: childName, age: childAge });
        const newChildId = res.child?.id || null;
        if (res.state) {
          onStateChange(res.state, newChildId, null);
        } else if (newChildId) {
          onSelectContext(newChildId, null);
        }
        setBanner({ tone: 'success', text: `Đã thêm hồ sơ ${childName.trim()}.` });
      }
      setChildModalOpen(false);
    } catch (err) {
      setChildModalError(err.message || 'Không thể lưu hồ sơ.');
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
      setBanner({ tone: 'success', text: `Đã xóa hồ sơ ${deletingChild.name}.` });
      setDeletingChild(null);
    } catch (err) {
      setBanner({ tone: 'error', text: err.message || 'Không thể xóa hồ sơ.' });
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
      setBanner({ tone: 'success', text: `Đã đổi tên máy thành ${renameInput.trim()}.` });
      setRenamingTarget(null);
    } catch (err) {
      setRenameError(err.message || 'Không thể đổi tên máy.');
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
      setBanner({ tone: 'success', text: `Đã gỡ máy ${revokingTarget.name}.` });
      setRevokingTarget(null);
    } catch (err) {
      setBanner({ tone: 'error', text: err.message || 'Không thể gỡ máy.' });
    } finally {
      setRevokeLoading(false);
    }
  };

  const handleRefreshDevice = async (childId, dev) => {
    setRefreshingDeviceId(dev.id);
    setBanner(null);
    try {
      const latest = await apiClient.getDeviceStatus(childId, dev.id);
      if (latest) {
        const nextChildren = state.children.map((c) =>
          c.id === childId
            ? { ...c, devices: c.devices.map((d) => (d.id === dev.id ? latest : d)) }
            : c
        );
        onStateChange({ ...state, children: nextChildren });
      }
    } catch (err) {
      setBanner({ tone: 'error', text: err.message || 'Không kiểm tra được trạng thái máy.' });
    } finally {
      setRefreshingDeviceId(null);
    }
  };

  return (
    <div className="space-y-5">
      {/* Clean Header Bar */}
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-xl sm:text-2xl font-black text-slate-900">Hồ sơ của Bé</h1>

        <button
          type="button"
          onClick={openCreateChild}
          className="btn-toy inline-flex items-center gap-1.5 px-4 py-2.5 bg-sky-500 hover:bg-sky-600 border-sky-700 text-white text-xs sm:text-sm"
        >
          <UserPlus className="w-4 h-4" />
          <span>+ Thêm Bé</span>
        </button>
      </div>

      {banner && (
        <div
          role="status"
          className={`rounded-2xl border px-4 py-3 text-xs sm:text-sm font-bold flex items-center justify-between gap-3 ${
            banner.tone === 'error'
              ? 'border-rose-300 bg-rose-50 text-rose-900'
              : 'border-emerald-300 bg-emerald-50 text-emerald-950'
          }`}
        >
          <div className="flex items-center gap-2">
            {banner.tone === 'error' ? (
              <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
            ) : (
              <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            )}
            <span>{banner.text}</span>
          </div>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="opacity-60 hover:opacity-100"
            aria-label="Đóng"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Clean Grid of Child Cards */}
      {state.children.length === 0 ? (
        <div className="bg-white border-2 border-dashed border-amber-300 rounded-3xl p-8 text-center space-y-4 shadow-storybook">
          <div className="flex justify-center">
            <PlayfulMascot mood="wave" size="md" />
          </div>
          <div className="space-y-1">
            <h2 className="text-base sm:text-lg font-black text-slate-900">
              Chưa có hồ sơ nào
            </h2>
            <p className="text-xs sm:text-sm font-semibold text-slate-500">
              Tạo hồ sơ cho bé để bắt đầu ghép máy tính và hẹn giờ.
            </p>
          </div>
          <button
            type="button"
            onClick={openCreateChild}
            className="btn-toy inline-flex items-center gap-2 px-5 py-2.5 bg-sky-500 hover:bg-sky-600 border-sky-700 text-white text-sm"
          >
            <UserPlus className="w-4 h-4" />
            <span>+ Thêm Bé</span>
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {state.children.map((child, idx) => {
            const isCurrent = activeChild?.id === child.id;
            const pct =
              child.dailyLimitMin > 0
                ? Math.min(100, Math.round((child.usedTodayMin / child.dailyLimitMin) * 100))
                : 0;

            return (
              <div
                key={child.id}
                className={`bg-white rounded-3xl p-5 sm:p-6 shadow-storybook border-2 transition-all flex flex-col justify-between gap-4 ${
                  isCurrent
                    ? 'border-sky-400 ring-2 ring-sky-100'
                    : 'border-amber-200/90 hover:border-sky-300'
                }`}
              >
                <div className="space-y-4">
                  {/* Card Top: Avatar, Name, Age, Edit/Delete */}
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <KidAvatar name={child.name} index={idx} size="lg" />
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <h2 className="text-base sm:text-lg font-black text-slate-900 truncate">
                            {child.name}
                          </h2>
                          {isCurrent && (
                            <span className="px-2 py-0.5 rounded-full text-[11px] font-black bg-sky-100 text-sky-900">
                              Đang xem
                            </span>
                          )}
                        </div>
                        <p className="text-xs font-bold text-slate-500 mt-0.5">
                          {child.age} tuổi · Hôm nay {child.usedTodayMin}/{child.dailyLimitMin} phút
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => openEditChild(child)}
                        title="Sửa hồ sơ"
                        aria-label={`Sửa hồ sơ ${child.name}`}
                        className="p-2 rounded-xl text-slate-500 hover:text-sky-700 hover:bg-sky-50 transition-colors"
                      >
                        <Edit3 className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeletingChild(child)}
                        title="Xóa hồ sơ"
                        aria-label={`Xóa hồ sơ ${child.name}`}
                        className="p-2 rounded-xl text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition-colors"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>

                  {/* Mini Progress Bar */}
                  <div className="w-full h-2.5 bg-amber-100 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-emerald-400 to-sky-500 rounded-full"
                      style={{ width: `${pct}%` }}
                    />
                  </div>

                  {/* Inline Devices List */}
                  <div className="space-y-2">
                    <span className="text-xs font-extrabold text-slate-500 block">
                      Máy tính ({child.devices.length})
                    </span>

                    {child.devices.length === 0 ? (
                      <p className="rounded-2xl bg-slate-50 border border-dashed border-slate-200 px-3.5 py-3 text-xs font-semibold text-slate-500">
                        Chưa ghép máy tính nào.
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {child.devices.map((dev) => {
                          const isSelectedDev = activeDevice?.id === dev.id;
                          return (
                            <div
                              key={dev.id}
                              className={`rounded-2xl border px-3.5 py-2.5 flex items-center justify-between gap-2 ${
                                isSelectedDev
                                  ? 'bg-sky-50/60 border-sky-200'
                                  : 'bg-[#FFFDF7] border-amber-100'
                              }`}
                            >
                              <button
                                type="button"
                                onClick={() => {
                                  onSelectContext(child.id, dev.id);
                                  onNavigateTab('overview');
                                }}
                                className="flex items-center gap-2.5 min-w-0 text-left group"
                              >
                                <span
                                  title={dev.online ? 'Đang trực tuyến' : 'Ngoại tuyến'}
                                  className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                                    dev.online ? 'bg-emerald-500' : 'bg-slate-400'
                                  }`}
                                />
                                <Laptop className="w-4 h-4 text-slate-500 shrink-0" />
                                <span className="text-xs sm:text-sm font-extrabold text-slate-900 group-hover:text-sky-700 truncate">
                                  {dev.name}
                                </span>
                              </button>

                              <div className="flex items-center gap-1 shrink-0">
                                <button
                                  type="button"
                                  onClick={() => handleRefreshDevice(child.id, dev)}
                                  disabled={refreshingDeviceId === dev.id}
                                  title="Làm mới trạng thái"
                                  className="p-1.5 rounded-lg text-slate-400 hover:text-sky-700 hover:bg-white"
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
                                    setRenamingTarget({ ...dev, childId: child.id, childName: child.name });
                                    setRenameInput(dev.name);
                                    setRenameError('');
                                  }}
                                  title="Đổi tên máy"
                                  className="p-1.5 rounded-lg text-slate-400 hover:text-sky-700 hover:bg-white"
                                >
                                  <Edit3 className="w-3.5 h-3.5" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() =>
                                    setRevokingTarget({ ...dev, childId: child.id, childName: child.name })
                                  }
                                  title="Gỡ máy"
                                  className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-white"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>

                {/* Card Footer Actions */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => onOpenPairingModal(child.id)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-2xl bg-amber-50 hover:bg-amber-100 border border-amber-200 text-slate-900 text-xs font-extrabold transition-colors"
                    >
                      <Plus className="w-3.5 h-3.5 text-amber-700" />
                      <span>+ Ghép máy</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => openChildViewModal(child)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-2xl bg-purple-50 hover:bg-purple-100 border border-purple-200 text-purple-950 text-xs font-extrabold transition-colors"
                    >
                      <UserCheck className="w-3.5 h-3.5 text-purple-600" />
                      <span>Tài khoản xem của Bé</span>
                    </button>
                  </div>

                  {!isCurrent ? (
                    <button
                      type="button"
                      onClick={() => onSelectContext(child.id, child.devices[0]?.id || null)}
                      className="btn-toy px-4 py-2 bg-sky-500 hover:bg-sky-600 border-sky-700 text-white text-xs"
                    >
                      Chọn hồ sơ
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onNavigateTab('schedule')}
                      className="px-3.5 py-2 rounded-2xl bg-sky-50 hover:bg-sky-100 text-sky-900 text-xs font-extrabold transition-colors"
                    >
                      Chỉnh lịch
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Create / Edit Child Modal */}
      {childModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/45 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="bg-white border-2 border-amber-200 rounded-3xl shadow-2xl w-full max-w-sm overflow-hidden animate-pop-in">
            <div className="px-6 py-4 bg-amber-50/60 border-b border-amber-100 flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <KidAvatar name={childName || 'Bé'} size="sm" />
                <h3 className="text-base font-black text-slate-900">
                  {editingChild ? 'Sửa hồ sơ' : 'Thêm hồ sơ Bé'}
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setChildModalOpen(false)}
                className="p-1.5 rounded-xl text-slate-500 hover:bg-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSaveChild} className="p-6 space-y-4">
              <div>
                <label className="block text-xs font-extrabold text-slate-700 mb-1">
                  Tên hoặc biệt danh của Bé
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={100}
                  value={childName}
                  onChange={(e) => setChildName(e.target.value)}
                  placeholder="VD: Bé Minh"
                  className="w-full rounded-2xl border-2 border-slate-200 px-3.5 py-2.5 text-sm font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
              </div>

              <div>
                <label className="block text-xs font-extrabold text-slate-700 mb-1">
                  Tuổi (1 – 18)
                </label>
                <input
                  type="number"
                  required
                  min={1}
                  max={18}
                  value={childAge}
                  onChange={(e) => setChildAge(e.target.value)}
                  className="w-28 rounded-2xl border-2 border-slate-200 px-3.5 py-2.5 text-sm font-black text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
              </div>

              {childModalError && (
                <div className="rounded-2xl border border-rose-300 bg-rose-50 p-3 text-xs font-bold text-rose-800">
                  {childModalError}
                </div>
              )}

              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setChildModalOpen(false)}
                  className="px-4 py-2 rounded-2xl border border-slate-200 text-slate-700 text-xs sm:text-sm font-bold hover:bg-slate-50"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={childSaving}
                  className="btn-toy inline-flex items-center gap-1.5 px-5 py-2 bg-sky-500 hover:bg-sky-600 border-sky-700 disabled:opacity-60 text-white text-xs sm:text-sm"
                >
                  {childSaving && <Loader2 className="w-4 h-4 animate-spin" />}
                  <span>Lưu</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Child Confirm Modal */}
      {deletingChild && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/45 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="bg-white border-2 border-rose-200 rounded-3xl shadow-2xl w-full max-w-sm p-6 space-y-4 animate-pop-in">
            <h3 className="text-base sm:text-lg font-black text-slate-900">
              Xóa hồ sơ {deletingChild.name}?
            </h3>
            <p className="text-xs sm:text-sm font-semibold text-slate-600">
              Hồ sơ và các máy tính đã ghép của {deletingChild.name} sẽ bị xóa khỏi tài khoản.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeletingChild(null)}
                className="px-4 py-2 rounded-2xl border border-slate-200 text-slate-700 text-xs sm:text-sm font-bold hover:bg-slate-50"
              >
                Hủy
              </button>
              <button
                type="button"
                disabled={deleteChildLoading}
                onClick={handleConfirmDeleteChild}
                className="btn-toy inline-flex items-center gap-1.5 px-5 py-2 bg-rose-500 hover:bg-rose-600 border-rose-700 disabled:opacity-60 text-white text-xs sm:text-sm"
              >
                {deleteChildLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                <span>Xóa</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Rename Device Modal */}
      {renamingTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/45 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="bg-white border-2 border-sky-200 rounded-3xl shadow-2xl w-full max-w-sm overflow-hidden animate-pop-in">
            <div className="px-6 py-4 bg-sky-50/70 border-b border-sky-100 flex items-center justify-between">
              <h3 className="text-base font-black text-slate-900">Đổi tên máy tính</h3>
              <button
                type="button"
                onClick={() => setRenamingTarget(null)}
                className="p-1.5 rounded-xl text-slate-500 hover:bg-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <form onSubmit={handleRenameDevice} className="p-6 space-y-4">
              <input
                type="text"
                required
                minLength={2}
                maxLength={100}
                value={renameInput}
                onChange={(e) => setRenameInput(e.target.value)}
                className="w-full rounded-2xl border-2 border-slate-200 px-3.5 py-2.5 text-sm font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
              />
              {renameError && (
                <div className="rounded-2xl border border-rose-300 bg-rose-50 p-3 text-xs font-bold text-rose-800">
                  {renameError}
                </div>
              )}
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setRenamingTarget(null)}
                  className="px-4 py-2 rounded-2xl border border-slate-200 text-slate-700 text-xs sm:text-sm font-bold"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={renameLoading}
                  className="btn-toy inline-flex items-center gap-1.5 px-5 py-2 bg-sky-500 hover:bg-sky-600 border-sky-700 text-white text-xs sm:text-sm"
                >
                  {renameLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                  <span>Lưu</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Revoke Device Confirm Modal */}
      {revokingTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/45 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="bg-white border-2 border-rose-200 rounded-3xl shadow-2xl w-full max-w-sm p-6 space-y-4 animate-pop-in">
            <h3 className="text-base sm:text-lg font-black text-slate-900">
              Gỡ máy {revokingTarget.name}?
            </h3>
            <p className="text-xs sm:text-sm font-semibold text-slate-600">
              Máy tính này sẽ ngừng kết nối với hồ sơ {revokingTarget.childName}. Bạn có thể ghép lại bất cứ lúc nào.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRevokingTarget(null)}
                className="px-4 py-2 rounded-2xl border border-slate-200 text-slate-700 text-xs sm:text-sm font-bold hover:bg-slate-50"
              >
                Hủy
              </button>
              <button
                type="button"
                disabled={revokeLoading}
                onClick={handleConfirmRevokeDevice}
                className="btn-toy inline-flex items-center gap-1.5 px-5 py-2 bg-rose-500 hover:bg-rose-600 border-rose-700 disabled:opacity-60 text-white text-xs sm:text-sm"
              >
                {revokeLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                <span>Gỡ máy</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* F5 Child-View Accounts Modal */}
      {cvModalChild && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/45 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="child-view-modal-title"
        >
          <div className="bg-white border-2 border-purple-200 rounded-3xl shadow-2xl w-full max-w-md overflow-hidden animate-pop-in">
            <div className="px-6 py-4 bg-purple-50/70 border-b border-purple-100 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 min-w-0">
                <KidAvatar name={cvModalChild.name} size="sm" />
                <div className="min-w-0">
                  <h3 id="child-view-modal-title" className="text-base font-black text-slate-900 truncate">
                    Tài khoản xem của {cvModalChild.name}
                  </h3>
                  <p className="text-[11px] font-bold text-purple-800">
                    Chỉ xem thời gian, nhiệm vụ &amp; lịch sử minh bạch
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setCvModalChild(null)}
                className="p-1.5 rounded-xl text-slate-500 hover:bg-white"
                aria-label="Đóng"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 space-y-4 max-h-[75vh] overflow-y-auto">
              {cvNotice && (
                <div
                  role="status"
                  className="rounded-2xl border border-emerald-300 bg-emerald-50 p-3 text-xs font-bold text-emerald-950 flex items-center gap-2"
                >
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                  <span>{cvNotice}</span>
                </div>
              )}

              {cvError && (
                <div
                  role="alert"
                  className="rounded-2xl border border-rose-300 bg-rose-50 p-3 text-xs font-bold text-rose-900 flex items-center gap-2"
                >
                  <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
                  <span>{cvError}</span>
                </div>
              )}

              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-extrabold text-slate-600">
                  Danh sách tài khoản ({cvAccounts.length})
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setCvShowForm((prev) => !prev);
                    setCvError('');
                  }}
                  className="btn-toy inline-flex items-center gap-1 px-3 py-1.5 bg-purple-600 hover:bg-purple-700 border-purple-800 text-white text-xs"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>{cvShowForm ? 'Đóng biểu mẫu' : 'Tạo tài khoản'}</span>
                </button>
              </div>

              {cvShowForm && (
                <form
                  onSubmit={handleCreateChildViewAccount}
                  className="rounded-2xl border-2 border-purple-200 bg-purple-50/40 p-4 space-y-3 animate-pop-in"
                >
                  <div>
                    <label className="block text-xs font-extrabold text-slate-700 mb-1">
                      Email đăng nhập cho Bé
                    </label>
                    <input
                      type="email"
                      required
                      value={cvEmail}
                      onChange={(e) => setCvEmail(e.target.value)}
                      placeholder="beminh@example.com"
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-purple-400"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-extrabold text-slate-700 mb-1">
                      Tên hiển thị (không bắt buộc)
                    </label>
                    <input
                      type="text"
                      maxLength={120}
                      value={cvFullName}
                      onChange={(e) => setCvFullName(e.target.value)}
                      placeholder={`Góc xem ${cvModalChild.name}`}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-purple-400"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-extrabold text-slate-700 mb-1">
                      Mật khẩu (tối thiểu 10 ký tự)
                    </label>
                    <div className="relative">
                      <input
                        type={cvShowPassword ? 'text' : 'password'}
                        required
                        minLength={10}
                        maxLength={128}
                        value={cvPassword}
                        onChange={(e) => setCvPassword(e.target.value)}
                        placeholder="Ít nhất 10 ký tự..."
                        className="w-full rounded-xl border border-slate-200 bg-white pl-3 pr-10 py-2 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-purple-400"
                      />
                      <button
                        type="button"
                        onClick={() => setCvShowPassword((prev) => !prev)}
                        aria-label={cvShowPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"
                      >
                        {cvShowPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>

                  <div className="flex justify-end gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => setCvShowForm(false)}
                      className="px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs font-bold text-slate-600"
                    >
                      Hủy
                    </button>
                    <button
                      type="submit"
                      disabled={cvSubmitting}
                      className="btn-toy inline-flex items-center gap-1.5 px-4 py-1.5 bg-purple-600 hover:bg-purple-700 border-purple-800 disabled:opacity-60 text-white text-xs"
                    >
                      {cvSubmitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                      <span>Tạo ngay</span>
                    </button>
                  </div>
                </form>
              )}

              {cvLoading ? (
                <div className="py-6 text-center text-xs font-bold text-slate-500 flex items-center justify-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin text-purple-600" />
                  <span>Đang tải danh sách...</span>
                </div>
              ) : cvAccounts.length === 0 ? (
                <p className="rounded-2xl bg-slate-50 border border-dashed border-slate-200 p-4 text-xs font-semibold text-slate-500 text-center">
                  Chưa có tài khoản xem nào cho {cvModalChild.name}. Bấm &ldquo;Tạo tài khoản&rdquo; để cấp quyền chỉ-xem cho bé.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {cvAccounts.map((acc) => (
                    <div
                      key={acc.id}
                      className="rounded-2xl border border-amber-100 bg-[#FFFDF7] px-3.5 py-3 flex items-center justify-between gap-2.5"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-xs sm:text-sm font-black text-slate-900 truncate">
                            {acc.email}
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-black ${
                              acc.isActive
                                ? 'bg-emerald-100 text-emerald-900'
                                : 'bg-slate-200 text-slate-600'
                            }`}
                          >
                            {acc.isActive ? 'Đang hoạt động' : 'Đã thu hồi'}
                          </span>
                        </div>
                        <p className="text-[11px] font-semibold text-slate-500 truncate mt-0.5">
                          {acc.fullName}
                        </p>
                      </div>

                      {acc.isActive && (
                        <button
                          type="button"
                          disabled={cvRevokingId === acc.id}
                          onClick={() => handleRevokeChildViewAccount(acc)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-700 disabled:opacity-60 text-xs font-extrabold shrink-0"
                        >
                          {cvRevokingId === acc.id ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <ShieldOff className="w-3.5 h-3.5" />
                          )}
                          <span>Thu hồi</span>
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
