import React, { useEffect, useState } from 'react';
import {
  AlertCircle,
  BarChart3,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  Home,
  KeyRound,
  Laptop,
  Loader2,
  LogOut,
  Menu,
  Plus,
  ShieldCheck,
  Sliders,
  Sparkles,
  Users,
  X,
} from 'lucide-react';
import { apiClient } from '../services/apiClient';
import PlayfulMascot, { KidAvatar } from './PlayfulMascot';

const NAV_ITEMS = [
  {
    id: 'overview',
    label: 'Tổng quan',
    icon: Home,
    activeBg: 'bg-sky-100 text-sky-900 border-sky-300',
    iconTone: 'bg-sky-500 text-white',
  },
  {
    id: 'children',
    label: 'Hồ sơ Bé',
    icon: Users,
    activeBg: 'bg-rose-100 text-rose-900 border-rose-300',
    iconTone: 'bg-rose-500 text-white',
  },
  {
    id: 'schedule',
    label: 'Lịch dùng máy',
    icon: Clock,
    activeBg: 'bg-amber-100 text-amber-950 border-amber-300',
    iconTone: 'bg-amber-500 text-white',
  },
  {
    id: 'filtering',
    label: 'Ứng dụng & Web',
    icon: Sliders,
    activeBg: 'bg-emerald-100 text-emerald-950 border-emerald-300',
    iconTone: 'bg-emerald-500 text-white',
  },
  {
    id: 'reports',
    label: 'Báo cáo',
    icon: BarChart3,
    activeBg: 'bg-purple-100 text-purple-950 border-purple-300',
    iconTone: 'bg-purple-500 text-white',
  },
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
  const [showManualVerify, setShowManualVerify] = useState(false);
  const [verifyCodeInput, setVerifyCodeInput] = useState('');
  const [pairingLoading, setPairingLoading] = useState(false);
  const [pairingFeedback, setPairingFeedback] = useState(null);
  const [copiedCode, setCopiedCode] = useState(false);

  // F5 TOTP 2FA Modal state
  const [totpModalOpen, setTotpModalOpen] = useState(false);
  const [totpStatus, setTotpStatus] = useState({
    enabled: Boolean(authUser?.totpEnabled),
    recoveryCodesRemaining: 0,
  });
  const [totpLoading, setTotpLoading] = useState(false);
  const [totpError, setTotpError] = useState('');
  const [totpNotice, setTotpNotice] = useState('');
  const [enrollData, setEnrollData] = useState(null); // { secret, otpauthUri }
  const [totpVerifyCode, setTotpVerifyCode] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState([]);
  const [copiedSecret, setCopiedSecret] = useState(false);
  const [copiedUri, setCopiedUri] = useState(false);
  const [copiedRecovery, setCopiedRecovery] = useState(false);
  const [showDisableForm, setShowDisableForm] = useState(false);
  const [disablePassword, setDisablePassword] = useState('');
  const [disableCode, setDisableCode] = useState('');

  const isMockMode = apiClient.isMockMode;

  const openTotpModal = async () => {
    setTotpModalOpen(true);
    setTotpError('');
    setTotpNotice('');
    setEnrollData(null);
    setTotpVerifyCode('');
    setRecoveryCodes([]);
    setShowDisableForm(false);
    setDisablePassword('');
    setDisableCode('');
    setTotpLoading(true);
    try {
      const statusRes = await apiClient.getTotpStatus();
      setTotpStatus(statusRes);
    } catch (err) {
      setTotpError(err.message || 'Không tải được trạng thái 2FA.');
    } finally {
      setTotpLoading(false);
    }
  };

  const handleStartEnrollTotp = async () => {
    setTotpError('');
    setTotpNotice('');
    setTotpLoading(true);
    try {
      const res = await apiClient.enrollTotp();
      setEnrollData(res);
      setTotpVerifyCode('');
    } catch (err) {
      setTotpError(err.message || 'Không khởi tạo được mã 2FA.');
    } finally {
      setTotpLoading(false);
    }
  };

  const handleVerifyTotp = async (e) => {
    e.preventDefault();
    setTotpError('');
    setTotpNotice('');
    setTotpLoading(true);
    try {
      const res = await apiClient.verifyTotpEnrollment(totpVerifyCode);
      setRecoveryCodes(res.recoveryCodes || []);
      setTotpStatus({
        enabled: Boolean(res.enabled),
        recoveryCodesRemaining: (res.recoveryCodes || []).length,
      });
      setEnrollData(null);
      setTotpVerifyCode('');
      setTotpNotice('Đã kích hoạt bảo mật 2 lớp (TOTP 2FA) thành công!');
    } catch (err) {
      setTotpError(err.message || 'Mã xác thực 6 số không đúng.');
    } finally {
      setTotpLoading(false);
    }
  };

  const handleDisableTotp = async (e) => {
    e.preventDefault();
    setTotpError('');
    setTotpNotice('');
    setTotpLoading(true);
    try {
      await apiClient.disableTotp({ password: disablePassword, code: disableCode });
      setTotpStatus({ enabled: false, recoveryCodesRemaining: 0 });
      setShowDisableForm(false);
      setDisablePassword('');
      setDisableCode('');
      setRecoveryCodes([]);
      setTotpNotice('Đã tắt bảo mật 2 lớp (2FA).');
    } catch (err) {
      setTotpError(err.message || 'Không thể tắt 2FA. Kiểm tra lại mật khẩu và mã xác thực.');
    } finally {
      setTotpLoading(false);
    }
  };

  const handleCopyText = async (text, setter) => {
    try {
      await navigator.clipboard?.writeText(text);
      setter(true);
      setTimeout(() => setter(false), 1500);
    } catch {
      // ignore clipboard errors
    }
  };

  useEffect(() => {
    if (pairingModal?.open) {
      setPairChildId(pairingModal.childId || activeChild?.id || state.children[0]?.id || '');
      setGeneratedCode(null);
      setCountdownSec(0);
      setPairDeviceName('');
      setVerifyCodeInput('');
      setCopiedCode(false);
      setPairingFeedback(null);
      setShowManualVerify(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pairingModal?.open, pairingModal?.childId]);

  useEffect(() => {
    if (!generatedCode || countdownSec <= 0) return undefined;
    const timer = setInterval(() => {
      setCountdownSec((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [generatedCode, countdownSec]);

  const pendingCount = activeChild
    ? activeChild.requests.filter((r) => r.status === 'pending').length
    : 0;

  const policyVersion = (() => {
    if (activeDevice?.policyVersion != null) return activeDevice.policyVersion;
    const metaVer = activeChild?.policyMeta?.version;
    if (metaVer != null) return metaVer;
    const m = String(activeChild?.policyMeta?.policyId || '').match(/-V(\d+)$/i);
    return m ? Number(m[1]) : null;
  })();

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
      if (res.state) {
        onStateChange(res.state, pairChildId, res.device?.id);
      } else if (res.device) {
        onSelectContext(pairChildId, res.device.id);
      }
      setPairingFeedback({
        type: 'success',
        text: `Đã ghép nối thành công máy ${res.device?.name || ''}!`,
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
      // ignore clipboard errors
    }
  };

  const handleContextSelectChange = (e) => {
    const [cid, did] = e.target.value.split('::');
    onSelectContext(cid, did === 'none' ? null : did);
  };

  return (
    <div className="min-h-screen bg-storybook-dots text-[#1E293B]">
      {/* Mobile Sidebar Backdrop */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/40 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}

      {/* Clean Spacious Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-64 bg-white border-r border-amber-200/80 flex flex-col transform transition-transform duration-200 ease-out lg:translate-x-0 ${
          mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="h-16 px-5 border-b border-amber-100 flex items-center justify-between shrink-0">
          <button
            type="button"
            onClick={() => {
              onGoLanding();
              setMobileMenuOpen(false);
            }}
            className="flex items-center gap-2.5 text-left group"
            title="Về trang chủ"
          >
            <PlayfulMascot
              mood="shield"
              size="sm"
              animate={false}
              className="group-hover:scale-105 transition-transform"
            />
            <span className="text-base font-black tracking-tight text-slate-900">
              OpenGuard Kids
            </span>
          </button>

          <button
            type="button"
            onClick={() => setMobileMenuOpen(false)}
            className="lg:hidden p-1.5 rounded-xl text-slate-500 hover:bg-amber-50"
            aria-label="Đóng menu"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <nav className="flex-1 px-3 py-5 space-y-1.5 overflow-y-auto" aria-label="Điều hướng chính">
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
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-2xl text-sm border transition-all ${
                  isActive
                    ? `${item.activeBg} font-extrabold shadow-2xs`
                    : 'border-transparent text-slate-600 font-bold hover:bg-amber-50/60 hover:text-slate-900'
                }`}
              >
                <span
                  className={`w-8 h-8 rounded-xl flex items-center justify-center shrink-0 transition-colors ${
                    isActive ? item.iconTone : 'bg-slate-100 text-slate-500'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                </span>
                <span className="flex-1 text-left truncate">{item.label}</span>
                {item.id === 'overview' && pendingCount > 0 && (
                  <span className="px-2 py-0.5 text-xs font-black rounded-full bg-amber-400 text-slate-950">
                    {pendingCount}
                  </span>
                )}
              </button>
            );
          })}

          {activeChild && (
            <div className="pt-4">
              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  onOpenChildView();
                }}
                className="w-full btn-toy flex items-center justify-center gap-2 px-3.5 py-3 bg-gradient-to-r from-amber-300 to-yellow-300 hover:from-amber-400 hover:to-yellow-400 border-amber-500 text-slate-950 text-sm"
              >
                <Sparkles className="w-4 h-4 text-amber-800 shrink-0" />
                <span>Góc nhìn của Bé</span>
              </button>
            </div>
          )}
        </nav>

        {/* Subtle Sidebar Footer */}
        <div className="p-3.5 border-t border-amber-100 bg-amber-50/30 space-y-2.5">
          <div className="flex items-center justify-between gap-2 px-1">
            <div className="min-w-0">
              <span className="block text-xs font-extrabold text-slate-800 truncate">
                {authUser?.fullName || state.parentName}
              </span>
              {authUser?.email && (
                <span className="block text-[11px] text-slate-400 truncate">{authUser.email}</span>
              )}
            </div>
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                onLogout();
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-white border border-rose-200 hover:bg-rose-50 text-rose-700 text-xs font-bold transition-colors shrink-0"
              title="Đăng xuất"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>Thoát</span>
            </button>
          </div>

          {/* Compact 2FA Security Button */}
          {authUser?.role !== 'child-view' && (
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                openTotpModal();
              }}
              className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-white hover:bg-sky-50 border border-sky-200/90 text-xs font-extrabold text-slate-800 transition-colors"
            >
              <span className="inline-flex items-center gap-1.5">
                <KeyRound className="w-3.5 h-3.5 text-sky-600" />
                <span>🔐 Bảo mật 2FA</span>
              </span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-black ${
                  totpStatus.enabled
                    ? 'bg-emerald-100 text-emerald-800'
                    : 'bg-slate-100 text-slate-500'
                }`}
              >
                {totpStatus.enabled ? 'Đang bật' : 'Tắt'}
              </span>
            </button>
          )}

          {/* Tiny Unobtrusive Mode & Policy Version Pill */}
          <div className="flex items-center justify-between gap-2 px-2.5 py-1 rounded-xl bg-white/80 border border-slate-200/80 text-[11px] font-bold text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  isMockMode ? 'bg-amber-400' : 'bg-emerald-500'
                }`}
              />
              <span>{isMockMode ? 'Chế độ mẫu (Mock)' : 'Live Server'}</span>
            </span>
            {policyVersion != null && <span className="font-mono">v{policyVersion}</span>}
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="lg:pl-64 min-h-screen flex flex-col">
        {/* Clean Minimal Top Bar */}
        <header className="sticky top-0 z-30 bg-white/90 backdrop-blur-md border-b border-amber-200/70">
          <div className="max-w-5xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 min-w-0 flex-1">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(true)}
                className="lg:hidden p-2 -ml-1 rounded-xl border border-amber-200 bg-amber-50 text-slate-800 hover:bg-amber-100 shrink-0"
                aria-label="Mở menu"
              >
                <Menu className="w-5 h-5" />
              </button>

              {/* Compact Child Selector Pill */}
              <div className="inline-flex items-center gap-2 bg-amber-50/70 border border-amber-200 rounded-2xl pl-2 pr-3 py-1.5 min-w-0 max-w-sm">
                {activeChild ? (
                  <KidAvatar name={activeChild.name} size="sm" />
                ) : (
                  <Laptop className="w-4 h-4 text-sky-500 ml-1 shrink-0" />
                )}

                {activeDevice && (
                  <span
                    title={activeDevice.online ? 'Đang trực tuyến' : 'Ngoại tuyến'}
                    className={`w-2.5 h-2.5 rounded-full shrink-0 ${
                      activeDevice.online ? 'bg-emerald-500' : 'bg-slate-400'
                    }`}
                  />
                )}

                <select
                  aria-label="Chọn hồ sơ Bé và máy tính"
                  value={
                    activeChild
                      ? `${activeChild.id}::${activeDevice?.id || 'none'}`
                      : ''
                  }
                  disabled={state.children.length === 0}
                  onChange={handleContextSelectChange}
                  className="bg-transparent text-slate-900 text-xs sm:text-sm font-extrabold focus:outline-none truncate cursor-pointer"
                >
                  {state.children.length === 0 ? (
                    <option value="">Chưa có hồ sơ Bé</option>
                  ) : (
                    state.children.map((child) =>
                      child.devices.length === 0 ? (
                        <option key={`${child.id}::none`} value={`${child.id}::none`}>
                          {child.name} · Chưa ghép máy
                        </option>
                      ) : (
                        child.devices.map((dev) => (
                          <option key={`${child.id}::${dev.id}`} value={`${child.id}::${dev.id}`}>
                            {child.name} · {dev.name}
                          </option>
                        ))
                      )
                    )
                  )}
                </select>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                disabled={state.children.length === 0}
                onClick={() => onOpenPairingModal(activeChild?.id)}
                className="btn-toy inline-flex items-center gap-1.5 px-3.5 py-2 text-xs sm:text-sm bg-sky-500 hover:bg-sky-600 border-sky-700 text-white disabled:opacity-50"
              >
                <Plus className="w-4 h-4 shrink-0" />
                <span>Ghép máy</span>
              </button>

              <button
                type="button"
                disabled={!activeChild}
                onClick={onOpenChildView}
                className="lg:hidden btn-toy inline-flex items-center gap-1.5 px-3 py-2 text-xs bg-amber-300 hover:bg-amber-400 border-amber-500 text-slate-950 disabled:opacity-50"
              >
                <Sparkles className="w-4 h-4 text-amber-800 shrink-0" />
                <span>Góc Bé</span>
              </button>
            </div>
          </div>
        </header>

        {/* Breathable Main Container */}
        <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 py-6 sm:py-8">
          {children}
        </main>
      </div>

      {/* Clean, Simple Pairing Modal */}
      {pairingModal?.open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/45 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="pairing-modal-title"
        >
          <div className="bg-white border-2 border-amber-200 rounded-3xl shadow-2xl w-full max-w-md overflow-hidden animate-pop-in">
            <div className="px-6 py-4 bg-amber-50/60 border-b border-amber-100 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <PlayfulMascot mood="celebrate" size="sm" animate={false} />
                <h3 id="pairing-modal-title" className="text-base sm:text-lg font-black text-slate-900">
                  Ghép máy tính của Bé
                </h3>
              </div>
              <button
                type="button"
                onClick={onClosePairingModal}
                className="p-1.5 rounded-xl text-slate-500 hover:text-slate-800 hover:bg-white"
                aria-label="Đóng"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 space-y-4">
              <form onSubmit={handleGenerateCode} className="space-y-3.5">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-extrabold text-slate-700 mb-1">
                      Hồ sơ Bé
                    </label>
                    <select
                      value={pairChildId}
                      onChange={(e) => {
                        setPairChildId(e.target.value);
                        setGeneratedCode(null);
                        setCountdownSec(0);
                        setCopiedCode(false);
                        setPairingFeedback(null);
                      }}
                      className="w-full rounded-2xl border-2 border-slate-200 bg-amber-50/40 px-3 py-2.5 text-sm font-bold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                    >
                      {state.children.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-extrabold text-slate-700 mb-1">
                      Tên máy tính
                    </label>
                    <input
                      type="text"
                      required
                      minLength={2}
                      maxLength={40}
                      value={pairDeviceName}
                      onChange={(e) => setPairDeviceName(e.target.value)}
                      placeholder="VD: Máy bàn góc học"
                      className="w-full rounded-2xl border-2 border-slate-200 px-3 py-2.5 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-sky-400"
                    />
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={pairingLoading}
                  className="w-full btn-toy py-3 px-4 bg-sky-500 hover:bg-sky-600 border-sky-700 disabled:opacity-60 text-white text-sm"
                >
                  {pairingLoading ? 'Đang tạo mã...' : 'Lấy mã ghép máy'}
                </button>
              </form>

              {generatedCode && (
                <div className="rounded-2xl border-2 border-amber-300 bg-amber-50/70 p-4 space-y-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-extrabold text-slate-800">
                      Nhập mã này trên máy {generatedCode.deviceName}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-amber-200 text-amber-950 font-mono font-black">
                      {formatCountdown(countdownSec)}
                    </span>
                  </div>

                  <div
                    aria-label={`Mã ghép nối ${generatedCode.code}`}
                    className="grid grid-cols-8 gap-1.5"
                  >
                    {String(generatedCode.code)
                      .split('')
                      .map((ch, idx) => (
                        <div
                          key={`${idx}-${ch}`}
                          className="h-11 rounded-xl bg-white border-2 border-b-4 border-sky-300 flex items-center justify-center font-mono text-base sm:text-lg font-black text-slate-900"
                        >
                          {ch}
                        </div>
                      ))}
                  </div>

                  <button
                    type="button"
                    onClick={handleCopyCode}
                    className="w-full btn-toy inline-flex items-center justify-center gap-1.5 py-2 bg-emerald-500 hover:bg-emerald-600 border-emerald-700 text-white text-xs"
                  >
                    {copiedCode ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                    <span>{copiedCode ? 'Đã sao chép mã!' : 'Sao chép mã'}</span>
                  </button>
                </div>
              )}

              {/* Collapsible Manual Verify Input */}
              <div className="pt-1 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowManualVerify((prev) => !prev)}
                  className="inline-flex items-center gap-1 text-xs font-bold text-slate-500 hover:text-slate-800"
                >
                  <span>Nhập mã thủ công (test)</span>
                  {showManualVerify ? (
                    <ChevronUp className="w-3.5 h-3.5" />
                  ) : (
                    <ChevronDown className="w-3.5 h-3.5" />
                  )}
                </button>

                {showManualVerify && (
                  <form onSubmit={handleVerifyCode} className="mt-2.5 flex gap-2">
                    <input
                      type="text"
                      required
                      minLength={8}
                      maxLength={8}
                      pattern="[A-Za-z0-9]{8}"
                      value={verifyCodeInput}
                      onChange={(e) => setVerifyCodeInput(e.target.value.toUpperCase())}
                      placeholder="Mã 8 ký tự"
                      className="flex-1 rounded-2xl border-2 border-slate-200 px-3 py-2 text-xs font-mono font-bold uppercase tracking-widest focus:outline-none focus:ring-2 focus:ring-sky-400"
                    />
                    <button
                      type="submit"
                      disabled={pairingLoading}
                      className="btn-toy px-4 py-2 bg-slate-800 hover:bg-slate-900 border-slate-950 disabled:opacity-60 text-white text-xs shrink-0"
                    >
                      Ghép ngay
                    </button>
                  </form>
                )}
              </div>

              {pairingFeedback && (
                <div
                  className={`rounded-2xl border p-3 text-xs font-bold ${
                    pairingFeedback.type === 'success'
                      ? 'border-emerald-300 bg-emerald-50 text-emerald-900'
                      : 'border-rose-300 bg-rose-50 text-rose-800'
                  }`}
                >
                  {pairingFeedback.text}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Clean TOTP 2FA Security Modal */}
      {totpModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/45 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="totp-modal-title"
        >
          <div className="bg-white border-2 border-sky-200 rounded-3xl shadow-2xl w-full max-w-md overflow-hidden animate-pop-in">
            <div className="px-6 py-4 bg-sky-50/70 border-b border-sky-100 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span className="w-9 h-9 rounded-2xl bg-sky-500 text-white flex items-center justify-center shrink-0">
                  <ShieldCheck className="w-5 h-5" />
                </span>
                <div>
                  <h3 id="totp-modal-title" className="text-base font-black text-slate-900">
                    Bảo mật 2 lớp (TOTP 2FA)
                  </h3>
                  <p className="text-[11px] font-bold text-sky-800">
                    Google Authenticator · Authy · chuẩn RFC 6238
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setTotpModalOpen(false)}
                className="p-1.5 rounded-xl text-slate-500 hover:bg-white"
                aria-label="Đóng"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 space-y-4 max-h-[78vh] overflow-y-auto">
              {totpNotice && (
                <div
                  role="status"
                  className="rounded-2xl border border-emerald-300 bg-emerald-50 p-3 text-xs font-bold text-emerald-950 flex items-center gap-2"
                >
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                  <span>{totpNotice}</span>
                </div>
              )}

              {totpError && (
                <div
                  role="alert"
                  className="rounded-2xl border border-rose-300 bg-rose-50 p-3 text-xs font-bold text-rose-900 flex items-center gap-2"
                >
                  <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
                  <span>{totpError}</span>
                </div>
              )}

              {/* One-Time Recovery Codes Banner (shown right after Verify) */}
              {recoveryCodes.length > 0 && (
                <div className="rounded-2xl border-2 border-amber-300 bg-amber-50/80 p-4 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-black text-amber-950">
                      8 mã dự phòng (chỉ hiển thị 1 lần!)
                    </span>
                    <button
                      type="button"
                      onClick={() => handleCopyText(recoveryCodes.join('\n'), setCopiedRecovery)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-xl bg-white border border-amber-300 text-[11px] font-extrabold text-amber-950 hover:bg-amber-100"
                    >
                      {copiedRecovery ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                      <span>{copiedRecovery ? 'Đã chép' : 'Sao chép tất cả'}</span>
                    </button>
                  </div>
                  <div className="grid grid-cols-2 gap-1.5">
                    {recoveryCodes.map((code) => (
                      <code
                        key={code}
                        className="rounded-xl bg-white border border-amber-200 px-2.5 py-1.5 text-center font-mono text-xs font-black text-slate-900"
                      >
                        {code}
                      </code>
                    ))}
                  </div>
                  <p className="text-[11px] font-bold text-amber-900">
                    Lưu các mã này ở nơi an toàn để đăng nhập nếu bạn mất điện thoại.
                  </p>
                </div>
              )}

              {totpLoading && !enrollData && recoveryCodes.length === 0 ? (
                <div className="py-6 text-center text-xs font-bold text-slate-500 flex items-center justify-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin text-sky-600" />
                  <span>Đang kiểm tra trạng thái 2FA...</span>
                </div>
              ) : totpStatus.enabled ? (
                <div className="space-y-4">
                  <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4 flex items-center justify-between gap-3">
                    <div>
                      <p className="text-sm font-black text-emerald-950">
                        Bảo mật 2 lớp đang bật
                      </p>
                      <p className="text-xs font-bold text-emerald-800 mt-0.5">
                        Còn {totpStatus.recoveryCodesRemaining} mã dự phòng chưa sử dụng.
                      </p>
                    </div>
                    <ShieldCheck className="w-7 h-7 text-emerald-600 shrink-0" />
                  </div>

                  {!showDisableForm ? (
                    <button
                      type="button"
                      onClick={() => {
                        setShowDisableForm(true);
                        setTotpError('');
                      }}
                      className="w-full py-2.5 px-4 rounded-2xl border border-rose-200 bg-rose-50/60 hover:bg-rose-100 text-rose-800 text-xs sm:text-sm font-extrabold transition-colors"
                    >
                      Tắt xác thực 2 bước
                    </button>
                  ) : (
                    <form onSubmit={handleDisableTotp} className="rounded-2xl border-2 border-rose-200 bg-rose-50/40 p-4 space-y-3 animate-pop-in">
                      <p className="text-xs font-extrabold text-rose-900">
                        Xác nhận tắt 2FA (cần mật khẩu hiện tại và mã TOTP hoặc mã dự phòng):
                      </p>
                      <input
                        type="password"
                        required
                        value={disablePassword}
                        onChange={(e) => setDisablePassword(e.target.value)}
                        placeholder="Mật khẩu hiện tại"
                        className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-rose-400"
                      />
                      <input
                        type="text"
                        required
                        maxLength={32}
                        value={disableCode}
                        onChange={(e) => setDisableCode(e.target.value)}
                        placeholder="Mã 6 số hoặc mã dự phòng (XXXX-XXXX)"
                        className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-mono font-bold focus:outline-none focus:ring-2 focus:ring-rose-400"
                      />
                      <div className="flex justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => setShowDisableForm(false)}
                          className="px-3 py-1.5 rounded-xl bg-white border border-slate-200 text-xs font-bold text-slate-600"
                        >
                          Hủy
                        </button>
                        <button
                          type="submit"
                          disabled={totpLoading}
                          className="btn-toy inline-flex items-center gap-1.5 px-4 py-1.5 bg-rose-500 hover:bg-rose-600 border-rose-700 disabled:opacity-60 text-white text-xs"
                        >
                          {totpLoading && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                          <span>Xác nhận tắt</span>
                        </button>
                      </div>
                    </form>
                  )}
                </div>
              ) : enrollData ? (
                <div className="space-y-4">
                  <div className="rounded-2xl border border-sky-200 bg-sky-50/50 p-4 space-y-3">
                    <p className="text-xs font-extrabold text-slate-800">
                      Bước 1: Thêm khóa thiết lập sau vào ứng dụng Authenticator:
                    </p>
                    <div className="space-y-2">
                      <div className="flex items-center gap-2">
                        <code className="flex-1 rounded-xl bg-white border border-sky-200 px-3 py-2 font-mono text-xs font-black text-slate-900 break-all">
                          {enrollData.secret}
                        </code>
                        <button
                          type="button"
                          onClick={() => handleCopyText(enrollData.secret, setCopiedSecret)}
                          className="px-2.5 py-2 rounded-xl bg-white border border-sky-200 text-xs font-extrabold text-sky-800 hover:bg-sky-100 shrink-0"
                        >
                          {copiedSecret ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
                        </button>
                      </div>

                      <div className="flex items-center gap-2">
                        <input
                          type="text"
                          readOnly
                          value={enrollData.otpauthUri}
                          aria-label="Đường dẫn otpauth"
                          className="flex-1 rounded-xl bg-white border border-slate-200 px-3 py-1.5 font-mono text-[11px] text-slate-600"
                        />
                        <button
                          type="button"
                          onClick={() => handleCopyText(enrollData.otpauthUri, setCopiedUri)}
                          className="px-2.5 py-1.5 rounded-xl bg-white border border-slate-200 text-[11px] font-extrabold text-slate-700 hover:bg-slate-50 shrink-0"
                        >
                          {copiedUri ? 'Đã chép URI' : 'Chép URI'}
                        </button>
                      </div>
                    </div>
                  </div>

                  <form onSubmit={handleVerifyTotp} className="space-y-3">
                    <div>
                      <label className="block text-xs font-extrabold text-slate-700 mb-1">
                        Bước 2: Nhập mã 6 chữ số từ ứng dụng xác thực
                      </label>
                      <input
                        type="text"
                        inputMode="numeric"
                        pattern="[0-9]{6}"
                        maxLength={6}
                        required
                        value={totpVerifyCode}
                        onChange={(e) => setTotpVerifyCode(e.target.value.replace(/\D/g, ''))}
                        placeholder="123456"
                        className="w-full rounded-2xl border-2 border-slate-200 px-4 py-2.5 text-sm font-mono font-black tracking-widest focus:outline-none focus:ring-2 focus:ring-sky-400"
                      />
                    </div>
                    <button
                      type="submit"
                      disabled={totpLoading}
                      className="w-full btn-toy inline-flex items-center justify-center gap-2 py-2.5 px-4 bg-emerald-500 hover:bg-emerald-600 border-emerald-700 disabled:opacity-60 text-white text-sm"
                    >
                      {totpLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                      <span>Xác nhận kích hoạt 2FA</span>
                    </button>
                  </form>
                </div>
              ) : (
                <div className="space-y-4">
                  <p className="text-xs sm:text-sm font-semibold text-slate-600">
                    Thêm lớp bảo vệ bằng mã 6 chữ số mỗi khi đăng nhập tài khoản phụ huynh. Bạn sẽ nhận 8 mã dự phòng dùng 1 lần.
                  </p>
                  <button
                    type="button"
                    disabled={totpLoading}
                    onClick={handleStartEnrollTotp}
                    className="w-full btn-toy inline-flex items-center justify-center gap-2 py-3 px-4 bg-sky-500 hover:bg-sky-600 border-sky-700 disabled:opacity-60 text-white text-sm"
                  >
                    {totpLoading ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <KeyRound className="w-4 h-4" />
                    )}
                    <span>Bắt đầu thiết lập 2FA</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
