import React, { useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  Check,
  Eye,
  EyeOff,
  Loader2,
  Shield,
  ShieldCheck,
  UserPlus,
} from 'lucide-react';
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

  const hasMinLength = password.length >= 10;
  const hasLetter = /[a-zA-Z]/.test(password);
  const hasDigitOrSpecial = /[0-9!@#$%^&*()_+\-=[\]{};':"\\|,.<>/?]/.test(password);
  const passwordsMatch = password.length > 0 && password === confirmPassword;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    if (!hasMinLength) {
      setError('Theo yêu cầu bảo mật F5, mật khẩu phụ huynh phải có tối thiểu 10 ký tự.');
      return;
    }
    if (!passwordsMatch) {
      setError('Mật khẩu xác nhận không khớp.');
      return;
    }
    if (!consentAccepted) {
      setError('Vui lòng xác nhận đồng thuận phụ huynh (Nghị định 13/2023) và cam kết minh bạch NT1–NT6.');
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
    <div className="min-h-screen bg-slate-50 text-slate-800 flex flex-col justify-between py-6 px-4 sm:px-6">
      {/* Top Bar */}
      <div className="max-w-lg w-full mx-auto flex items-center justify-between">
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
          onClick={onGoLogin}
          className="text-xs sm:text-sm font-semibold text-indigo-600 hover:underline"
        >
          Đã có tài khoản? Đăng nhập
        </button>
      </div>

      {/* Main Card */}
      <div className="max-w-lg w-full mx-auto my-6 bg-white border border-slate-200 rounded-2xl shadow-sm p-6 sm:p-7 space-y-5">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-sm shrink-0">
            <Shield className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-lg sm:text-xl font-bold text-slate-900">
              Đăng ký tài khoản Phụ huynh
            </h1>
            <p className="text-xs text-slate-500">
              Khởi tạo không gian gia đình (1 phụ huynh : n trẻ : m thiết bị)
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div>
              <label htmlFor="reg-fullname" className="block text-xs font-medium text-slate-700 mb-1">
                Họ và tên phụ huynh
              </label>
              <input
                id="reg-fullname"
                type="text"
                required
                minLength={2}
                maxLength={60}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="VD: Trần Minh Tâm"
                className="w-full rounded-xl border border-slate-200 bg-slate-50 focus:bg-white px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>

            <div>
              <label htmlFor="reg-email" className="block text-xs font-medium text-slate-700 mb-1">
                Email phụ huynh
              </label>
              <input
                id="reg-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="phuhuynh@example.com"
                className="w-full rounded-xl border border-slate-200 bg-slate-50 focus:bg-white px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>
          </div>

          <div>
            <label htmlFor="reg-password" className="block text-xs font-medium text-slate-700 mb-1">
              Mật khẩu (tối thiểu 10 ký tự theo F5)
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
                placeholder="Nhập ít nhất 10 ký tự..."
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

            {/* Password Strength Checklist */}
            <div className="mt-2 grid grid-cols-1 sm:grid-cols-3 gap-1.5 text-[11px]">
              <span
                className={`inline-flex items-center gap-1 ${
                  hasMinLength ? 'text-emerald-700 font-medium' : 'text-slate-400'
                }`}
              >
                <Check className="w-3.5 h-3.5 shrink-0" />
                Tối thiểu 10 ký tự
              </span>
              <span
                className={`inline-flex items-center gap-1 ${
                  hasLetter ? 'text-emerald-700 font-medium' : 'text-slate-400'
                }`}
              >
                <Check className="w-3.5 h-3.5 shrink-0" />
                Có chữ cái
              </span>
              <span
                className={`inline-flex items-center gap-1 ${
                  hasDigitOrSpecial ? 'text-emerald-700 font-medium' : 'text-slate-400'
                }`}
              >
                <Check className="w-3.5 h-3.5 shrink-0" />
                Có số / ký tự đặc biệt
              </span>
            </div>
          </div>

          <div>
            <label htmlFor="reg-confirm" className="block text-xs font-medium text-slate-700 mb-1">
              Xác nhận mật khẩu
            </label>
            <input
              id="reg-confirm"
              type={showPassword ? 'text' : 'password'}
              required
              minLength={10}
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Nhập lại mật khẩu..."
              className="w-full rounded-xl border border-slate-200 bg-slate-50 focus:bg-white px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />
          </div>

          {/* Consent & Anti-Stalkerware Commitment */}
          <label className="flex items-start gap-2.5 rounded-xl bg-slate-50 border border-slate-200 p-3.5 text-xs text-slate-600 cursor-pointer">
            <input
              type="checkbox"
              checked={consentAccepted}
              onChange={(e) => setConsentAccepted(e.target.checked)}
              className="mt-0.5 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            <span className="leading-relaxed">
              Tôi xác nhận là cha/mẹ hoặc người giám hộ hợp pháp theo{' '}
              <strong className="text-slate-800">Nghị định 13/2023/NĐ-CP</strong>, đồng ý sử dụng
              OpenGuardKid đúng mục đích đồng hành cùng trẻ (NT1–NT6) và không dùng để theo dõi người lớn.
            </span>
          </label>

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
            {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <UserPlus className="w-4 h-4" />}
            <span>{loading ? 'Đang tạo tài khoản...' : 'Tạo tài khoản Phụ huynh'}</span>
          </button>
        </form>

        <div className="pt-3 border-t border-slate-100 text-center text-xs text-slate-500">
          Đã có tài khoản?{' '}
          <button
            type="button"
            onClick={onGoLogin}
            className="font-semibold text-indigo-600 hover:underline"
          >
            Đăng nhập ngay
          </button>
        </div>
      </div>

      {/* Bottom Legal Note */}
      <div className="max-w-lg w-full mx-auto text-center text-[11px] text-slate-500 flex items-center justify-center gap-1.5">
        <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
        <span>Mật khẩu được băm bằng Argon2id/scrypt · Lưu trữ tối đa 90 ngày</span>
      </div>
    </div>
  );
}

