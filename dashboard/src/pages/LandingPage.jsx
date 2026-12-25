import React, { useState } from 'react';
import {
  AlertCircle,
  ArrowRight,
  Check,
  Clock,
  LogOut,
  MessageCircleHeart,
  ShieldCheck,
  Sparkles,
  UserPlus,
  X,
} from 'lucide-react';
import PlayfulMascot, { FloatingClouds } from '../components/PlayfulMascot';

const FEATURES = [
  {
    icon: Clock,
    tone: 'bg-amber-100 text-amber-700 border-amber-200',
    title: 'Hẹn giờ học & chơi',
    desc: 'Đặt lịch dùng máy nhẹ nhàng, tự động nhắc bé nghỉ mắt đúng giờ.',
  },
  {
    icon: ShieldCheck,
    tone: 'bg-emerald-100 text-emerald-700 border-emerald-200',
    title: 'Chặn web xấu tự động',
    desc: 'Lọc trang web không phù hợp và giữ tìm kiếm luôn an toàn cho trẻ.',
  },
  {
    icon: MessageCircleHeart,
    tone: 'bg-sky-100 text-sky-700 border-sky-200',
    title: 'Bé xin thêm giờ dễ dàng',
    desc: 'Con gửi lời nhắn ngay trên máy, Bố/Mẹ đồng ý chỉ với 1 chạm.',
  },
];

const TRUST_ITEMS = [
  'Không chụp màn hình',
  'Không đọc tin nhắn',
  'Luôn mở trang học tập & 111',
];

export default function LandingPage({
  isAuthenticated,
  parentName,
  onGoLogin,
  onGoRegister,
  onGoDashboard,
  onDemoLogin,
  onLogout,
}) {
  const [demoLoading, setDemoLoading] = useState(false);
  const [demoError, setDemoError] = useState('');

  const handleQuickDemo = async () => {
    setDemoLoading(true);
    setDemoError('');
    try {
      await onDemoLogin();
    } catch (err) {
      setDemoError(
        err?.message ||
          'Không thể mở chế độ dùng thử (Demo) lúc này. Vui lòng đăng nhập hoặc đăng ký tài khoản.'
      );
    } finally {
      setDemoLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-kid-sky relative text-[#1E293B] flex flex-col overflow-x-hidden">
      <FloatingClouds />

      {/* Clean Header */}
      <header className="relative z-20 bg-white/85 backdrop-blur-md border-b border-amber-200/80">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <PlayfulMascot mood="shield" size="sm" animate={false} />
            <span className="text-base sm:text-lg font-black tracking-tight text-slate-900">
              OpenGuard Kids
            </span>
          </div>

          <div className="flex items-center gap-2">
            {isAuthenticated ? (
              <>
                <button
                  type="button"
                  onClick={onGoDashboard}
                  className="btn-toy inline-flex items-center gap-1.5 px-4 py-2 bg-sky-500 hover:bg-sky-600 border-sky-700 text-white text-xs sm:text-sm"
                >
                  <span>Bảng điều khiển{parentName ? ` (${parentName})` : ''}</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={onLogout}
                  className="p-2 rounded-2xl bg-white border-2 border-rose-200 hover:bg-rose-50 text-rose-700 transition-colors"
                  title="Đăng xuất"
                  aria-label="Đăng xuất"
                >
                  <LogOut className="w-4 h-4" />
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  onClick={onGoLogin}
                  className="px-4 py-2 rounded-2xl bg-white hover:bg-amber-50 border-2 border-slate-200 text-slate-800 text-xs sm:text-sm font-extrabold transition-colors"
                >
                  Đăng nhập
                </button>
                <button
                  type="button"
                  onClick={onGoRegister}
                  className="btn-toy px-4 py-2 bg-sky-500 hover:bg-sky-600 border-sky-700 text-white text-xs sm:text-sm"
                >
                  Đăng ký
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Airy Hero + 3 Concise Feature Cards + 1 Compact Trust Strip */}
      <main className="relative z-10 flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 py-10 sm:py-16 flex flex-col justify-center gap-12">
        {/* Hero */}
        <section className="text-center max-w-2xl mx-auto space-y-5">
          <div className="flex justify-center">
            <PlayfulMascot mood="wave" size="xl" />
          </div>

          <h1 className="text-3xl sm:text-5xl font-black text-slate-900 tracking-tight leading-tight">
            Đồng hành cùng bé dùng máy tính{' '}
            <span className="text-sky-600">vui &amp; an toàn</span>
          </h1>

          <p className="text-sm sm:text-base font-semibold text-slate-600 max-w-xl mx-auto">
            Xây dựng thói quen học tập lành mạnh trên Windows bằng sự thấu hiểu, không theo dõi lén.
          </p>

          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            {isAuthenticated ? (
              <button
                type="button"
                onClick={onGoDashboard}
                className="btn-toy inline-flex items-center gap-2 px-7 py-3.5 bg-sky-500 hover:bg-sky-600 border-sky-700 text-white text-base shadow-sm"
              >
                <span>Mở bảng điều khiển</span>
                <ArrowRight className="w-5 h-5" />
              </button>
            ) : (
              <>
                <button
                  type="button"
                  disabled={demoLoading}
                  onClick={handleQuickDemo}
                  className="btn-toy inline-flex items-center gap-2 px-6 py-3.5 bg-amber-400 hover:bg-amber-500 border-amber-600 text-slate-950 text-sm sm:text-base shadow-sm"
                >
                  <Sparkles className="w-5 h-5 text-amber-900" />
                  <span>{demoLoading ? 'Đang mở...' : 'Dùng thử ngay (Demo)'}</span>
                </button>

                <button
                  type="button"
                  onClick={onGoRegister}
                  className="btn-toy inline-flex items-center gap-2 px-6 py-3.5 bg-sky-500 hover:bg-sky-600 border-sky-700 text-white text-sm sm:text-base shadow-sm"
                >
                  <UserPlus className="w-5 h-5" />
                  <span>Tạo tài khoản miễn phí</span>
                </button>
              </>
            )}
          </div>

          {demoError && (
            <div
              role="alert"
              className="max-w-md mx-auto rounded-2xl border-2 border-rose-300 bg-rose-50 px-4 py-3 text-xs sm:text-sm font-bold text-rose-900 flex items-center justify-between gap-2 text-left"
            >
              <div className="flex items-center gap-2">
                <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
                <span>{demoError}</span>
              </div>
              <button
                type="button"
                onClick={() => setDemoError('')}
                className="opacity-60 hover:opacity-100 shrink-0"
                aria-label="Đóng thông báo lỗi"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}
        </section>

        {/* 3 Concise Visual Feature Cards */}
        <section className="grid grid-cols-1 md:grid-cols-3 gap-4 sm:gap-5">
          {FEATURES.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.title}
                className="bg-white/95 border-2 border-amber-100 rounded-3xl p-6 shadow-storybook space-y-3 text-center sm:text-left"
              >
                <div
                  className={`w-12 h-12 rounded-2xl border flex items-center justify-center mx-auto sm:mx-0 ${item.tone}`}
                >
                  <Icon className="w-6 h-6" />
                </div>
                <h2 className="text-base sm:text-lg font-black text-slate-900">{item.title}</h2>
                <p className="text-xs sm:text-sm font-semibold text-slate-600 leading-relaxed">
                  {item.desc}
                </p>
              </div>
            );
          })}
        </section>

        {/* Single Compact Friendly Trust Strip */}
        <section className="bg-white/90 border-2 border-emerald-200 rounded-3xl px-5 py-3.5 shadow-xs flex flex-wrap items-center justify-center gap-x-6 gap-y-2 text-xs sm:text-sm font-extrabold text-emerald-900">
          {TRUST_ITEMS.map((text) => (
            <span key={text} className="inline-flex items-center gap-1.5">
              <Check className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>{text}</span>
            </span>
          ))}
        </section>
      </main>

      {/* Minimal Footer */}
      <footer className="relative z-10 py-5 text-center text-xs font-bold text-slate-500">
        OpenGuard Kids · Tổng đài bảo vệ trẻ em 111 luôn mở 24/7
      </footer>
    </div>
  );
}
