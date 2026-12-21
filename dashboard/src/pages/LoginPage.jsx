import React, { useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Lock,
  LogIn,
  Shield,
  ShieldCheck,
} from 'lucide-react';
import { apiClient, DEMO_CREDENTIALS } from '../services/apiClient';

export default function LoginPage({ notice = '', onGoLanding, onGoRegister, onLoginSuccess }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [useTotp, setUseTotp] = useState(false);
  const [totpCode, setTotpCode] = useState('');

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const handleFillDemo = () => {
    setEmail(DEMO_CREDENTIALS.email);
    setPassword(DEMO_CREDENTIALS.password);
    setError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await apiClient.login({
        email,
        password,
        totpCode: useTotp ? totpCode : '',
      });
      onLoginSuccess(res);
    } catch (err) {
      setError(err.message || 'Đăng nhập không thành công.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800 flex flex-col justify-between py-6 px-4 sm:px-6">
      {/* Top Bar */}
      <div className="max-w-md w-full mx-auto flex items-center justify-between">
        <button
          type="button"
          onClick={onGoLanding}
          className="inline-flex items-center gap-1.5 text-xs sm:text-sm font-medium text-slate-600 hover:text-indigo-600 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" />
          Quay lại Trang chủ
        </button>

        <button
          type="button"
          onClick={onGoRegister}
          className="text-xs sm:text-sm font-semibold text-indigo-600 hover:underline"
        >
          Đăng ký tài khoản
        </button>
      </div>

      {/* Main Card */}
      <div className="max-w-md w-full mx-auto my-6 bg-white border border-slate-200 rounded-2xl shadow-sm p-6 sm:p-7 space-y-5">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-sm shrink-0">
            <Shield className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-lg sm:text-xl font-bold text-slate-900">
              Đăng nhập Phụ huynh
            </h1>
            <p className="text-xs text-slate-500">
              OpenGuardKid — Phiên làm việc bảo mật HttpOnly (12 giờ)
            </p>
          </div>
        </div>

        {notice && (
          <div
            role="alert"
            className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 flex items-start gap-2"
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600" />
            <span>{notice}</span>
          </div>
        )}

        <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-3.5 text-xs space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold text-indigo-950">
              {apiClient.isMockMode ? 'Tài khoản Demo (Mock Mode)' : 'Tài khoản Demo (Local Server)'}
            </span>
            <button
              type="button"
              onClick={handleFillDemo}
              className="px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white font-semibold transition-colors"
            >
              Điền nhanh
            </button>
          </div>
          <div className="text-indigo-900 font-mono space-y-0.5">
            <div>Email: {DEMO_CREDENTIALS.email}</div>
            <div>Mật khẩu: {DEMO_CREDENTIALS.password}</div>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="login-email" className="block text-xs font-medium text-slate-700 mb-1">
              Email phụ huynh
            </label>
            <input
              id="login-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="phuhuynh@example.com"
              className="w-full rounded-xl border border-slate-200 bg-slate-50 focus:bg-white px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />
          </div>

          <div>
            <label htmlFor="login-password" className="block text-xs font-medium text-slate-700 mb-1">
              Mật khẩu
            </label>
            <div className="relative">
              <input
                id="login-password"
                type={showPassword ? 'text' : 'password'}
                required
                minLength={6}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Nhập mật khẩu của bạn"
                className="w-full rounded-xl border border-slate-200 bg-slate-50 focus:bg-white pl-3.5 pr-10 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          {/* Optional TOTP 2FA (F5) */}
          <div className="space-y-2">
            <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={useTotp}
                onChange={(e) => setUseTotp(e.target.checked)}
                className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
              />
              <KeyRound className="w-3.5 h-3.5 text-slate-500" />
              <span>Nhập mã xác thực 2 yếu tố (TOTP 6 chữ số)</span>
            </label>

            {useTotp && (
              <input
                type="text"
                inputMode="numeric"
                pattern="[0-9]{6}"
                maxLength={6}
                required
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, ''))}
                placeholder="VD: 123456"
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-mono tracking-widest focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            )}
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700 flex items-start gap-2"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold shadow-sm transition-colors"
          >
            {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <LogIn className="w-4 h-4" />}
            <span>{loading ? 'Đang xác thực...' : 'Đăng nhập vào Dashboard'}</span>
          </button>
        </form>

        <div className="pt-3 border-t border-slate-100 space-y-2 text-xs text-slate-500">
          <div className="flex items-center gap-1.5 text-slate-600">
            <Lock className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
            <span>Khóa tạm 15 phút sau 5 lần nhập sai · Chống CSRF</span>
          </div>
          <p className="text-center pt-1">
            Chưa có tài khoản phụ huynh?{' '}
            <button
              type="button"
              onClick={onGoRegister}
              className="font-semibold text-indigo-600 hover:underline"
            >
              Đăng ký ngay
            </button>
          </p>
        </div>
      </div>

      {/* Bottom Legal Note */}
      <div className="max-w-md w-full mx-auto text-center text-[11px] text-slate-500 flex items-center justify-center gap-1.5">
        <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
        <span>Minh bạch với trẻ (NT1–NT6) · Không theo dõi lén</span>
      </div>
    </div>
  );
}

