import React, { useState } from 'react';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  Globe,
  Loader2,
  Lock,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import ActivePolicyBanner from '../components/ActivePolicyBanner';
import { apiClient } from '../services/apiClient';

function ToggleSwitch({ checked, onChange, disabled, label, danger = false }) {
  const activeBg = danger ? 'bg-rose-600' : 'bg-indigo-600';
  const inactiveBg = danger ? 'bg-emerald-500' : 'bg-slate-300';
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={onChange}
      className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out disabled:opacity-50 ${checked ? activeBg : inactiveBg
        }`}
    >
      <span
        className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow-sm transition duration-200 ease-in-out ${checked ? 'translate-x-5' : 'translate-x-0'
          }`}
      />
    </button>
  );
}

export default function Filtering({ activeChild, activeDevice, nt6Allowlist, onStateChange }) {
  const [searchQuery, setSearchQuery] = useState('');
  const [addModalOpen, setAddModalOpen] = useState(false);

  // Form thêm ứng dụng mới
  const [appName, setAppName] = useState('');
  const [processName, setProcessName] = useState('');
  const [sha256, setSha256] = useState('');
  const [appGroup, setAppGroup] = useState('Học tập');
  const [appBlocked, setAppBlocked] = useState(false);
  const [submittingApp, setSubmittingApp] = useState(false);
  const [formError, setFormError] = useState('');

  const [copiedId, setCopiedId] = useState(null);
  const [busyKey, setBusyKey] = useState(null);
  const [banner, setBanner] = useState(null);

  // Custom Website Allow / Block list (NT2/NT6)
  const [domainInput, setDomainInput] = useState('');
  const [domainMode, setDomainMode] = useState('block');
  const [domainNote, setDomainNote] = useState('');
  const [domainFilter, setDomainFilter] = useState('all'); // 'all' | 'allow' | 'block'
  const [submittingDomain, setSubmittingDomain] = useState(false);

  const customDomains = activeChild.customDomains || [];
  const filteredDomains = customDomains.filter((d) =>
    domainFilter === 'all' ? true : d.mode === domainFilter
  );

  const filteredApps = activeChild.apps.filter((app) => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return true;
    return (
      app.name.toLowerCase().includes(q) ||
      app.processName.toLowerCase().includes(q) ||
      app.group.toLowerCase().includes(q)
    );
  });

  const handleGenerateSampleHash = () => {
    const hex = '0123456789abcdef';
    let out = '';
    for (let i = 0; i < 64; i += 1) {
      out += hex[Math.floor(Math.random() * hex.length)];
    }
    setSha256(out);
  };

  const handleCopySha = async (app) => {
    try {
      await navigator.clipboard?.writeText(app.sha256);
      setCopiedId(app.id);
      setTimeout(() => setCopiedId(null), 1400);
    } catch {
      // ignore
    }
  };

  const handleAddApp = async (e) => {
    e.preventDefault();
    setFormError('');
    setSubmittingApp(true);
    try {
      const res = await apiClient.addApp(
        activeChild.id,
        activeDevice?.id || '',
        {
          name: appName,
          processName,
          sha256,
          group: appGroup,
          blocked: appBlocked,
        },
        activeChild
      );
      if (res.state) onStateChange(res.state);
      setBanner({ type: 'success', text: `Đã thêm ứng dụng "${appName.trim()}" vào danh sách kiểm soát.` });
      setAppName('');
      setProcessName('');
      setSha256('');
      setAppGroup('Học tập');
      setAppBlocked(false);
      setAddModalOpen(false);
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
      setBanner({ type: 'error', text: err.message || 'Không thể cập nhật trạng thái ứng dụng.' });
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
      setBanner({ type: 'success', text: `Đã xóa ứng dụng "${app.name}" khỏi danh sách kiểm soát.` });
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không thể xóa ứng dụng.' });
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
        note: domainNote,
      });
      if (res.state) onStateChange(res.state);
      setDomainInput('');
      setDomainNote('');
      setBanner({
        type: 'success',
        text: `Đã thêm tên miền ${res.domain.domain} (${res.domain.mode === 'allow' ? 'Cho phép' : 'Chặn'}).`,
      });
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không thể thêm tên miền.' });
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
      setBanner({ type: 'error', text: err.message || 'Không thể đổi trạng thái tên miền.' });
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
      setBanner({ type: 'success', text: `Đã xóa tên miền ${dom.domain}.` });
    } catch (err) {
      setBanner({ type: 'error', text: err.message || 'Không thể xóa tên miền.' });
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
      setBanner({ type: 'error', text: err.message || 'Không thể cập nhật nhóm phân loại web.' });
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
      setBanner({ type: 'error', text: err.message || 'Không thể cập nhật SafeSearch.' });
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">
            Quản lý Ứng dụng &amp; Lọc Web
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Đối chiếu ứng dụng theo mã băm SHA-256 (chống đổi tên tệp) và lọc tên miền qua DNS proxy 127.0.0.1:53.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs text-slate-600 self-start">
          Chính sách mặc định: {activeChild.age <= 11 ? 'Trẻ 6–11 tuổi' : 'Trẻ 12–18 tuổi'}
        </span>
      </div>

      {/* Active Policy Banner (compact) */}
      <ActivePolicyBanner activeChild={activeChild} activeDevice={activeDevice} compact />

      {/* Action Banner */}
      {banner && (
        <div
          role={banner.type === 'error' ? 'alert' : 'status'}
          className={`rounded-xl border p-3.5 text-xs sm:text-sm flex items-start justify-between gap-3 ${
            banner.type === 'error'
              ? 'bg-rose-50 border-rose-200 text-rose-800'
              : 'bg-emerald-50 border-emerald-200 text-emerald-800'
          }`}
        >
          <div className="flex items-start gap-2">
            {banner.type === 'error' ? (
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            ) : (
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
            )}
            <span>{banner.text}</span>
          </div>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="text-current opacity-70 hover:opacity-100"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Section 1: Applications Table (4 Columns) */}
      <section className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <div className="p-5 border-b border-slate-200 flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Danh sách Ứng dụng (SHA-256)
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Nếu trẻ đổi tên <code>notepad.exe</code> thành tên khác, Agent vẫn nhận diện đúng qua mã băm SHA-256.
            </p>
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
            <div className="relative w-full sm:w-60">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Tìm ứng dụng hoặc nhóm..."
                className="w-full rounded-xl border border-slate-200 bg-slate-50 pl-9 pr-3 py-2 text-xs sm:text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>

            <button
              type="button"
              onClick={() => {
                setFormError('');
                setAddModalOpen(true);
              }}
              className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs sm:text-sm font-semibold shadow-sm transition-colors shrink-0"
            >
              <Plus className="w-4 h-4" />
              Thêm ứng dụng mới
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th scope="col" className="px-4 py-3">Tên ứng dụng</th>
                <th scope="col" className="px-4 py-3">Mã băm SHA-256</th>
                <th scope="col" className="px-4 py-3">Nhóm</th>
                <th scope="col" className="px-4 py-3 text-right">Trạng thái</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {filteredApps.map((app) => (
                <tr key={app.id} className="hover:bg-slate-50/70 transition-colors">
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900 text-sm">{app.name}</div>
                    <div className="text-xs font-mono text-slate-400">{app.processName}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1.5">
                      <code
                        className="text-xs font-mono bg-slate-100 text-slate-700 px-2 py-1 rounded-md"
                        title={app.sha256}
                      >
                        {app.sha256.slice(0, 12)}…{app.sha256.slice(-8)}
                      </code>
                      <button
                        type="button"
                        onClick={() => handleCopySha(app)}
                        className="inline-flex items-center gap-1 text-[11px] text-slate-500 hover:text-indigo-600 px-1.5 py-0.5 rounded border border-slate-200 bg-white"
                      >
                        {copiedId === app.id ? (
                          <Check className="w-3 h-3 text-emerald-600" />
                        ) : (
                          <Copy className="w-3 h-3" />
                        )}
                        {copiedId === app.id ? 'Đã chép' : 'Chép'}
                      </button>
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${app.group === 'Học tập'
                        ? 'bg-emerald-50 text-emerald-700'
                        : app.group === 'Trò chơi'
                          ? 'bg-amber-50 text-amber-700'
                          : app.group === 'Giải trí'
                            ? 'bg-sky-50 text-sky-700'
                            : 'bg-slate-100 text-slate-700'
                        }`}
                    >
                      {app.group}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <div className="inline-flex items-center gap-2.5">
                      <span
                        className={`text-xs font-semibold ${app.blocked ? 'text-rose-700' : 'text-emerald-700'
                          }`}
                      >
                        {app.blocked ? 'Đang chặn' : 'Cho phép'}
                      </span>
                      <ToggleSwitch
                        checked={app.blocked}
                        danger
                        disabled={busyKey === `app-${app.id}`}
                        label={`Chặn hoặc mở ${app.name}`}
                        onChange={() => handleToggleApp(app.id)}
                      />
                      <button
                        type="button"
                        disabled={busyKey === `app-del-${app.id}`}
                        onClick={() => handleDeleteApp(app)}
                        title={`Xóa ${app.name}`}
                        aria-label={`Xóa ${app.name}`}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 disabled:opacity-40 transition-colors"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {filteredApps.length === 0 && (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center text-sm text-slate-500">
                    {activeChild.apps.length === 0
                      ? 'Chưa có ứng dụng nào trong danh sách kiểm soát. Hãy bấm "Thêm ứng dụng mới".'
                      : `Không tìm thấy ứng dụng phù hợp với từ khóa "${searchQuery}".`}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Section 2: SafeSearch Enforcement */}
      <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <div
            className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${activeChild.safeSearchEnabled
              ? 'bg-indigo-50 text-indigo-600'
              : 'bg-slate-100 text-slate-500'
              }`}
          >
            <Search className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-sm font-bold text-slate-900">
                Ép buộc SafeSearch ở tầng DNS
              </h2>
              <span
                className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${activeChild.safeSearchEnabled
                  ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                  : 'bg-slate-100 text-slate-600'
                  }`}
              >
                {activeChild.safeSearchEnabled ? 'Đang bật (forcesafesearch)' : 'Đang tắt'}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-1">
              Ánh xạ bản ghi DNS Google/Bing sang tìm kiếm an toàn và chặn điểm cuối DNS-over-HTTPS (DoH) phổ biến.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5 self-start sm:self-center shrink-0">
          <span
            className={`text-xs font-semibold ${activeChild.safeSearchEnabled ? 'text-indigo-700' : 'text-slate-500'
              }`}
          >
            {activeChild.safeSearchEnabled ? 'Đang ép buộc' : 'Tắt'}
          </span>
          <ToggleSwitch
            checked={activeChild.safeSearchEnabled}
            disabled={busyKey === 'safesearch'}
            label="Bật hoặc tắt ép buộc SafeSearch"
            onChange={handleToggleSafeSearch}
          />
        </div>
      </section>

      {/* Section 3: 6 Default Web Categories */}
      <section className="space-y-3">
        <div>
          <h2 className="text-base font-bold text-slate-900">
            6 Nhóm phân loại Web mặc định (DNS Proxy 127.0.0.1:53)
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Gạt công tắc để chặn hoặc mở từng nhóm. Khi chặn, trẻ luôn thấy màn hình giải thích lý do rõ ràng (NT4).
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {activeChild.webCategories.map((cat) => (
            <div
              key={cat.id}
              className={`bg-white border rounded-xl p-4 shadow-sm flex flex-col justify-between gap-3 transition-colors ${cat.blocked ? 'border-rose-200 bg-rose-50/20' : 'border-slate-200'
                }`}
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <h3 className="text-sm font-bold text-slate-900">
                      {cat.name}
                    </h3>
                    <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                      {cat.domainCount} miền
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 mt-1.5 leading-relaxed">
                    {cat.description}
                  </p>
                </div>

                <ToggleSwitch
                  checked={cat.blocked}
                  danger
                  disabled={busyKey === `cat-${cat.id}`}
                  label={`Chặn nhóm ${cat.name}`}
                  onChange={() => handleToggleCategory(cat.id)}
                />
              </div>

              <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs">
                <span className="text-slate-500">
                  Mặc định: <strong>{cat.ageDefault}</strong>
                </span>
                <span
                  className={`font-semibold ${cat.blocked ? 'text-rose-700' : 'text-emerald-700'
                    }`}
                >
                  {cat.blocked ? 'Đang chặn' : 'Đang mở'}
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Section 3b: Custom Domain Allow/Block List (NT2 & NT6) */}
      <section className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
              <Globe className="w-5 h-5 text-indigo-600" />
              Danh sách Website Cho phép / Chặn tùy chỉnh (Tên miền gốc)
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Tuân thủ NT2: chỉ nhập tên miền cấp 2 (VD: <code>olm.vn</code>, <code>tiktok.com</code>), không lưu URL chi tiết hay tham số truy vấn.
            </p>
          </div>
          <div className="flex items-center gap-1.5 text-xs">
            {[
              { key: 'all', label: `Tất cả (${customDomains.length})` },
              { key: 'allow', label: `Cho phép (${customDomains.filter((d) => d.mode === 'allow').length})` },
              { key: 'block', label: `Đang chặn (${customDomains.filter((d) => d.mode === 'block').length})` },
            ].map((pill) => (
              <button
                key={pill.key}
                type="button"
                onClick={() => setDomainFilter(pill.key)}
                className={`px-2.5 py-1 rounded-lg font-medium transition-colors ${
                  domainFilter === pill.key
                    ? 'bg-indigo-600 text-white'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {pill.label}
              </button>
            ))}
          </div>
        </div>

        <form onSubmit={handleAddDomain} className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
          <input
            type="text"
            required
            value={domainInput}
            onChange={(e) => setDomainInput(e.target.value)}
            placeholder="VD: olm.vn hoặc example.com"
            className="md:col-span-4 rounded-xl border border-slate-200 bg-slate-50 focus:bg-white px-3 py-2 text-xs sm:text-sm font-mono focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
          <select
            value={domainMode}
            onChange={(e) => setDomainMode(e.target.value)}
            className="md:col-span-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs sm:text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
          >
            <option value="block">Chặn</option>
            <option value="allow">Cho phép</option>
          </select>
          <input
            type="text"
            maxLength={120}
            value={domainNote}
            onChange={(e) => setDomainNote(e.target.value)}
            placeholder="Ghi chú lý do (không bắt buộc)..."
            className="md:col-span-4 rounded-xl border border-slate-200 bg-slate-50 focus:bg-white px-3 py-2 text-xs sm:text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
          <button
            type="submit"
            disabled={submittingDomain}
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-xs sm:text-sm font-semibold"
          >
            {submittingDomain ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
            Thêm
          </button>
        </form>

        {filteredDomains.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50 py-6 text-center text-xs sm:text-sm text-slate-500">
            Chưa có tên miền nào trong mục lọc này.
          </div>
        ) : (
          <div className="overflow-x-auto border border-slate-200 rounded-xl">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs sm:text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Tên miền gốc</th>
                  <th className="px-4 py-2.5">Ghi chú</th>
                  <th className="px-4 py-2.5 text-right">Trạng thái</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {filteredDomains.map((dom) => (
                  <tr key={dom.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5">
                      <code className="font-mono font-semibold text-slate-800">{dom.domain}</code>
                    </td>
                    <td className="px-4 py-2.5 text-slate-500">
                      <span>{dom.note}</span>
                      {dom.addedAt && (
                        <span className="ml-2 text-[11px] text-slate-400">({dom.addedAt})</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <div className="inline-flex items-center gap-2.5">
                        <span
                          className={`text-xs font-semibold ${
                            dom.mode === 'block' ? 'text-rose-700' : 'text-emerald-700'
                          }`}
                        >
                          {dom.mode === 'block' ? 'Đang chặn' : 'Cho phép'}
                        </span>
                        <ToggleSwitch
                          checked={dom.mode === 'block'}
                          danger
                          disabled={busyKey === `dom-${dom.id}`}
                          label={`Chặn hoặc mở tên miền ${dom.domain}`}
                          onChange={() => handleToggleDomain(dom.id)}
                        />
                        <button
                          type="button"
                          disabled={busyKey === `dom-del-${dom.id}`}
                          onClick={() => handleDeleteDomain(dom)}
                          title={`Xóa ${dom.domain}`}
                          aria-label={`Xóa ${dom.domain}`}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 disabled:opacity-40 transition-colors"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Section 4: NT6 Hard-Locked Safelist */}
      <section className="rounded-xl border-2 border-emerald-300 bg-emerald-50/70 p-5 shadow-sm space-y-4">
        <div className="flex items-start gap-3">
          <div className="w-10 h-10 rounded-xl bg-emerald-600 text-white flex items-center justify-center shrink-0">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-base font-bold text-emerald-950">
                Danh sách miễn chặn vĩnh viễn (Nguyên tắc NT6 — Khóa cứng)
              </h2>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-200 text-emerald-900">
                <Lock className="w-3 h-3" />
                Không thể tắt
              </span>
            </div>
            <p className="text-xs text-emerald-800 mt-1">
              An toàn có ưu tiên tuyệt đối: ngay cả khi phụ huynh khóa máy hoặc hết hạn mức, các cổng trường học và kênh cứu hộ khẩn cấp luôn hoạt động.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {nt6Allowlist.map((item) => (
            <div
              key={item.id}
              className="bg-white/95 border border-emerald-200 rounded-xl p-3 flex items-start justify-between gap-2"
            >
              <div>
                <p className="text-xs font-bold text-slate-900">
                  {item.title}
                </p>
                <p className="text-[11px] font-mono text-emerald-700 mt-1">{item.targets}</p>
              </div>
              <span className="shrink-0 px-2 py-0.5 rounded-md bg-emerald-100 text-emerald-800 text-[10px] font-semibold">
                Luôn mở
              </span>
            </div>
          ))}
        </div>
      </section>

      {/* Add App Modal */}
      {addModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="add-app-modal-title"
        >
          <div className="bg-white border border-slate-200 rounded-2xl shadow-xl w-full max-w-lg overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
              <div>
                <h3 id="add-app-modal-title" className="text-base font-bold text-slate-900">
                  Thêm ứng dụng vào danh sách kiểm soát
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Định danh bằng tên tiến trình và mã băm SHA-256 của tệp thực thi
                </p>
              </div>
              <button
                type="button"
                onClick={() => setAddModalOpen(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleAddApp} className="p-5 space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Tên ứng dụng
                  </label>
                  <input
                    type="text"
                    required
                    minLength={2}
                    maxLength={60}
                    value={appName}
                    onChange={(e) => setAppName(e.target.value)}
                    placeholder="VD: Minecraft Launcher"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Tên tiến trình (.exe)
                  </label>
                  <input
                    type="text"
                    required
                    pattern="[A-Za-z0-9_.\-]+"
                    value={processName}
                    onChange={(e) => setProcessName(e.target.value)}
                    placeholder="minecraft.exe"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="block text-xs font-medium text-slate-700">
                    Mã băm SHA-256 (64 ký tự hex)
                  </label>
                  <button
                    type="button"
                    onClick={handleGenerateSampleHash}
                    className="text-xs font-medium text-indigo-600 hover:underline"
                  >
                    Tạo mã mẫu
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
                  placeholder="Nhập 64 ký tự hex SHA-256..."
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs font-mono focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Nhóm ứng dụng
                  </label>
                  <select
                    value={appGroup}
                    onChange={(e) => setAppGroup(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  >
                    <option value="Học tập">Học tập</option>
                    <option value="Trò chơi">Trò chơi</option>
                    <option value="Giải trí">Giải trí</option>
                    <option value="Khác">Khác</option>
                  </select>
                </div>

                <label className="inline-flex items-center gap-2 text-sm text-slate-700 mt-4 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={appBlocked}
                    onChange={(e) => setAppBlocked(e.target.checked)}
                    className="rounded border-slate-300 text-rose-600 focus:ring-rose-500"
                  />
                  Chặn ngay sau khi thêm
                </label>
              </div>

              {formError && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
                  {formError}
                </div>
              )}

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setAddModalOpen(false)}
                  className="px-4 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-sm font-medium"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={submittingApp}
                  className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold"
                >
                  {submittingApp ? 'Đang thêm...' : 'Lưu ứng dụng'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

