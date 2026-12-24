import React, { useEffect, useState } from 'react';
import {
  BarChart3,
  Check,
  Clock,
  Copy,
  Eye,
  Globe,
  Home,
  Laptop,
  LogOut,
  Menu,
  Plus,
  Shield,
  Sliders,
  Users,
  X,
} from 'lucide-react';
import { apiClient } from '../services/apiClient';

const NAV_ITEMS = [
  { id: 'overview', label: 'Tổng quan & Khẩn cấp', icon: Home },
  { id: 'children', label: 'Trẻ & Thiết bị', icon: Users },
  { id: 'schedule', label: 'Thời gian & Lịch 7×48', icon: Clock },
  { id: 'filtering', label: 'Ứng dụng & Lọc Web', icon: Sliders },
  { id: 'reports', label: 'Báo cáo & Kiểm toán', icon: BarChart3 },
];

export default function Layout({
  activeTab,
  onSelectTab,
  state,
  authUser,
  activeChild,
  activeDevice,
  onSelectContext,
  onOpenChildView,
  onGoLanding,
  onLogout,
  onStateChange,
  pairingModal,
  onOpenPairingModal,
  onClosePairingModal,
  children,
}) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  // Pairing Modal state
  const [pairChildId, setPairChildId] = useState(activeChild?.id || '');
  const [pairDeviceName, setPairDeviceName] = useState('');
  const [generatedCode, setGeneratedCode] = useState(null);
  const [countdownSec, setCountdownSec] = useState(0);
  const [verifyCodeInput, setVerifyCodeInput] = useState('');
  const [pairingLoading, setPairingLoading] = useState(false);
  const [pairingFeedback, setPairingFeedback] = useState(null);
  const [copiedCode, setCopiedCode] = useState(false);

  const isMockMode = apiClient.isMockMode;

  useEffect(() => {
    if (pairingModal?.open) {
      setPairChildId(pairingModal.childId || activeChild?.id || state.children[0]?.id || '');
      setPairingFeedback(null);
    }
  }, [pairingModal?.open, pairingModal?.childId, activeChild?.id, state.children]);

  useEffect(() => {
    if (!generatedCode || countdownSec <= 0) return undefined;
    const timer = setInterval(() => {
      setCountdownSec((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [generatedCode, countdownSec]);

  const totalDevices = state.children.reduce((sum, c) => sum + c.devices.length, 0);
  const pendingCount = activeChild
    ? activeChild.requests.filter((r) => r.status === 'pending').length
    : 0;

  const formatCountdown = (sec) => {
    if (sec <= 0) return 'Hết hạn';
    const mm = String(Math.floor(sec / 60)).padStart(2, '0');
    const ss = String(sec % 60).padStart(2, '0');
    return `${mm}:${ss}`;
  };

  const handleGenerateCode = async (e) => {
    e.preventDefault();
    if (!pairDeviceName.trim()) return;
    setPairingLoading(true);
    setPairingFeedback(null);
    try {
      const res = await apiClient.generatePairingCode(pairChildId, pairDeviceName.trim());
      setGeneratedCode({ code: res.code, childName: res.childName, deviceName: res.deviceName });
      setCountdownSec(res.expiresInSeconds || 600);
      if (res.state) onStateChange(res.state);
    } catch (err) {
      setPairingFeedback({ type: 'error', text: err.message });
    } finally {
      setPairingLoading(false);
    }
  };

  const handleVerifyCode = async (e) => {
    e.preventDefault();
    setPairingLoading(true);
    setPairingFeedback(null);
    try {
      const res = await apiClient.verifyPairingCode(pairChildId, verifyCodeInput);
      if (res.state) onStateChange(res.state);
      if (res.device) {
        onSelectContext(pairChildId, res.device.id);
      }
      setPairingFeedback({
        type: 'success',
        text: `Đã ghép nối thành công thiết bị ${res.device?.name || ''}!`,
      });
      setVerifyCodeInput('');
    } catch (err) {
      setPairingFeedback({ type: 'error', text: err.message });
    } finally {
      setPairingLoading(false);
    }
  };

  const handleCopyCode = async () => {
    if (!generatedCode) return;
    try {
      await navigator.clipboard?.writeText(generatedCode.code);
      setCopiedCode(true);
      setTimeout(() => setCopiedCode(false), 1500);
    } catch {
      // ignore clipboard errors in restricted environments
    }
  };

  const handleContextSelectChange = (e) => {
    const [cid, did] = e.target.value.split('::');
    onSelectContext(cid, did === 'none' ? null : did);
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800">
      {/* Mobile Sidebar Backdrop */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/50 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}

      {/* Sidebar Navigation */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-64 bg-white border-r border-slate-200 flex flex-col transform transition-transform duration-200 ease-out lg:translate-x-0 ${
          mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="h-16 px-5 border-b border-slate-200 flex items-center justify-between shrink-0">
          <button
            type="button"
            onClick={() => {
              onSelectTab('overview');
              setMobileMenuOpen(false);
            }}
            className="flex items-center gap-2.5 text-left"
          >
            <div className="w-9 h-9 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-sm">
              <Shield className="w-5 h-5" />
            </div>
            <div>
              <span className="block text-sm font-bold tracking-tight text-slate-900">
                OpenGuardKid
              </span>
              <span className="block text-[11px] font-medium text-slate-500">
                Đồng hành minh bạch
              </span>
            </div>
          </button>

          <button
            type="button"
            onClick={() => setMobileMenuOpen(false)}
            className="lg:hidden p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
            aria-label="Đóng menu"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-1.5 overflow-y-auto" aria-label="Điều hướng chính">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  onSelectTab(item.id);
                  setMobileMenuOpen(false);
                }}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm transition-colors ${
                  isActive
                    ? 'bg-indigo-50 text-indigo-700 font-semibold'
                    : 'text-slate-600 font-medium hover:bg-slate-100 hover:text-slate-900'
                }`}
              >
                <Icon className="w-5 h-5 shrink-0" />
                <span className="flex-1 text-left truncate">
                  {item.label}
                </span>
                {item.id === 'overview' && pendingCount > 0 && (
                  <span className="px-2 py-0.5 text-xs font-semibold rounded-full bg-amber-100 text-amber-800">
                    {pendingCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-slate-200 bg-slate-50/70 space-y-3">
          <div className="rounded-xl bg-white border border-slate-200 p-3 text-xs text-slate-600 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 font-semibold text-slate-800">
                <span className="w-2 h-2 rounded-full bg-emerald-500" />
                <span>Cam kết NT1 – NT6</span>
              </div>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                  isMockMode
                    ? 'bg-amber-50 text-amber-800 border-amber-200'
                    : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                }`}
              >
                {isMockMode ? 'Mock Mode' : 'Live Server'}
              </span>
            </div>
            <p className="leading-relaxed">
              Không theo dõi lén, không lưu URL chi tiết hay chụp màn hình. Mọi thay đổi đều minh bạch với trẻ.
            </p>
          </div>
          <div className="flex items-center justify-between text-xs text-slate-500 px-1">
            <div className="min-w-0">
              <span className="block truncate">
                Phụ huynh: <strong className="text-slate-700">{state.parentName}</strong>
              </span>
              {authUser?.email && (
                <span className="block text-[11px] text-slate-400 truncate">{authUser.email}</span>
              )}
            </div>
            <span className="px-1.5 py-0.5 rounded bg-slate-200/70 text-[10px] font-semibold text-slate-700 shrink-0">
              1 : {state.children.length} : {totalDevices}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2 pt-1">
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                onGoLanding();
              }}
              className="inline-flex items-center justify-center gap-1.5 px-2.5 py-2 rounded-xl bg-white border border-slate-200 hover:bg-slate-100 text-slate-700 text-xs font-medium transition-colors"
            >
              <Globe className="w-3.5 h-3.5 text-indigo-600" />
              <span>Trang chủ</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                onLogout();
              }}
              className="inline-flex items-center justify-center gap-1.5 px-2.5 py-2 rounded-xl bg-white border border-rose-200 hover:bg-rose-50 text-rose-700 text-xs font-medium transition-colors"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>Đăng xuất</span>
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="lg:pl-64 min-h-screen flex flex-col">
        {/* Top Header */}
        <header className="sticky top-0 z-30 bg-white/95 backdrop-blur-sm border-b border-slate-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-2 sm:gap-4">
            <div className="flex items-center gap-2 sm:gap-3 min-w-0 flex-1">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(true)}
                className="lg:hidden p-2 -ml-1 rounded-lg text-slate-600 hover:bg-slate-100 shrink-0"
                aria-label="Mở menu điều hướng"
              >
                <Menu className="w-5 h-5" />
              </button>

              {/* Child & Device Context Selector (1 parent : n children : m devices) */}
              <div className="flex items-center gap-2 min-w-0 flex-1 max-w-md">
                <Laptop className="w-4 h-4 text-slate-400 hidden sm:block shrink-0" />
                <select
                  aria-label="Chọn hồ sơ trẻ và thiết bị"
                  value={
                    activeChild
                      ? `${activeChild.id}::${activeDevice?.id || 'none'}`
                      : ''
                  }
                  disabled={state.children.length === 0}
                  onChange={handleContextSelectChange}
                  className="w-full bg-slate-50 hover:bg-slate-100 disabled:opacity-60 border border-slate-200 text-slate-800 text-xs sm:text-sm font-medium rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-500 truncate"
                >
                  {state.children.length === 0 ? (
                    <option value="">Chưa có hồ sơ trẻ</option>
                  ) : (
                    state.children.map((child) =>
                      child.devices.length === 0 ? (
                        <option key={`${child.id}::none`} value={`${child.id}::none`}>
                          {child.name} ({child.age}t) — Chưa ghép thiết bị
                        </option>
                      ) : (
                        child.devices.map((dev) => (
                          <option key={`${child.id}::${dev.id}`} value={`${child.id}::${dev.id}`}>
                            {child.name} ({child.age}t) — {dev.name} {dev.online ? '(Online)' : '(Offline)'}
                          </option>
                        ))
                      )
                    )
                  )}
                </select>
              </div>

              {activeDevice && (
                <span
                  title={`Trạng thái thiết bị ${activeDevice.name} · Policy v${activeDevice.policyVersion}`}
                  className={`hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border shrink-0 ${
                    activeDevice.online
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                      : 'bg-slate-100 text-slate-600 border-slate-200'
                  }`}
                >
                  <span
                    className={`w-2 h-2 rounded-full ${
                      activeDevice.online ? 'bg-emerald-500 animate-pulse' : 'bg-slate-400'
                    }`}
                  />
                  {activeDevice.online ? 'Online' : 'Offline'}
                  <span className="font-mono text-[11px] opacity-80">
                    · v{activeDevice.policyVersion}
                  </span>
                </span>
              )}
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <span
                title={
                  isMockMode
                    ? 'Dashboard đang chạy chế độ giả lập (VITE_USE_MOCK=true)'
                    : 'Dashboard đang kết nối Backend thật OGK-Server (VITE_USE_MOCK=false)'
                }
                className={`hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border shrink-0 ${
                  isMockMode
                    ? 'bg-amber-50 text-amber-800 border-amber-200'
                    : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                }`}
              >
                <span
                  className={`w-2 h-2 rounded-full ${
                    isMockMode ? 'bg-amber-500' : 'bg-emerald-500 animate-pulse'
                  }`}
                />
                {isMockMode ? 'Mock Mode' : 'Live Server'}
              </span>

              <button
                type="button"
                disabled={state.children.length === 0}
                onClick={() => onOpenPairingModal(activeChild?.id)}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs sm:text-sm font-medium bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50 shadow-sm transition-colors"
              >
                <Plus className="w-4 h-4 shrink-0" />
                <span className="hidden sm:inline">Ghép thiết bị mới</span>
                <span className="sm:hidden">Ghép máy</span>
              </button>

              <button
                type="button"
                disabled={!activeChild}
                onClick={onOpenChildView}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs sm:text-sm font-medium bg-white border border-slate-200 text-slate-700 hover:bg-slate-100 disabled:opacity-50 shadow-sm transition-colors"
                title="Chuyển nhanh sang màn hình minh bạch của trẻ"
              >
                <Eye className="w-4 h-4 text-indigo-600 shrink-0" />
                <span className="hidden md:inline">Góc nhìn của con (Child View)</span>
                <span className="md:hidden">Góc nhìn con</span>
              </button>

              <button
                type="button"
                onClick={onGoLanding}
                className="hidden sm:inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs sm:text-sm font-medium bg-white border border-slate-200 text-slate-700 hover:bg-slate-100 shadow-sm transition-colors"
                title="Xem trang chủ giới thiệu hệ thống"
              >
                <Globe className="w-4 h-4 text-slate-600 shrink-0" />
                <span className="hidden xl:inline">Trang chủ</span>
              </button>

              <button
                type="button"
                onClick={onLogout}
                className="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-2 rounded-xl text-xs sm:text-sm font-medium bg-white border border-rose-200 text-rose-700 hover:bg-rose-50 shadow-sm transition-colors"
                title="Đăng xuất tài khoản phụ huynh"
              >
                <LogOut className="w-4 h-4 shrink-0" />
                <span className="hidden lg:inline">Đăng xuất</span>
              </button>
            </div>
          </div>
        </header>

        {/* Main View */}
        <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6">
          {children}
        </main>
      </div>

      {/* Pairing Modal (8-char code with 10-min countdown) */}
      {pairingModal?.open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="pairing-modal-title"
        >
          <div className="bg-white border border-slate-200 rounded-2xl shadow-xl w-full max-w-md overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
              <div>
                <h3 id="pairing-modal-title" className="text-base font-bold text-slate-900">
                  Ghép nối thiết bị mới
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Đồng thuận phụ huynh (Nghị định 13/2023) · Mã 8 ký tự hạn 10 phút
                </p>
              </div>
              <button
                type="button"
                onClick={onClosePairingModal}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
                aria-label="Đóng hộp thoại"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 space-y-5">
              {/* Generate 8-char code */}
              <form onSubmit={handleGenerateCode} className="space-y-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Chọn hồ sơ trẻ
                  </label>
                  <select
                    value={pairChildId}
                    onChange={(e) => setPairChildId(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  >
                    {state.children.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name} ({c.age} tuổi)
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Tên thiết bị mới
                  </label>
                  <input
                    type="text"
                    required
                    minLength={2}
                    maxLength={40}
                    value={pairDeviceName}
                    onChange={(e) => setPairDeviceName(e.target.value)}
                    placeholder="VD: PC-PHONG-HOC"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>

                <button
                  type="submit"
                  disabled={pairingLoading}
                  className="w-full py-2.5 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold transition-colors"
                >
                  {pairingLoading ? 'Đang tạo mã...' : 'Tạo mã ghép 8 ký tự (hạn 10 phút)'}
                </button>
              </form>

              {generatedCode && (
                <div className="rounded-xl border border-indigo-200 bg-indigo-50 p-4 text-sm space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-indigo-900">
                      Mã cho {generatedCode.childName} ({generatedCode.deviceName})
                    </span>
                    <span className="font-mono font-bold text-indigo-700">
                      Còn {formatCountdown(countdownSec)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-2 bg-white border border-indigo-200 rounded-lg px-3 py-2">
                    <code className="text-lg font-mono font-bold tracking-[0.2em] text-slate-900">
                      {generatedCode.code}
                    </code>
                    <button
                      type="button"
                      onClick={handleCopyCode}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium"
                    >
                      {copiedCode ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                      {copiedCode ? 'Đã chép' : 'Sao chép'}
                    </button>
                  </div>
                </div>
              )}

              <div className="relative flex items-center">
                <div className="grow border-t border-slate-200" />
                <span className="shrink mx-3 text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Hoặc nhập mã từ Agent
                </span>
                <div className="grow border-t border-slate-200" />
              </div>

              {/* Verify 8-char code */}
              <form onSubmit={handleVerifyCode} className="flex gap-2">
                <input
                  type="text"
                  required
                  minLength={8}
                  maxLength={8}
                  pattern="[A-Za-z0-9]{8}"
                  value={verifyCodeInput}
                  onChange={(e) => setVerifyCodeInput(e.target.value.toUpperCase())}
                  placeholder="Mã 8 ký tự (VD: OGK7X9A2)"
                  className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-sm font-mono uppercase tracking-wider focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
                <button
                  type="submit"
                  disabled={pairingLoading}
                  className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-900 disabled:opacity-60 text-white text-sm font-medium shrink-0"
                >
                  Xác nhận
                </button>
              </form>

              {pairingFeedback && (
                <div
                  className={`rounded-xl border p-3 text-xs ${
                    pairingFeedback.type === 'success'
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                      : 'border-rose-200 bg-rose-50 text-rose-700'
                  }`}
                >
                  {pairingFeedback.text}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

