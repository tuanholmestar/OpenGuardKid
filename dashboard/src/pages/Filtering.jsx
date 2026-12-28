import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  AppWindow,
  Archive,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Edit3,
  Globe,
  Infinity as InfinityIcon,
  Layers,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import ActivePolicyBanner from '../components/ActivePolicyBanner';
import { apiClient } from '../services/apiClient';

const COMMON_WEB_TLD_REGEX =
  /\.(com|net|org|vn|io|tv|gg|co|edu|gov)(\.[a-z]{2,})?(:\d+)?$/i;

function isWebDomainOrUrl(value) {
  const trimmed = String(value || '').trim();
  if (!trimmed) return false;
  if (trimmed.includes('://') || trimmed.includes('/')) return true;
  if (/\.exe$/i.test(trimmed)) return false;
  return COMMON_WEB_TLD_REGEX.test(trimmed);
}

function generateRandomSha256() {
  const hex = '0123456789abcdef';
  let out = '';
  for (let i = 0; i < 64; i += 1) {
    out += hex[Math.floor(Math.random() * hex.length)];
  }
  return out;
}

function ToggleSwitch({ checked, onChange, disabled, label, invertColor = false }) {
  // When invertColor=true (e.g. "Allowed" switch where ON = Allowed = green, OFF = Blocked = rose/gray)
  const activeBg = invertColor
    ? 'bg-emerald-500 border-emerald-600'
    : 'bg-sky-600 border-sky-700';
  const inactiveBg = invertColor
    ? 'bg-rose-400 border-rose-500'
    : 'bg-slate-300 border-slate-400';

  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={onChange}
      className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 transition-colors duration-200 ease-in-out disabled:opacity-50 ${
        checked ? activeBg : inactiveBg
      }`}
    >
      <span
        className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-xs transition duration-200 ease-in-out mt-0.5 ${
          checked ? 'translate-x-5' : 'translate-x-0.5'
        }`}
      />
    </button>
  );
}

export default function Filtering({ activeChild, activeDevice, nt6Allowlist, onStateChange }) {
  const [subTab, setSubTab] = useState('apps'); // 'apps' | 'groups' | 'web'
  const [searchQuery, setSearchQuery] = useState('');
  const [showAddApp, setShowAddApp] = useState(false);

  // Add App form state
  const [appName, setAppName] = useState('');
  const [processName, setProcessName] = useState('');
  const [sha256, setSha256] = useState(() => generateRandomSha256());
  const [appGroup, setAppGroup] = useState('Học tập');
  const [appBlocked, setAppBlocked] = useState(false);
  const [submittingApp, setSubmittingApp] = useState(false);
  const [formError, setFormError] = useState('');

  // F1 App Group Budgets state
  const [appGroups, setAppGroups] = useState([]);
  const [groupUsageById, setGroupUsageById] = useState({});
  const [groupsLoading, setGroupsLoading] = useState(false);
  const [showGroupForm, setShowGroupForm] = useState(false);
  const [editingGroupId, setEditingGroupId] = useState(null);
  const [groupName, setGroupName] = useState('');
  const [groupDesc, setGroupDesc] = useState('');
  const [groupUnlimited, setGroupUnlimited] = useState(false);
  const [groupDailyMin, setGroupDailyMin] = useState(45);
  const [groupItems, setGroupItems] = useState([]);
  const [groupItemInput, setGroupItemInput] = useState('');
  const [groupItemDisplayInput, setGroupItemDisplayInput] = useState('');
  const [savingGroup, setSavingGroup] = useState(false);
  const [groupFormError, setGroupFormError] = useState('');

  const [busyKey, setBusyKey] = useState(null);
  const [banner, setBanner] = useState(null);

  // Custom Website Allow / Block list
  const [domainInput, setDomainInput] = useState('');
  const [domainMode, setDomainMode] = useState('block');
  const [submittingDomain, setSubmittingDomain] = useState(false);
  const [showNt6Details, setShowNt6Details] = useState(false);

  const customDomains = activeChild.customDomains || [];

  const loadAppGroups = useCallback(async () => {
    setGroupsLoading(true);
    try {
      const [groupsRes, usageRes] = await Promise.all([
        apiClient.listAppGroups(activeChild.id),
        apiClient.getAppGroupsUsage(activeChild.id).catch(() => ({ groups: [] })),
      ]);
      setAppGroups(Array.isArray(groupsRes?.groups) ? groupsRes.groups : []);
      const usageMap = {};
      for (const entry of usageRes?.groups || []) {
        usageMap[entry.groupId] = entry;
      }
      setGroupUsageById(usageMap);
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không tải được nhóm ngân sách ứng dụng.' });
    } finally {
      setGroupsLoading(false);
    }
  }, [activeChild.id]);

  useEffect(() => {
    setBanner(null);
    setSearchQuery('');
    setShowAddApp(false);
    setFormError('');
    setDomainInput('');
    setShowGroupForm(false);
    setEditingGroupId(null);
    setGroupFormError('');
    loadAppGroups();
  }, [activeChild.id, loadAppGroups]);

  const openCreateGroupForm = () => {
    setEditingGroupId(null);
    setGroupName('');
    setGroupDesc('');
    setGroupUnlimited(false);
    setGroupDailyMin(45);
    setGroupItems([]);
    setGroupItemInput('');
    setGroupItemDisplayInput('');
    setGroupFormError('');
    setShowGroupForm(true);
  };

  const openEditGroupForm = (group) => {
    setEditingGroupId(group.id);
    setGroupName(group.name);
    setGroupDesc(group.description || '');
    setGroupUnlimited(group.dailyLimitMin == null);
    setGroupDailyMin(group.dailyLimitMin ?? 45);
    setGroupItems(
      (group.items || []).map((it) => ({
        appIdentifier: it.appIdentifier,
        displayName: it.displayName || '',
      }))
    );
    setGroupItemInput('');
    setGroupItemDisplayInput('');
    setGroupFormError('');
    setShowGroupForm(true);
  };

  const handleAddGroupItemChip = () => {
    const clean = groupItemInput.trim().toLowerCase();
    if (!clean) return;
    if (/[\x00-\x1f/\\]|\/\//.test(clean)) {
      setGroupFormError('Chỉ nhập tên tệp tiến trình (VD: steam.exe) hoặc mã SHA-256 64 ký tự.');
      return;
    }
    if (groupItems.some((it) => it.appIdentifier === clean)) {
      setGroupFormError(`Ứng dụng "${clean}" đã có trong danh sách nhóm.`);
      return;
    }
    setGroupFormError('');
    setGroupItems((prev) => [
      ...prev,
      { appIdentifier: clean, displayName: groupItemDisplayInput.trim() || '' },
    ]);
    setGroupItemInput('');
    setGroupItemDisplayInput('');
  };

  const handleSaveAppGroup = async (e) => {
    e.preventDefault();
    setGroupFormError('');
    setSavingGroup(true);
    try {
      const payload = {
        name: groupName.trim(),
        description: groupDesc.trim() || null,
        dailyLimitMin: groupUnlimited ? null : Number(groupDailyMin),
        items: groupItems.map((it) => ({
          appIdentifier: it.appIdentifier,
          displayName: it.displayName || null,
        })),
      };
      if (editingGroupId) {
        await apiClient.updateAppGroup(activeChild.id, editingGroupId, payload);
        setBanner({ type: 'success', text: `Đã cập nhật nhóm "${payload.name}".` });
      } else {
        await apiClient.createAppGroup(activeChild.id, payload);
        setBanner({ type: 'success', text: `Đã tạo nhóm ngân sách "${payload.name}".` });
      }
      setShowGroupForm(false);
      setEditingGroupId(null);
      await loadAppGroups();
    } catch (err) {
      setGroupFormError(err.message || 'Không lưu được nhóm ngân sách.');
    } finally {
      setSavingGroup(false);
    }
  };

  const handleArchiveOrDeleteGroup = async (group, archive) => {
    setBusyKey(`grp-${archive ? 'arch' : 'del'}-${group.id}`);
    setBanner(null);
    try {
      await apiClient.deleteAppGroup(activeChild.id, group.id, { archive });
      setBanner({
        type: 'success',
        text: archive
          ? `Đã lưu trữ nhóm "${group.name}" và giải phóng các ứng dụng trong nhóm.`
          : `Đã xóa nhóm "${group.name}".`,
      });
      await loadAppGroups();
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không thực hiện được thao tác trên nhóm.' });
    } finally {
      setBusyKey(null);
    }
  };

  const filteredApps = activeChild.apps.filter((app) => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return true;
    return (
      app.name.toLowerCase().includes(q) ||
      app.processName.toLowerCase().includes(q) ||
      app.group.toLowerCase().includes(q)
    );
  });

  const handleOpenAddApp = () => {
    setFormError('');
    if (!sha256) setSha256(generateRandomSha256());
    setShowAddApp((prev) => !prev);
  };

  const handleAddApp = async (e) => {
    e.preventDefault();
    setFormError('');

    const trimmedExe = processName.trim();
    if (isWebDomainOrUrl(trimmedExe)) {
      setFormError(
        'Đây là địa chỉ trang web, không phải tệp ứng dụng (.exe). Vui lòng chuyển sang thẻ "Trang web" để chặn trang web.'
      );
      return;
    }
    if (!/^[A-Za-z0-9_.\-]+$/.test(trimmedExe)) {
      setFormError(
        'Tên tệp chạy không hợp lệ. Chỉ nhập tên tệp .exe (VD: scratch.exe) gồm chữ cái, số, dấu chấm, gạch dưới hoặc gạch nối.'
      );
      return;
    }

    setSubmittingApp(true);
    try {
      const effectiveHash = sha256.trim() || generateRandomSha256();
      const cleanExe = /\.exe$/i.test(trimmedExe) ? trimmedExe : `${trimmedExe}.exe`;

      const res = await apiClient.addApp(
        activeChild.id,
        activeDevice?.id || '',
        {
          name: appName,
          processName: cleanExe,
          sha256: effectiveHash,
          group: appGroup,
          blocked: appBlocked,
        },
        activeChild
      );
      if (res.state) onStateChange(res.state);
      setBanner({ type: 'success', text: `Đã thêm ứng dụng "${appName.trim()}".` });
      setAppName('');
      setProcessName('');
      setSha256(generateRandomSha256());
      setAppGroup('Học tập');
      setAppBlocked(false);
      setShowAddApp(false);
    } catch (err) {
      setFormError(err.message);
    } finally {
      setSubmittingApp(false);
    }
  };

  const handleToggleApp = async (appId) => {
    setBusyKey(`app-${appId}`);
    setBanner(null);
    try {
      const res = await apiClient.toggleApp(
        activeChild.id,
        activeDevice?.id || '',
        appId,
        activeChild
      );
      if (res.state) onStateChange(res.state);
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không cập nhật được ứng dụng.' });
    } finally {
      setBusyKey(null);
    }
  };

  const handleDeleteApp = async (app) => {
    setBusyKey(`app-del-${app.id}`);
    setBanner(null);
    try {
      const res = await apiClient.deleteApp(
        activeChild.id,
        activeDevice?.id || '',
        app.id,
        activeChild
      );
      if (res.state) onStateChange(res.state);
      setBanner({ type: 'success', text: `Đã xóa "${app.name}".` });
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không xóa được ứng dụng.' });
    } finally {
      setBusyKey(null);
    }
  };

  const handleAddDomain = async (e) => {
    e.preventDefault();
    setSubmittingDomain(true);
    setBanner(null);
    try {
      const res = await apiClient.addCustomDomain(activeChild.id, activeDevice?.id || '', {
        domain: domainInput,
        mode: domainMode,
      });
      if (res.state) onStateChange(res.state);
      setDomainInput('');
      setBanner({
        type: 'success',
        text: `Đã ${res.domain.mode === 'allow' ? 'cho phép' : 'chặn'} ${res.domain.domain}.`,
      });
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không thêm được tên miền.' });
    } finally {
      setSubmittingDomain(false);
    }
  };

  const handleToggleDomain = async (domainId) => {
    setBusyKey(`dom-${domainId}`);
    setBanner(null);
    try {
      const res = await apiClient.toggleCustomDomain(activeChild.id, activeDevice?.id || '', domainId);
      if (res.state) onStateChange(res.state);
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không đổi được trạng thái trang web.' });
    } finally {
      setBusyKey(null);
    }
  };

  const handleDeleteDomain = async (dom) => {
    setBusyKey(`dom-del-${dom.id}`);
    setBanner(null);
    try {
      const res = await apiClient.deleteCustomDomain(activeChild.id, activeDevice?.id || '', dom.id);
      if (res.state) onStateChange(res.state);
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không xóa được trang web.' });
    } finally {
      setBusyKey(null);
    }
  };

  const handleToggleCategory = async (catId) => {
    setBusyKey(`cat-${catId}`);
    setBanner(null);
    try {
      const res = await apiClient.toggleWebCategory(
        activeChild.id,
        activeDevice?.id || '',
        catId,
        activeChild
      );
      if (res.state) onStateChange(res.state);
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không cập nhật được chủ đề web.' });
    } finally {
      setBusyKey(null);
    }
  };

  const handleToggleSafeSearch = async () => {
    setBusyKey('safesearch');
    setBanner(null);
    try {
      const res = await apiClient.toggleSafeSearch(
        activeChild.id,
        activeDevice?.id || '',
        activeChild
      );
      if (res.state) onStateChange(res.state);
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không cập nhật được Tìm kiếm an toàn.' });
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="space-y-5">
      <ActivePolicyBanner activeChild={activeChild} activeDevice={activeDevice} />

      {/* 3 Clean Sub-Tabs Switcher: Ứng dụng | Nhóm ngân sách | Trang web */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex flex-wrap p-1.5 rounded-2xl bg-white border border-slate-200/90 shadow-2xs gap-1">
          <button
            type="button"
            onClick={() => setSubTab('apps')}
            className={`inline-flex items-center gap-2 px-4 sm:px-5 py-2 rounded-xl text-sm font-black transition-all ${
              subTab === 'apps'
                ? 'bg-sky-600 text-white shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <AppWindow className="w-4 h-4" />
            <span>Ứng dụng ({activeChild.apps.length})</span>
          </button>

          <button
            type="button"
            onClick={() => setSubTab('groups')}
            className={`inline-flex items-center gap-2 px-4 sm:px-5 py-2 rounded-xl text-sm font-black transition-all ${
              subTab === 'groups'
                ? 'bg-sky-600 text-white shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Layers className="w-4 h-4" />
            <span>Nhóm ngân sách ({appGroups.length})</span>
          </button>

          <button
            type="button"
            onClick={() => setSubTab('web')}
            className={`inline-flex items-center gap-2 px-4 sm:px-5 py-2 rounded-xl text-sm font-black transition-all ${
              subTab === 'web'
                ? 'bg-sky-600 text-white shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Globe className="w-4 h-4" />
            <span>Trang web{customDomains.length > 0 ? ` (${customDomains.length})` : ''}</span>
          </button>
        </div>
      </div>

      {banner && (
        <div
          role={banner.type === 'error' ? 'alert' : 'status'}
          className={`rounded-2xl border px-4 py-3 text-xs sm:text-sm font-bold flex items-center justify-between gap-3 ${
            banner.type === 'error'
              ? 'bg-rose-50 border-rose-300 text-rose-900'
              : 'bg-emerald-50 border-emerald-300 text-emerald-950'
          }`}
        >
          <div className="flex items-center gap-2">
            {banner.type === 'error' ? (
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

      {/* SUB-TAB 1: ỨNG DỤNG */}
      {subTab === 'apps' && (
        <section className="bg-white border border-slate-200/90 rounded-3xl shadow-storybook p-5 sm:p-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="relative flex-1 max-w-xs">
              <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Tìm ứng dụng..."
                className="w-full rounded-2xl border-2 border-slate-200 bg-slate-50/60 focus:bg-white pl-9 pr-3.5 py-2 text-xs sm:text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-sky-400"
              />
            </div>

            <button
              type="button"
              onClick={handleOpenAddApp}
              className="btn-toy inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-sky-600 hover:bg-sky-700 border-sky-800 text-white text-xs sm:text-sm self-start sm:self-auto"
            >
              <Plus className="w-4 h-4" />
              <span>Thêm ứng dụng</span>
            </button>
          </div>

          {/* Collapsible Add-App Form */}
          {showAddApp && (
            <form
              onSubmit={handleAddApp}
              className="rounded-2xl border-2 border-sky-200 bg-sky-50/50 p-4 space-y-3 animate-pop-in"
            >
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-extrabold text-slate-700 mb-1">
                    Tên ứng dụng
                  </label>
                  <input
                    type="text"
                    required
                    minLength={2}
                    maxLength={60}
                    value={appName}
                    onChange={(e) => setAppName(e.target.value)}
                    placeholder="VD: Scratch"
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-bold focus:outline-none focus:ring-2 focus:ring-sky-400"
                  />
                </div>

                <div>
                  <label className="block text-xs font-extrabold text-slate-700 mb-1">
                    Tệp chạy (.exe)
                  </label>
                  <input
                    type="text"
                    required
                    value={processName}
                    onChange={(e) => setProcessName(e.target.value)}
                    placeholder="scratch.exe"
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-mono font-bold focus:outline-none focus:ring-2 focus:ring-sky-400"
                  />
                </div>

                <div>
                  <label className="block text-xs font-extrabold text-slate-700 mb-1">
                    Nhóm
                  </label>
                  <select
                    value={appGroup}
                    onChange={(e) => setAppGroup(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                  >
                    <option value="Học tập">Học tập</option>
                    <option value="Trò chơi">Trò chơi</option>
                    <option value="Giải trí">Giải trí</option>
                    <option value="Khác">Khác</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-end">
                <div className="sm:col-span-7">
                  <div className="flex items-center justify-between mb-1">
                    <label className="text-[11px] font-bold text-slate-500">
                      Mã định danh SHA-256 (đã tạo sẵn hoặc dán mã tệp)
                    </label>
                    <button
                      type="button"
                      onClick={() => setSha256(generateRandomSha256())}
                      className="text-[11px] font-extrabold text-sky-700 hover:underline"
                    >
                      Tạo mã mới
                    </button>
                  </div>
                  <input
                    type="text"
                    required
                    minLength={64}
                    maxLength={64}
                    pattern="[a-fA-F0-9]{64}"
                    value={sha256}
                    onChange={(e) => setSha256(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-mono text-slate-600 focus:outline-none focus:ring-2 focus:ring-sky-400"
                  />
                </div>

                <div className="sm:col-span-5 flex items-center justify-between sm:justify-end gap-3">
                  <label className="inline-flex items-center gap-1.5 text-xs font-extrabold text-slate-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={appBlocked}
                      onChange={(e) => setAppBlocked(e.target.checked)}
                      className="rounded border-slate-300 text-rose-600"
                    />
                    <span>Chặn ngay</span>
                  </label>

                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => setShowAddApp(false)}
                      className="px-3 py-2 rounded-xl bg-white border border-slate-200 text-xs font-bold text-slate-600"
                    >
                      Hủy
                    </button>
                    <button
                      type="submit"
                      disabled={submittingApp}
                      className="btn-toy px-4 py-2 bg-sky-600 hover:bg-sky-700 border-sky-800 disabled:opacity-60 text-white text-xs"
                    >
                      {submittingApp ? 'Đang lưu...' : 'Lưu'}
                    </button>
                  </div>
                </div>
              </div>

              {formError && (
                <p className="text-xs font-bold text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-3 py-2">
                  {formError}
                </p>
              )}
            </form>
          )}

          {/* Clean App List */}
          {filteredApps.length === 0 ? (
            <p className="py-8 text-center text-sm font-semibold text-slate-500">
              {activeChild.apps.length === 0
                ? 'Chưa có ứng dụng nào. Bấm "+ Thêm ứng dụng" để bắt đầu.'
                : 'Không tìm thấy ứng dụng phù hợp.'}
            </p>
          ) : (
            <div className="divide-y divide-slate-100">
              {filteredApps.map((app) => {
                const isAllowed = !app.blocked;
                return (
                  <div
                    key={app.id}
                    className="py-3 flex items-center justify-between gap-3"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-xs font-extrabold border shrink-0 ${
                          app.group === 'Khác'
                            ? 'bg-slate-100 text-slate-700 border-slate-200'
                            : 'bg-sky-50 text-sky-900 border-sky-200/80'
                        }`}
                      >
                        {app.group}
                      </span>
                      <div className="min-w-0">
                        <p className="text-sm font-black text-slate-900 truncate">{app.name}</p>
                        <p className="text-[11px] font-mono text-slate-400 truncate">
                          {app.processName}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-3 shrink-0">
                      <span
                        className={`text-xs font-extrabold ${
                          isAllowed ? 'text-emerald-700' : 'text-rose-600'
                        }`}
                      >
                        {isAllowed ? 'Cho phép' : 'Đang chặn'}
                      </span>
                      <ToggleSwitch
                        checked={isAllowed}
                        invertColor
                        disabled={busyKey === `app-${app.id}`}
                        label={`Bật hoặc chặn ${app.name}`}
                        onChange={() => handleToggleApp(app.id)}
                      />
                      <button
                        type="button"
                        disabled={busyKey === `app-del-${app.id}`}
                        onClick={() => handleDeleteApp(app)}
                        title={`Xóa ${app.name}`}
                        aria-label={`Xóa ${app.name}`}
                        className="p-1.5 rounded-xl text-slate-400 hover:text-rose-600 hover:bg-rose-50 disabled:opacity-40 transition-colors"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* SUB-TAB 2: NHÓM NGÂN SÁCH (F1 App Group Budgets) */}
      {subTab === 'groups' && (
        <section className="bg-white border border-slate-200/90 rounded-3xl shadow-storybook p-5 sm:p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base sm:text-lg font-black text-slate-900">
                Nhóm ngân sách ứng dụng của {activeChild.name}
              </h2>
              <p className="text-xs font-semibold text-slate-500 mt-0.5">
                Cấp hạn mức riêng cho từng nhóm ứng dụng (VD: Game 45p/ngày, Học tập không giới hạn).
              </p>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadAppGroups}
                disabled={groupsLoading}
                title="Làm mới mức sử dụng"
                className="p-2 rounded-2xl border border-slate-200 text-slate-500 hover:text-sky-700 hover:bg-sky-50"
              >
                <RefreshCw className={`w-4 h-4 ${groupsLoading ? 'animate-spin' : ''}`} />
              </button>
              <button
                type="button"
                onClick={openCreateGroupForm}
                className="btn-toy inline-flex items-center gap-1.5 px-4 py-2 bg-sky-600 hover:bg-sky-700 border-sky-800 text-white text-xs sm:text-sm"
              >
                <Plus className="w-4 h-4" />
                <span>Tạo nhóm mới</span>
              </button>
            </div>
          </div>

          {showGroupForm && (
            <form
              onSubmit={handleSaveAppGroup}
              className="rounded-2xl border border-sky-200 bg-sky-50/40 p-4 sm:p-5 space-y-4 animate-pop-in"
            >
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-black text-slate-900">
                  {editingGroupId ? 'Chỉnh sửa nhóm ngân sách' : 'Tạo nhóm ngân sách mới'}
                </h3>
                <button
                  type="button"
                  onClick={() => {
                    setShowGroupForm(false);
                    setEditingGroupId(null);
                  }}
                  className="p-1 rounded-lg text-slate-400 hover:bg-white"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-extrabold text-slate-700 mb-1">
                    Tên nhóm
                  </label>
                  <input
                    type="text"
                    required
                    maxLength={80}
                    value={groupName}
                    onChange={(e) => setGroupName(e.target.value)}
                    placeholder="VD: Nhóm Trò chơi"
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-bold focus:outline-none focus:ring-2 focus:ring-sky-400"
                  />
                </div>

                <div>
                  <label className="block text-xs font-extrabold text-slate-700 mb-1">
                    Mô tả ngắn (không bắt buộc)
                  </label>
                  <input
                    type="text"
                    maxLength={255}
                    value={groupDesc}
                    onChange={(e) => setGroupDesc(e.target.value)}
                    placeholder="VD: Các game trên máy tính"
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-sky-400"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-4 rounded-2xl bg-white border border-slate-200 px-4 py-3">
                <label className="inline-flex items-center gap-2 text-xs sm:text-sm font-extrabold text-slate-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={groupUnlimited}
                    onChange={(e) => setGroupUnlimited(e.target.checked)}
                    className="rounded border-slate-300 text-sky-600"
                  />
                  <span>Không giới hạn thời gian mỗi ngày</span>
                </label>

                {!groupUnlimited && (
                  <div className="flex items-center gap-2">
                    <label className="text-xs font-extrabold text-slate-600">
                      Hạn mức/ngày:
                    </label>
                    <input
                      type="number"
                      required
                      min={5}
                      max={720}
                      value={groupDailyMin}
                      onChange={(e) => setGroupDailyMin(e.target.value)}
                      className="w-24 rounded-xl border-2 border-slate-200 px-3 py-1.5 text-sm font-black text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                    />
                    <span className="text-xs font-bold text-slate-500">phút (5–720)</span>
                  </div>
                )}
              </div>

              {/* Group Items Editor */}
              <div className="space-y-2">
                <label className="block text-xs font-extrabold text-slate-700">
                  Ứng dụng trong nhóm (tên tiến trình .exe hoặc mã SHA-256)
                </label>

                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    type="text"
                    value={groupItemInput}
                    onChange={(e) => setGroupItemInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        handleAddGroupItemChip();
                      }
                    }}
                    placeholder="VD: steam.exe hoặc mã SHA-256"
                    className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs sm:text-sm font-mono font-bold focus:outline-none focus:ring-2 focus:ring-sky-400"
                  />
                  <input
                    type="text"
                    value={groupItemDisplayInput}
                    onChange={(e) => setGroupItemDisplayInput(e.target.value)}
                    placeholder="Tên hiển thị (VD: Steam)"
                    className="sm:w-44 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs sm:text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-sky-400"
                  />
                  <button
                    type="button"
                    onClick={handleAddGroupItemChip}
                    className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-900 text-white text-xs font-extrabold shrink-0"
                  >
                    + Thêm vào nhóm
                  </button>
                </div>

                {activeChild.apps.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 pt-1">
                    <span className="text-[11px] font-bold text-slate-500">Chọn nhanh:</span>
                    {activeChild.apps.slice(0, 6).map((app) => {
                      const proc = app.processName.toLowerCase();
                      const alreadyAdded = groupItems.some((it) => it.appIdentifier === proc);
                      return (
                        <button
                          key={app.id}
                          type="button"
                          disabled={alreadyAdded}
                          onClick={() =>
                            setGroupItems((prev) => [
                              ...prev,
                              { appIdentifier: proc, displayName: app.name },
                            ])
                          }
                          className="px-2.5 py-1 rounded-full text-[11px] font-bold border bg-white hover:bg-sky-50 border-slate-200 text-slate-700 disabled:opacity-40"
                        >
                          + {app.name}
                        </button>
                      );
                    })}
                  </div>
                )}

                {groupItems.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {groupItems.map((it) => (
                      <span
                        key={it.appIdentifier}
                        className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white border border-sky-200 text-xs font-bold text-slate-800"
                      >
                        <span>{it.displayName || it.appIdentifier}</span>
                        {it.displayName && (
                          <code className="font-mono text-[10px] text-slate-400">
                            ({it.appIdentifier.slice(0, 16)})
                          </code>
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            setGroupItems((prev) =>
                              prev.filter((x) => x.appIdentifier !== it.appIdentifier)
                            )
                          }
                          className="text-slate-400 hover:text-rose-600"
                          aria-label={`Bỏ ${it.appIdentifier}`}
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}
              </div>

              {groupFormError && (
                <p className="text-xs font-bold text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-3 py-2">
                  {groupFormError}
                </p>
              )}

              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setShowGroupForm(false);
                    setEditingGroupId(null);
                  }}
                  className="px-4 py-2 rounded-xl bg-white border border-slate-200 text-xs font-bold text-slate-600"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={savingGroup}
                  className="btn-toy inline-flex items-center gap-1.5 px-5 py-2 bg-sky-600 hover:bg-sky-700 border-sky-800 disabled:opacity-60 text-white text-xs sm:text-sm"
                >
                  {savingGroup && <Loader2 className="w-4 h-4 animate-spin" />}
                  <span>{editingGroupId ? 'Cập nhật nhóm' : 'Lưu nhóm'}</span>
                </button>
              </div>
            </form>
          )}

          {groupsLoading && appGroups.length === 0 ? (
            <div className="py-8 text-center text-xs font-bold text-slate-500 flex items-center justify-center gap-2">
              <Loader2 className="w-4 h-4 animate-spin text-sky-600" />
              <span>Đang tải nhóm ngân sách...</span>
            </div>
          ) : appGroups.length === 0 ? (
            <p className="py-8 text-center text-sm font-semibold text-slate-500">
              Chưa có nhóm ngân sách nào. Bấm &ldquo;+ Tạo nhóm mới&rdquo; để đặt hạn mức riêng cho từng nhóm ứng dụng.
            </p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {appGroups.map((group) => {
                const usage = groupUsageById[group.id];
                const usedMin = Math.round(Number(usage?.usedMin ?? 0));
                const isUnlimited = group.dailyLimitMin == null;
                const pct = isUnlimited
                  ? 0
                  : Math.min(100, Math.round((usedMin / Math.max(1, group.dailyLimitMin)) * 100));
                const exceeded = Boolean(usage?.exceeded);

                return (
                  <div
                    key={group.id}
                    className={`rounded-2xl border p-4 space-y-3 transition-colors ${
                      exceeded
                        ? 'bg-rose-50/50 border-rose-200'
                        : 'bg-slate-50/60 border-slate-200/90'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <h3 className="text-sm sm:text-base font-black text-slate-900 truncate">
                            {group.name}
                          </h3>
                          {isUnlimited ? (
                            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-900 text-[11px] font-black">
                              <InfinityIcon className="w-3 h-3" />
                              Không giới hạn
                            </span>
                          ) : (
                            <span
                              className={`px-2.5 py-0.5 rounded-full text-[11px] font-black ${
                                exceeded
                                  ? 'bg-rose-100 text-rose-800'
                                  : 'bg-sky-100 text-sky-900'
                              }`}
                            >
                              {group.dailyLimitMin} phút/ngày
                            </span>
                          )}
                        </div>
                        {group.description && (
                          <p className="text-xs font-semibold text-slate-500 mt-0.5">
                            {group.description}
                          </p>
                        )}
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={() => openEditGroupForm(group)}
                          title="Sửa nhóm"
                          className="p-1.5 rounded-xl text-slate-400 hover:text-sky-700 hover:bg-white"
                        >
                          <Edit3 className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          disabled={busyKey === `grp-arch-${group.id}`}
                          onClick={() => handleArchiveOrDeleteGroup(group, true)}
                          title="Lưu trữ nhóm (giải phóng ứng dụng)"
                          className="p-1.5 rounded-xl text-slate-400 hover:text-sky-700 hover:bg-white disabled:opacity-40"
                        >
                          <Archive className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          disabled={busyKey === `grp-del-${group.id}`}
                          onClick={() => handleArchiveOrDeleteGroup(group, false)}
                          title="Xóa nhóm"
                          className="p-1.5 rounded-xl text-slate-400 hover:text-rose-600 hover:bg-white disabled:opacity-40"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>

                    {/* Live Daily Usage Bar */}
                    <div className="space-y-1">
                      <div className="flex items-center justify-between text-xs font-bold">
                        <span className="text-slate-600">
                          Hôm nay: <strong className="text-slate-900">{usedMin} phút</strong>
                          {!isUnlimited && ` / ${group.dailyLimitMin} phút`}
                        </span>
                        <span
                          className={
                            exceeded
                              ? 'text-rose-700'
                              : isUnlimited
                                ? 'text-emerald-700'
                                : 'text-sky-700'
                          }
                        >
                          {isUnlimited
                            ? 'Thoải mái'
                            : exceeded
                              ? 'Đã hết ngân sách'
                              : `Còn ${Math.max(0, Math.round(usage?.remainingMin ?? group.dailyLimitMin - usedMin))}p`}
                        </span>
                      </div>
                      {!isUnlimited && (
                        <div className="w-full h-2.5 bg-sky-100 rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full transition-all duration-500 ${
                              exceeded ? 'bg-rose-500' : 'bg-sky-500'
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      )}
                    </div>

                    {/* Assigned Apps Chips */}
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {group.items.length === 0 ? (
                        <span className="text-[11px] font-semibold text-slate-400">
                          Chưa gán ứng dụng nào.
                        </span>
                      ) : (
                        group.items.map((it) => (
                          <span
                            key={it.id || it.appIdentifier}
                            className="px-2.5 py-0.5 rounded-full bg-white border border-slate-200 text-[11px] font-bold text-slate-700"
                          >
                            {it.displayName || it.appIdentifier}
                          </span>
                        ))
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* SUB-TAB 3: TRANG WEB */}
      {subTab === 'web' && (
        <div className="space-y-5">
          {/* 1. Clean SafeSearch Toggle Row */}
          <section className="bg-white border border-slate-200/90 rounded-3xl shadow-storybook p-5 flex items-center justify-between gap-4">
            <div>
              <h2 className="text-sm sm:text-base font-black text-slate-900">
                Tìm kiếm an toàn (SafeSearch)
              </h2>
              <p className="text-xs font-semibold text-slate-500 mt-0.5">
                Tự động ẩn hình ảnh &amp; kết quả nhạy cảm trên Google, Bing.
              </p>
            </div>
            <ToggleSwitch
              checked={activeChild.safeSearchEnabled}
              disabled={busyKey === 'safesearch'}
              label="Bật tìm kiếm an toàn"
              onChange={handleToggleSafeSearch}
            />
          </section>

          {/* 2. 6 Compact Category Toggle Pills */}
          <section className="bg-white border border-slate-200/90 rounded-3xl shadow-storybook p-5 space-y-3.5">
            <h2 className="text-sm sm:text-base font-black text-slate-900">
              Chặn nhanh theo nhóm nội dung
            </h2>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {activeChild.webCategories.map((cat) => (
                <div
                  key={cat.id}
                  className={`rounded-2xl border px-4 py-3 flex items-center justify-between gap-3 transition-colors ${
                    cat.blocked
                      ? 'bg-rose-50/70 border-rose-200'
                      : 'bg-slate-50/60 border-slate-200'
                  }`}
                >
                  <div className="min-w-0">
                    <span className="block text-sm font-extrabold text-slate-900 truncate">
                      {cat.name}
                    </span>
                    <span
                      className={`text-[11px] font-bold ${
                        cat.blocked ? 'text-rose-700' : 'text-emerald-700'
                      }`}
                    >
                      {cat.blocked ? 'Đang chặn' : 'Đang mở'}
                    </span>
                  </div>

                  <ToggleSwitch
                    checked={cat.blocked}
                    disabled={busyKey === `cat-${cat.id}`}
                    label={`Chặn nhóm ${cat.name}`}
                    onChange={() => handleToggleCategory(cat.id)}
                  />
                </div>
              ))}
            </div>
          </section>

          {/* 3. Simple Custom Domain Input & List */}
          <section className="bg-white border border-slate-200/90 rounded-3xl shadow-storybook p-5 space-y-4">
            <h2 className="text-sm sm:text-base font-black text-slate-900">
              Chặn hoặc mở riêng từng trang web
            </h2>

            <form onSubmit={handleAddDomain} className="flex flex-col sm:flex-row gap-2.5">
              <input
                type="text"
                required
                value={domainInput}
                onChange={(e) => setDomainInput(e.target.value)}
                placeholder="Nhập tên miền, VD: tiktok.com"
                className="flex-1 rounded-2xl border-2 border-slate-200 bg-slate-50/60 focus:bg-white px-3.5 py-2.5 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-sky-400"
              />
              <div className="flex gap-2 shrink-0">
                <select
                  value={domainMode}
                  onChange={(e) => setDomainMode(e.target.value)}
                  className="rounded-2xl border-2 border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm font-extrabold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                >
                  <option value="block">Chặn</option>
                  <option value="allow">Cho phép</option>
                </select>
                <button
                  type="submit"
                  disabled={submittingDomain}
                  className="btn-toy inline-flex items-center justify-center gap-1.5 px-5 py-2.5 bg-sky-600 hover:bg-sky-700 border-sky-800 disabled:opacity-60 text-white text-sm"
                >
                  {submittingDomain ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Plus className="w-4 h-4" />
                  )}
                  <span>Thêm</span>
                </button>
              </div>
            </form>

            {customDomains.length > 0 && (
              <div className="divide-y divide-slate-100">
                {customDomains.map((dom) => {
                  const isAllowed = dom.mode === 'allow';
                  return (
                    <div
                      key={dom.id}
                      className="py-2.5 flex items-center justify-between gap-3"
                    >
                      <code className="font-mono text-sm font-bold text-slate-900 truncate">
                        {dom.domain}
                      </code>

                      <div className="flex items-center gap-3 shrink-0">
                        <button
                          type="button"
                          disabled={busyKey === `dom-${dom.id}`}
                          onClick={() => handleToggleDomain(dom.id)}
                          className={`px-3 py-1 rounded-full text-xs font-extrabold border transition-colors ${
                            isAllowed
                              ? 'bg-emerald-50 text-emerald-800 border-emerald-200 hover:bg-emerald-100'
                              : 'bg-rose-50 text-rose-800 border-rose-200 hover:bg-rose-100'
                          }`}
                        >
                          {isAllowed ? 'Cho phép' : 'Đang chặn'}
                        </button>
                        <button
                          type="button"
                          disabled={busyKey === `dom-del-${dom.id}`}
                          onClick={() => handleDeleteDomain(dom)}
                          title={`Xóa ${dom.domain}`}
                          aria-label={`Xóa ${dom.domain}`}
                          className="p-1.5 rounded-xl text-slate-400 hover:text-rose-600 hover:bg-rose-50 disabled:opacity-40"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* 4. Compact Green 1-Line Pill for Always-Allowed Education & Emergency Sites */}
          <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 px-4 py-3">
            <button
              type="button"
              onClick={() => setShowNt6Details((prev) => !prev)}
              className="w-full flex items-center justify-between gap-2 text-left text-xs sm:text-sm font-extrabold text-emerald-950"
            >
              <span className="inline-flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>Luôn cho phép trang học tập (*.edu.vn) &amp; khẩn cấp 111</span>
              </span>
              <span className="inline-flex items-center gap-1 text-xs font-bold text-emerald-700 shrink-0">
                <span>{showNt6Details ? 'Ẩn' : 'Xem'}</span>
                {showNt6Details ? (
                  <ChevronUp className="w-3.5 h-3.5" />
                ) : (
                  <ChevronDown className="w-3.5 h-3.5" />
                )}
              </span>
            </button>

            {showNt6Details && (
              <div className="mt-3 pt-3 border-t border-emerald-200/80 grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs animate-pop-in">
                {nt6Allowlist.map((item) => (
                  <div
                    key={item.id}
                    className="rounded-xl bg-white border border-emerald-200 p-3"
                  >
                    <p className="font-black text-slate-900">{item.title}</p>
                    <p className="font-mono text-emerald-800 mt-1">{item.targets}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
