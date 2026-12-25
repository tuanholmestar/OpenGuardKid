import React, { useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  Eye,
  EyeOff,
  Loader2,
  UserPlus,
} from 'lucide-react';
import PlayfulMascot, { FloatingClouds } from '../components/PlayfulMascot';
import { apiClient } from '../services/apiClient';

export default function RegisterPage({ onGoLanding, onGoLogin, onRegisterSuccess }) {
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [consentAccepted, setConsentAccepted] = useState(false);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    if (password.length < 10) {
      setError('Mật khẩu cần có ít nhất 10 ký tự.');
      return;
    }
    if (password !== confirmPassword) {
      setError('Mật khẩu nhập lại không khớp.');
      return;
    }
    if (!consentAccepted) {
      setError('Vui lòng tích chọn xác nhận đồng thuận phụ huynh.');
      return;
    }

    setLoading(true);
    try {
      const res = await apiClient.register({
        fullName,
        email,
        password,
        confirmPassword,
        consentAccepted,
      });
      onRegisterSuccess(res);
    } catch (err) {
      setError(err.message || 'Không thể tạo tài khoản.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-kid-sky relative text-[#1E293B] flex flex-col items-center justify-center p-4 sm:p-6 overflow-hidden">
      <FloatingClouds />

      <div className="relative z-10 max-w-md w-full space-y-4">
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
              <PlayfulMascot mood="celebrate" size="md" />
            </div>
            <h1 className="text-xl sm:text-2xl font-black text-slate-900">Tạo tài khoản</h1>
          </div>

          <form onSubmit={handleSubmit} className="space-y-3.5">
            <div>
              <label htmlFor="reg-fullname" className="block text-xs font-extrabold text-slate-700 mb-1">
                Họ và tên Bố/Mẹ
              </label>
              <input
                id="reg-fullname"
                type="text"
                required
                minLength={2}
                maxLength={60}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Trần Minh Tâm"
                className="w-full rounded-2xl border-2 border-slate-200 bg-slate-50/70 focus:bg-white px-4 py-2.5 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
              />
            </div>

            <div>
              <label htmlFor="reg-email" className="block text-xs font-extrabold text-slate-700 mb-1">
                Email
              </label>
              <input
                id="reg-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="phuhuynh@example.com"
                className="w-full rounded-2xl border-2 border-slate-200 bg-slate-50/70 focus:bg-white px-4 py-2.5 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="reg-password" className="block text-xs font-extrabold text-slate-700 mb-1">
                  Mật khẩu (từ 10 ký tự)
                </label>
                <div className="relative">
                  <input
                    id="reg-password"
                    type={showPassword ? 'text' : 'password'}
                    required
                    minLength={10}
                    autoComplete="new-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Ít nhất 10 ký tự"
                    className="w-full rounded-2xl border-2 border-slate-200 bg-slate-50/70 focus:bg-white pl-4 pr-10 py-2.5 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <div>
                <label htmlFor="reg-confirm" className="block text-xs font-extrabold text-slate-700 mb-1">
                  Nhập lại mật khẩu
                </label>
                <input
                  id="reg-confirm"
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={10}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Xác nhận mật khẩu"
                  className="w-full rounded-2xl border-2 border-slate-200 bg-slate-50/70 focus:bg-white px-4 py-2.5 text-sm font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-400"
                />
              </div>
            </div>

            <label className="flex items-start gap-2.5 rounded-2xl bg-emerald-50/60 border border-emerald-200 p-3 text-xs font-semibold text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={consentAccepted}
                onChange={(e) => setConsentAccepted(e.target.checked)}
                className="mt-0.5 rounded border-emerald-400 text-emerald-600 focus:ring-emerald-500"
              />
              <span>
                Tôi là cha/mẹ hoặc người giám hộ hợp pháp và đồng ý đồng hành minh bạch cùng con.
              </span>
            </label>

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
              disabled={loading}
              className="w-full btn-toy inline-flex items-center justify-center gap-2 py-3 px-4 bg-sky-500 hover:bg-sky-600 border-sky-700 disabled:opacity-60 text-white text-sm"
            >
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <UserPlus className="w-4 h-4" />}
              <span>{loading ? 'Đang tạo tài khoản...' : 'Tạo tài khoản'}</span>
            </button>
          </form>

          <p className="text-center text-xs font-semibold text-slate-600 pt-1">
            Đã có tài khoản?{' '}
            <button
              type="button"
              onClick={onGoLogin}
              className="font-black text-sky-700 hover:underline"
            >
              Đăng nhập
            </button>
          </p>
        </div>
      </div>
    </div>
  );
}
