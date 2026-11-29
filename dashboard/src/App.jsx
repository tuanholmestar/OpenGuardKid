import React, { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import ChildView from './components/ChildView';
import Layout from './components/Layout';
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
  const [state, setState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [activeTab, setActiveTab] = useState('overview');
  const [isChildView, setIsChildView] = useState(false);
  const [activeChildId, setActiveChildId] = useState(null);
  const [activeDeviceId, setActiveDeviceId] = useState(null);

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
          : nextChild.devices[0].id
      );
    }
  };

  useEffect(() => {
    let mounted = true;
    async function bootstrap() {
      try {
        const session = await apiClient.getSession();
        if (!mounted) return;
        if (session) {
          setAuthSession(session);
          const data = await apiClient.getDashboardState();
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
    setAuthSession(res.user);
    if (res.state) {
      applyDashboardState(res.state);
    } else {
      const data = await apiClient.getDashboardState();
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
    state.children.find((c) => c.id === activeChildId) || state.children[0];
  const activeDevice =
    activeChild.devices.find((d) => d.id === activeDeviceId) || activeChild.devices[0];

  const handleSelectContext = (childId, deviceId) => {
    setActiveChildId(childId);
    setActiveDeviceId(deviceId);
  };

  if (isChildView) {
    return (
      <ChildView
        activeChild={activeChild}
        activeDevice={activeDevice}
        auditLogs={state.auditLogs}
        onBackToParent={() => setIsChildView(false)}
        onStateChange={setState}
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
      onStateChange={setState}
    >
      {activeTab === 'overview' && (
        <Overview
          activeChild={activeChild}
          activeDevice={activeDevice}
          onStateChange={setState}
        />
      )}
      {activeTab === 'schedule' && (
        <Schedule
          activeChild={activeChild}
          activeDevice={activeDevice}
          onStateChange={setState}
        />
      )}
      {activeTab === 'filtering' && (
        <Filtering
          activeChild={activeChild}
          activeDevice={activeDevice}
          nt6Allowlist={state.nt6Allowlist}
          onStateChange={setState}
        />
      )}
      {activeTab === 'reports' && (
        <ReportsAndAudit
          activeChild={activeChild}
          activeDevice={activeDevice}
          auditLogs={state.auditLogs}
          onStateChange={setState}
        />
      )}
    </Layout>
  );
}
