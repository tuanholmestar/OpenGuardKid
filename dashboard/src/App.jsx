import React, { useEffect, useState } from 'react';
import { Loader2, UserPlus } from 'lucide-react';
import ChildView from './components/ChildView';
import Layout from './components/Layout';
import ChildrenAndDevices from './pages/ChildrenAndDevices';
import Filtering from './pages/Filtering';
import LandingPage from './pages/LandingPage';
import LoginPage from './pages/LoginPage';
import Overview from './pages/Overview';
import RegisterPage from './pages/RegisterPage';
import ReportsAndAudit from './pages/ReportsAndAudit';
import Schedule from './pages/Schedule';
import { apiClient, DEMO_CREDENTIALS } from './services/apiClient';

export default function App() {
  const [authSession, setAuthSession] = useState(null);
  const [authView, setAuthView] = useState('landing'); // 'landing' | 'login' | 'register' | 'dashboard'
  const [loginNotice, setLoginNotice] = useState('');
  const [state, setState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [activeTab, setActiveTab] = useState('overview');
  const [isChildView, setIsChildView] = useState(false);
  const [activeChildId, setActiveChildId] = useState(null);
  const [activeDeviceId, setActiveDeviceId] = useState(null);
  const [pairingModal, setPairingModal] = useState({ open: false, childId: null });

  const applyDashboardState = (data) => {
    setState(data);
    if (data?.children?.length > 0) {
      const firstChild = data.children[0];
      const nextChild =
        data.children.find((c) => c.id === activeChildId) || firstChild;
      setActiveChildId(nextChild.id);
      setActiveDeviceId((prev) =>
        nextChild.devices.some((d) => d.id === prev)
          ? prev
          : nextChild.devices[0]?.id || null
      );
    } else {
      setActiveChildId(null);
      setActiveDeviceId(null);
    }
  };

  useEffect(() => {
    apiClient.setUnauthorizedHandler(() => {
      setAuthSession(null);
      setState(null);
      setIsChildView(false);
      setLoginNotice('Phiên đăng nhập đã hết hạn (12 giờ). Vui lòng đăng nhập lại.');
      setAuthView('login');
    });
    return () => apiClient.setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    let mounted = true;
    async function bootstrap() {
      try {
        const session = await apiClient.getSession();
        if (!mounted) return;
        if (session) {
          setAuthSession(session);
          const data = await apiClient.getDashboardState(session);
          if (!mounted) return;
          applyDashboardState(data);
          setAuthView('dashboard');
        } else {
          setAuthView('landing');
        }
      } catch (err) {
        if (!mounted) return;
        setError(err.message || 'Không thể khởi tạo phiên làm việc.');
      } finally {
        if (mounted) setLoading(false);
      }
    }
    bootstrap();
    return () => {
      mounted = false;
    };
  }, []);

  const handleAuthSuccess = async (res) => {
    setLoginNotice('');
    setAuthSession(res.user);
    if (res.state && Array.isArray(res.state.children)) {
      applyDashboardState(res.state);
    } else {
      const data = await apiClient.getDashboardState(res.user);
      applyDashboardState(data);
    }
    setActiveTab('overview');
    setIsChildView(false);
    setAuthView('dashboard');
  };

  const handleDemoLogin = async () => {
    const res = await apiClient.login({
      email: DEMO_CREDENTIALS.email,
      password: DEMO_CREDENTIALS.password,
    });
    await handleAuthSuccess(res);
  };

  const handleLogout = async () => {
    await apiClient.logout();
    setAuthSession(null);
    setState(null);
    setIsChildView(false);
    setAuthView('landing');
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
        <div className="bg-white border border-slate-200 rounded-2xl px-6 py-5 shadow-sm flex items-center gap-3 text-sm font-medium text-slate-700">
          <Loader2 className="w-5 h-5 animate-spin text-indigo-600" />
          <span>Đang tải OpenGuardKid...</span>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
        <div className="bg-white border border-rose-200 rounded-2xl p-6 max-w-md text-center space-y-3 shadow-sm">
          <p className="text-base font-bold text-rose-700">Không thể kết nối máy chủ OGK</p>
          <p className="text-xs text-slate-600">{error}</p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs font-semibold"
          >
            Thử lại
          </button>
        </div>
      </div>
    );
  }

  if (authView === 'landing') {
    return (
      <LandingPage
        isAuthenticated={Boolean(authSession && state)}
        parentName={authSession?.fullName || state?.parentName || ''}
        onGoLogin={() => setAuthView('login')}
        onGoRegister={() => setAuthView('register')}
        onGoDashboard={() => setAuthView('dashboard')}
        onDemoLogin={handleDemoLogin}
        onLogout={handleLogout}
      />
    );
  }

  if (authView === 'login') {
    return (
      <LoginPage
        notice={loginNotice}
        onGoLanding={() => setAuthView('landing')}
        onGoRegister={() => setAuthView('register')}
        onLoginSuccess={handleAuthSuccess}
      />
    );
  }

  if (authView === 'register') {
    return (
      <RegisterPage
        onGoLanding={() => setAuthView('landing')}
        onGoLogin={() => setAuthView('login')}
        onRegisterSuccess={handleAuthSuccess}
      />
    );
  }

  if (!state) {
    return (
      <LandingPage
        isAuthenticated={false}
        parentName=""
        onGoLogin={() => setAuthView('login')}
        onGoRegister={() => setAuthView('register')}
        onGoDashboard={() => setAuthView('dashboard')}
        onDemoLogin={handleDemoLogin}
        onLogout={handleLogout}
      />
    );
  }

  const activeChild =
    state.children.find((c) => c.id === activeChildId) || state.children[0] || null;
  const activeDevice = activeChild
    ? activeChild.devices.find((d) => d.id === activeDeviceId) || activeChild.devices[0] || null
    : null;

  const handleSelectContext = (childId, deviceId) => {
    setActiveChildId(childId);
    if (deviceId !== undefined) {
      setActiveDeviceId(deviceId);
    } else {
      const found = state.children.find((c) => c.id === childId);
      setActiveDeviceId(found?.devices[0]?.id || null);
    }
  };

  const openPairingModal = (childId = null) => {
    setPairingModal({ open: true, childId: childId || activeChild?.id || null });
  };

  if (isChildView && activeChild) {
    return (
      <ChildView
        activeChild={activeChild}
        activeDevice={activeDevice}
        auditLogs={state.auditLogs}
        onBackToParent={() => setIsChildView(false)}
        onStateChange={applyDashboardState}
      />
    );
  }

  return (
    <Layout
      activeTab={activeTab}
      onSelectTab={setActiveTab}
      state={state}
      authUser={authSession}
      activeChild={activeChild}
      activeDevice={activeDevice}
      onSelectContext={handleSelectContext}
      onOpenChildView={() => setIsChildView(true)}
      onGoLanding={() => setAuthView('landing')}
      onLogout={handleLogout}
      onStateChange={applyDashboardState}
      pairingModal={pairingModal}
      onOpenPairingModal={openPairingModal}
      onClosePairingModal={() => setPairingModal((prev) => ({ ...prev, open: false }))}
    >
      {activeTab === 'children' || !activeChild ? (
        activeTab !== 'children' && !activeChild ? (
          <div className="bg-white border border-dashed border-slate-300 rounded-2xl p-8 text-center space-y-4">
            <div className="w-12 h-12 rounded-2xl bg-indigo-50 text-indigo-600 flex items-center justify-center mx-auto">
              <UserPlus className="w-6 h-6" />
            </div>
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Chưa có hồ sơ trẻ nào trong gia đình
              </h2>
              <p className="text-xs sm:text-sm text-slate-500 mt-1 max-w-md mx-auto">
                Hãy tạo hồ sơ trẻ đầu tiên để bắt đầu thiết lập hạn mức, lịch tuần 7×48 và ghép nối thiết bị Windows.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab('children')}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold"
            >
              <UserPlus className="w-4 h-4" />
              Đi tới Quản lý Trẻ &amp; Thiết bị
            </button>
          </div>
        ) : (
          <ChildrenAndDevices
            state={state}
            activeChild={activeChild}
            activeDevice={activeDevice}
            onSelectContext={handleSelectContext}
            onNavigateTab={setActiveTab}
            onOpenPairingModal={openPairingModal}
            onStateChange={applyDashboardState}
          />
        )
      ) : null}

      {activeTab === 'overview' && activeChild && (
        <Overview
          activeChild={activeChild}
          activeDevice={activeDevice}
          onOpenPairingModal={openPairingModal}
          onStateChange={applyDashboardState}
        />
      )}
      {activeTab === 'schedule' && activeChild && (
        <Schedule
          activeChild={activeChild}
          activeDevice={activeDevice}
          onStateChange={applyDashboardState}
        />
      )}
      {activeTab === 'filtering' && activeChild && (
        <Filtering
          activeChild={activeChild}
          activeDevice={activeDevice}
          nt6Allowlist={state.nt6Allowlist}
          onStateChange={applyDashboardState}
        />
      )}
      {activeTab === 'reports' && activeChild && (
        <ReportsAndAudit
          activeChild={activeChild}
          activeDevice={activeDevice}
          auditLogs={state.auditLogs}
          onStateChange={applyDashboardState}
        />
      )}
    </Layout>
  );
}
