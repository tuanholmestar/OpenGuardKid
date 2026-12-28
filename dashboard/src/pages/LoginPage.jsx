import React, { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  Eye,
  EyeOff,
  Loader2,
  LogIn,
  Sparkles,
} from 'lucide-react';
import PlayfulMascot, { FloatingClouds } from '../components/PlayfulMascot';
import { apiClient, DEMO_CREDENTIALS } from '../services/apiClient';

export default function LoginPage({ notice = '', onGoLanding, onGoRegister, onLoginSuccess }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [useTotp, setUseTotp] = useState(false);
  const [totpCode, setTotpCode] = useState('');
  const [totpPrompt, setTotpPrompt] = useState('');
  const totpInputRef = useRef(null);

  const [loading, setLoading] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (useTotp && totpPrompt) {
      totpInputRef.current?.focus();
    }
  }, [useTotp, totpPrompt]);

  const handleDemoQuickLogin = async () => {
    setError('');
    setDemoLoading(true);
    try {
      const res = await apiClient.login({
        email: DEMO_CREDENTIALS.email,
        password: DEMO_CREDENTIALS.password,
      });
      onLoginSuccess(res);
    } catch (err) {
      setEmail(DEMO_CREDENTIALS.email);
      setPassword(DEMO_CREDENTIALS.password);
      setError(err.message || 'Không thể đăng nhập tài khoản Demo.');
    } finally {
      setDemoLoading(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setTotpPrompt('');
    setLoading(true);
    try {
      const res = await apiClient.login({
        email,
        password,
        totpCode: useTotp ? totpCode : '',
      });
      onLoginSuccess(res);
    } catch (err) {
      const msg = err?.message || 'Đăng nhập không thành công.';
      if (err?.status === 401 && /totp|2 yếu tố|2fa/i.test(msg)) {
        setUseTotp(true);
        setTotpPrompt(
          'Tài khoản đang bật bảo mật 2 bước (2FA). Vui lòng nhập mã 6 số từ ứng dụng xác thực hoặc mã dự phòng XXXX-XXXX.'
        );
        setTimeout(() => totpInputRef.current?.focus(), 0);
      } else {
        setError(msg);
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-kid-sky relative text-[#1E293B] flex flex-col items-center justify-center p-4 sm:p-6 overflow-hidden">
      <FloatingClouds />

      <div className="relative z-10 max-w-sm w-full space-y-4">
        <button
          type="button"
          onClick={onGoLanding}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-2xl bg-white/90 border border-amber-200 text-xs font-extrabold text-slate-700 hover:bg-white transition-colors"
        >
          <ArrowLeft className="w-4 h-4 text-sky-600" />
          <span>Trang chủ</span>
        </button>

        <div className="bg-white border-2 border-amber-200 rounded-3xl shadow-storybook p-6 sm:p-7 space-y-5">
          <div className="text-center space-y-2">
            <div className="flex justify-center">
              <PlayfulMascot mood="happy" size="md" />
            </div>
            <h1 className="text-xl sm:text-2xl font-black text-slate-900">Đăng nhập</h1>
          </div>

          {notice && (
            <div
              role="alert"
              className="rounded-2xl border border-amber-300 bg-amber-50 p-3 text-xs font-bold text-amber-950 flex items-start gap-2"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600" />
              <span>{notice}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5">
            <div>
              <label htmlFor="login-email" className="block text-xs font-extrabold text-slate-700 mb-1">
                Email
              </label>
              <input
                id="login-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="phuhuynh@example.com"
                className="w-full rounded-2xl border-2 border-slate-200 bg-slate-50/70 focus:bg-white px-4 py-2.5 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
              />
            </div>

            <div>
              <div className="flex items-center justify-between mb-1">
                <label htmlFor="login-password" className="block text-xs font-extrabold text-slate-700">
                  Mật khẩu
                </label>
                <button
                  type="button"
                  onClick={() => setUseTotp((prev) => !prev)}
                  className="text-[11px] font-bold text-slate-500 hover:text-sky-700"
                >
                  {useTotp ? 'Ẩn mã 2 bước' : 'Mã 2 bước (2FA)'}
                </button>
              </div>
              <div className="relative">
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={6}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-2xl border-2 border-slate-200 bg-slate-50/70 focus:bg-white pl-4 pr-11 py-2.5 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                  className="absolute right-3.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {useTotp && (
              <div className="space-y-1.5 animate-pop-in">
                <label htmlFor="login-totp" className="block text-xs font-extrabold text-slate-700">
                  Mã xác thực 2 bước (6 số hoặc mã dự phòng)
                </label>
                {totpPrompt && (
                  <p className="rounded-xl bg-amber-50 border border-amber-200 px-3 py-2 text-[11px] font-bold text-amber-950">
                    {totpPrompt}
                  </p>
                )}
                <input
                  id="login-totp"
                  ref={totpInputRef}
                  type="text"
                  maxLength={32}
                  required
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value.replace(/[^A-Za-z0-9-]/g, '').toUpperCase())}
                  placeholder="123456 hoặc ABCD-EFGH"
                  className="w-full rounded-2xl border-2 border-sky-300 px-4 py-2.5 text-sm font-mono font-bold tracking-widest focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
              </div>
            )}

            {error && (
              <div
                role="alert"
                className="rounded-2xl border border-rose-300 bg-rose-50 p-3 text-xs font-bold text-rose-800 flex items-start gap-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={loading || demoLoading}
              className="w-full btn-toy inline-flex items-center justify-center gap-2 py-3 px-4 bg-sky-500 hover:bg-sky-600 border-sky-700 disabled:opacity-60 text-white text-sm"
            >
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <LogIn className="w-4 h-4" />}
              <span>{loading ? 'Đang đăng nhập...' : 'Đăng nhập'}</span>
            </button>
          </form>

          <button
            type="button"
            disabled={loading || demoLoading}
            onClick={handleDemoQuickLogin}
            className="w-full btn-toy inline-flex items-center justify-center gap-2 py-2.5 px-4 bg-amber-100 hover:bg-amber-200 border-amber-300 disabled:opacity-60 text-amber-950 text-xs sm:text-sm"
          >
            {demoLoading ? (
              <Loader2 className="w-4 h-4 animate-spin text-amber-700" />
            ) : (
              <Sparkles className="w-4 h-4 text-amber-600" />
            )}
            <span>Dùng thử tài khoản Demo</span>
          </button>

          <p className="text-center text-xs font-semibold text-slate-600 pt-1">
            Chưa có tài khoản?{' '}
            <button
              type="button"
              onClick={onGoRegister}
              className="font-black text-sky-700 hover:underline"
            >
              Đăng ký ngay
            </button>
          </p>
        </div>
      </div>
    </div>
  );
}
