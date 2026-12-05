import React, { useState } from 'react';
import {
  ArrowRight,
  BarChart3,
  Clock,
  Eye,
  Lock,
  LogIn,
  LogOut,
  Shield,
  ShieldCheck,
  Sliders,
  UserPlus,
} from 'lucide-react';
import { apiClient } from '../services/apiClient';

const PRINCIPLES = [
  {
    code: 'NT1',
    title: 'Trẻ biết mình đang được hỗ trợ',
    desc: 'Biểu tượng khay hệ thống luôn hiển thị rõ ràng, kèm màn hình giải thích bằng ngôn ngữ dễ hiểu cho học sinh.',
  },
  {
    code: 'NT2',
    title: 'Tối thiểu dữ liệu cá nhân',
    desc: 'Chỉ ghi nhận tên ứng dụng, tên miền cấp 2, thời lượng và dấu thời gian. Không lưu URL đầy đủ, gõ phím hay chụp màn hình.',
  },
  {
    code: 'NT3',
    title: 'Trẻ luôn có tiếng nói',
    desc: 'Trẻ có nút Xin thêm giờ hoặc Báo chặn nhầm để trao đổi trực tiếp với cha mẹ, mọi yêu cầu đều được phản hồi.',
  },
  {
    code: 'NT4',
    title: 'Mọi hành động phải giải thích được',
    desc: 'Khi chặn ứng dụng hoặc trang web, màn hình luôn nêu rõ lý do và ai đặt ra quy tắc, không giả vờ lỗi mạng.',
  },
  {
    code: 'NT5',
    title: 'Minh bạch hai chiều',
    desc: 'Trẻ xem được cùng bộ báo cáo sử dụng và nhật ký thay đổi luật của phụ huynh (Ai sửa, lúc nào, giá trị cũ và mới).',
  },
  {
    code: 'NT6',
    title: 'An toàn có ưu tiên tuyệt đối',
    desc: 'Luôn miễn chặn vĩnh viễn cổng trường học, Tổng đài bảo vệ trẻ em 111 và các dịch vụ cứu hộ khẩn cấp 113/114/115.',
  },
];

const PILLARS = [
  {
    icon: Clock,
    title: 'Thời gian & Ma trận 7×48',
    desc: 'Đặt hạn mức ngày thường/cuối tuần, ngân sách theo nhóm ứng dụng và khung giờ 30 phút trực quan.',
  },
  {
    icon: Shield,
    title: 'Điều khiển khẩn dưới 5 giây',
    desc: 'Khóa máy kèm lời nhắn, thưởng +15 phút hoặc bật chế độ tạm nghỉ 2 giờ qua kênh WebSocket.',
  },
  {
    icon: Sliders,
    title: 'Kiểm soát SHA-256 & DNS Proxy',
    desc: 'Nhận diện ứng dụng theo mã băm chống đổi tên tệp và lọc 6 nhóm web qua DNS cục bộ 127.0.0.1:53.',
  },
  {
    icon: BarChart3,
    title: 'Báo cáo & Audit Log minh bạch',
    desc: 'Biểu đồ 7 ngày, Top 10 tên miền cấp 2, xuất CSV/PDF và nút xóa toàn bộ dữ liệu trên Server lẫn Agent.',
  },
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

  const handleQuickDemo = async () => {
    setDemoLoading(true);
    try {
      await onDemoLogin();
    } finally {
      setDemoLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800 flex flex-col">
      {/* Top Navigation */}
      <header className="sticky top-0 z-30 bg-white/95 backdrop-blur-sm border-b border-slate-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-sm">
              <Shield className="w-5 h-5" />
            </div>
            <div>
              <span className="block text-sm font-bold tracking-tight text-slate-900">
                OpenGuardKid
              </span>
              <span className="block text-[11px] font-medium text-slate-500">
                Đồng hành minh bạch cùng con
              </span>
            </div>
          </div>

          <nav className="hidden md:flex items-center gap-6 text-sm font-medium text-slate-600">
            <a href="#features" className="hover:text-indigo-600 transition-colors">
              Tính năng chính
            </a>
            <a href="#principles" className="hover:text-indigo-600 transition-colors">
              6 Nguyên tắc NT1–NT6
            </a>
            <a href="#security" className="hover:text-indigo-600 transition-colors">
              Bảo mật &amp; Quyền riêng tư
            </a>
          </nav>

          <div className="flex items-center gap-2 shrink-0">
            {isAuthenticated ? (
              <>
                <button
                  type="button"
                  onClick={onGoDashboard}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs sm:text-sm font-semibold shadow-sm transition-colors"
                >
                  <span>Vào Dashboard ({parentName})</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={onLogout}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white border border-slate-200 hover:bg-slate-100 text-slate-700 text-xs sm:text-sm font-medium transition-colors"
                >
                  <LogOut className="w-4 h-4 text-rose-600" />
                  <span className="hidden sm:inline">Đăng xuất</span>
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  onClick={onGoLogin}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-slate-200 hover:bg-slate-100 text-slate-700 text-xs sm:text-sm font-medium transition-colors"
                >
                  <LogIn className="w-4 h-4 text-indigo-600" />
                  <span>Đăng nhập</span>
                </button>
                <button
                  type="button"
                  onClick={onGoRegister}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs sm:text-sm font-semibold shadow-sm transition-colors"
                >
                  <UserPlus className="w-4 h-4" />
                  <span>Đăng ký</span>
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1">
        {/* Hero Section */}
        <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10 sm:py-16">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 items-center">
            <div className="lg:col-span-7 space-y-5">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-xs font-semibold text-emerald-800">
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
                <span>Công cụ đồng hành · Không phải phần mềm theo dõi lén</span>
              </div>

              <h1 className="text-3xl sm:text-4xl lg:text-5xl font-bold text-slate-900 tracking-tight leading-tight">
                Quản lý máy tính cho trẻ em{' '}
                <span className="text-indigo-600">an toàn và minh bạch</span>
              </h1>

              <p className="text-sm sm:text-base text-slate-600 leading-relaxed max-w-2xl">
                OpenGuardKid giúp cha mẹ cân bằng thời gian học tập và giải trí của trẻ trên Windows 10/11
                thông qua hạn mức thông minh, kiểm soát ứng dụng theo mã băm SHA-256 và lọc tên miền an toàn —
                luôn tôn trọng quyền riêng tư của trẻ theo 6 nguyên tắc NT1–NT6.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                {isAuthenticated ? (
                  <button
                    type="button"
                    onClick={onGoDashboard}
                    className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold shadow-sm transition-colors"
                  >
                    <span>Mở Bảng điều khiển Phụ huynh</span>
                    <ArrowRight className="w-4 h-4" />
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={onGoRegister}
                      className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold shadow-sm transition-colors"
                    >
                      <UserPlus className="w-4 h-4" />
                      <span>Đăng ký tài khoản Phụ huynh</span>
                    </button>

                    <button
                      type="button"
                      onClick={onGoLogin}
                      className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-white border border-slate-200 hover:bg-slate-100 text-slate-800 text-sm font-semibold shadow-sm transition-colors"
                    >
                      <LogIn className="w-4 h-4 text-indigo-600" />
                      <span>Đăng nhập</span>
                    </button>

                    {apiClient.isMockMode && (
                      <button
                        type="button"
                        disabled={demoLoading}
                        onClick={handleQuickDemo}
                        className="inline-flex items-center gap-2 px-4 py-3 rounded-xl bg-emerald-50 border border-emerald-200 hover:bg-emerald-100 text-emerald-800 text-sm font-semibold transition-colors"
                      >
                        <Eye className="w-4 h-4" />
                        <span>{demoLoading ? 'Đang vào Demo...' : 'Dùng thử nhanh (Demo)'}</span>
                      </button>
                    )}
                  </>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-4 pt-2 text-xs text-slate-500">
                <span>Mô hình 1 phụ huynh : n trẻ : m thiết bị</span>
                <span>·</span>
                <span>Tuân thủ Nghị định 13/2023/NĐ-CP</span>
                <span>·</span>
                <span>Chạy Offline 100% LAN/VPS</span>
              </div>
            </div>

            {/* Right Summary Card */}
            <div id="features" className="lg:col-span-5">
              <div className="bg-white border border-slate-200 rounded-2xl shadow-sm p-5 sm:p-6 space-y-4">
                <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                  <div>
                    <h2 className="text-sm font-bold text-slate-900">
                      4 Phân hệ trong Web Dashboard
                    </h2>
                    <p className="text-xs text-slate-500">
                      Tương thích Desktop (1440px) &amp; Mobile (393px)
                    </p>
                  </div>
                  <span className="px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 text-xs font-semibold">
                    Phiên bản 1.4
                  </span>
                </div>

                <div className="space-y-3">
                  {PILLARS.map((item) => {
                    const Icon = item.icon;
                    return (
                      <div
                        key={item.title}
                        className="flex items-start gap-3 rounded-xl bg-slate-50 border border-slate-100 p-3"
                      >
                        <div className="w-9 h-9 rounded-lg bg-white border border-slate-200 text-indigo-600 flex items-center justify-center shrink-0">
                          <Icon className="w-4 h-4" />
                        </div>
                        <div>
                          <h3 className="text-xs sm:text-sm font-bold text-slate-900">
                            {item.title}
                          </h3>
                          <p className="text-xs text-slate-600 mt-0.5 leading-relaxed">
                            {item.desc}
                          </p>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 6 Mandatory Principles Section */}
        <section id="principles" className="bg-white border-y border-slate-200 py-12">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-6">
            <div className="max-w-2xl">
              <h2 className="text-xl sm:text-2xl font-bold text-slate-900">
                6 Nguyên tắc thiết kế bắt buộc: Minh bạch với trẻ
              </h2>
              <p className="text-sm text-slate-500 mt-1">
                Mọi thành phần từ Agent trên Windows tới Dashboard phụ huynh đều phải tuân thủ tuyệt đối.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {PRINCIPLES.map((p) => (
                <div
                  key={p.code}
                  className="bg-slate-50 border border-slate-200 rounded-xl p-4 space-y-2"
                >
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded-md bg-indigo-600 text-white text-xs font-bold">
                      {p.code}
                    </span>
                    <h3 className="text-sm font-bold text-slate-900">{p.title}</h3>
                  </div>
                  <p className="text-xs sm:text-sm text-slate-600 leading-relaxed">{p.desc}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Security & Data Minimization Section (F5) */}
        <section id="security" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
          <div className="bg-white border border-slate-200 rounded-2xl shadow-sm p-6 grid grid-cols-1 lg:grid-cols-2 gap-6 items-center">
            <div className="space-y-3">
              <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-700 bg-indigo-50 px-2.5 py-1 rounded-lg">
                <Lock className="w-3.5 h-3.5" />
                Kiến trúc Bảo mật F5
              </div>
              <h2 className="text-xl font-bold text-slate-900">
                Bảo vệ dữ liệu trẻ em ngay từ tầng xác thực
              </h2>
              <p className="text-sm text-slate-600 leading-relaxed">
                Hệ thống áp dụng băm mật khẩu Argon2id/scrypt, khóa tạm sau 5 lần đăng nhập sai,
                cookie phiên HttpOnly/SameSite=Lax (hạn 12 giờ), bảo vệ CSRF cho mọi thao tác ghi và
                kiểm tra quyền sở hữu chống IDOR ở tầng truy vấn.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div className="rounded-xl bg-emerald-50/70 border border-emerald-200 p-3.5 space-y-1">
                <p className="font-bold text-emerald-950">Dữ liệu được phép lưu (NT2)</p>
                <p className="text-emerald-800">
                  Tên ứng dụng, tên miền cấp 2, thời lượng sử dụng, dấu thời gian (tự xóa sau 90 ngày).
                </p>
              </div>
              <div className="rounded-xl bg-rose-50/70 border border-rose-200 p-3.5 space-y-1">
                <p className="font-bold text-rose-950">Danh mục cấm thu thập</p>
                <p className="text-rose-800">
                  Không đọc tin nhắn/email, không keylogger, không chụp màn hình, không chạy ẩn kiểu mã độc.
                </p>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="bg-white border-t border-slate-200 py-6">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-slate-500">
          <p>
            OpenGuardKid — Công cụ đồng hành cùng trẻ sử dụng máy tính · Tổng đài bảo vệ trẻ em:{' '}
            <strong className="text-slate-700">111</strong>
          </p>
          <div className="flex items-center gap-4">
            <button type="button" onClick={onGoLogin} className="hover:text-indigo-600 font-medium">
              Đăng nhập
            </button>
            <button type="button" onClick={onGoRegister} className="hover:text-indigo-600 font-medium">
              Đăng ký
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
}

