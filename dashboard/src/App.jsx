import React, { useEffect, useState } from "react";
import { Loader2, RefreshCw, UserPlus } from "lucide-react";
import ChildView from "./components/ChildView";
import Layout from "./components/Layout";
import PlayfulMascot, { FloatingClouds } from "./components/PlayfulMascot";
import ChildrenAndDevices from "./pages/ChildrenAndDevices";
import Filtering from "./pages/Filtering";
import LandingPage from "./pages/LandingPage";
import LoginPage from "./pages/LoginPage";
import Overview from "./pages/Overview";
import RegisterPage from "./pages/RegisterPage";
import ReportsAndAudit from "./pages/ReportsAndAudit";
import Schedule from "./pages/Schedule";
import { apiClient, DEMO_CREDENTIALS } from "./services/apiClient";

export default function App() {
  const [authSession, setAuthSession] = useState(null);
  const [authView, setAuthView] = useState("landing"); // 'landing' | 'login' | 'register' | 'dashboard'
  const [loginNotice, setLoginNotice] = useState("");
  const [state, setState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [activeTab, setActiveTab] = useState("overview");
  const [isChildView, setIsChildView] = useState(false);
  const [activeChildId, setActiveChildId] = useState(null);
  const [activeDeviceId, setActiveDeviceId] = useState(null);
  const [pairingModal, setPairingModal] = useState({
    open: false,
    childId: null,
  });

  const applyDashboardState = (
    data,
    preferredChildId = null,
    preferredDeviceId = undefined,
  ) => {
    setState(data);
    if (data?.children?.length > 0) {
      const firstChild = data.children[0];
      const targetChildId = preferredChildId || activeChildId;
      const nextChild =
        data.children.find((c) => c.id === targetChildId) || firstChild;
      setActiveChildId(nextChild.id);
      if (preferredDeviceId !== undefined) {
        setActiveDeviceId(
          preferredDeviceId === null
            ? null
            : nextChild.devices.some((d) => d.id === preferredDeviceId)
              ? preferredDeviceId
              : nextChild.devices[0]?.id || null,
        );
      } else {
        setActiveDeviceId((prev) =>
          nextChild.devices.some((d) => d.id === prev)
            ? prev
            : nextChild.devices[0]?.id || null,
        );
      }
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
      setLoginNotice(
        "Phiên đăng nhập đã hết hạn (12 giờ). Vui lòng đăng nhập lại.",
      );
      setAuthView("login");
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
          setAuthView("dashboard");
        } else {
          setAuthView("landing");
        }
      } catch (err) {
        if (!mounted) return;
        setError(err.message || "Không thể khởi tạo phiên làm việc.");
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
    setLoginNotice("");
    setAuthSession(res.user);
    if (res.state && Array.isArray(res.state.children)) {
      applyDashboardState(res.state);
    } else {
      const data = await apiClient.getDashboardState(res.user);
      applyDashboardState(data);
    }
    setActiveTab("overview");
    setIsChildView(false);
    setAuthView("dashboard");
  };

  const handleDemoLogin = async () => {
    const res = await apiClient.login({
      email: DEMO_CREDENTIALS.email,
      password: DEMO_CREDENTIALS.password,
    });
    await handleAuthSuccess(res);
  };

  const handleLogout = async () => {
    try {
      await apiClient.logout();
    } catch {
      // Ensure local session state is cleared even if backend logout request fails
    } finally {
      setAuthSession(null);
      setState(null);
      setActiveChildId(null);
      setActiveDeviceId(null);
      setIsChildView(false);
      setAuthView("landing");
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-parent-hero relative flex items-center justify-center p-6 overflow-hidden">
        <FloatingClouds />
        <div className="relative z-10 bg-white/95 border border-slate-200/90 rounded-3xl px-8 py-7 shadow-storybook max-w-sm w-full text-center space-y-3">
          <div className="flex justify-center">
            <PlayfulMascot mood="happy" size="lg" />
          </div>
          <h1 className="text-lg font-black text-slate-900">
            Đang mở OpenGuard Kids...
          </h1>
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-sky-50 border border-sky-200 text-xs font-bold text-sky-800">
            <Loader2 className="w-4 h-4 animate-spin text-sky-600" />
            <span>Đang tải dữ liệu gia đình</span>
          </div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-h-screen bg-parent-canvas relative flex items-center justify-center p-6 overflow-hidden">
        <FloatingClouds />
        <div className="relative z-10 bg-white border border-rose-200 rounded-3xl p-7 max-w-md w-full text-center space-y-4 shadow-storybook">
          <div className="flex justify-center">
            <PlayfulMascot mood="sleepy" size="lg" />
          </div>
          <div className="space-y-1.5">
            <p className="text-lg font-black text-slate-900">
              Chưa kết nối được máy chủ
            </p>
            <p className="text-xs sm:text-sm font-semibold text-rose-700 bg-rose-50 border border-rose-200 rounded-2xl px-3.5 py-2">
              {error}
            </p>
          </div>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="btn-toy inline-flex items-center gap-2 px-5 py-2.5 bg-sky-600 hover:bg-sky-700 border-sky-800 text-white text-sm"
          >
            <RefreshCw className="w-4 h-4" />
            <span>Thử kết nối lại</span>
          </button>
        </div>
      </div>
    );
  }

  if (authView === "landing") {
    return (
      <LandingPage
        isAuthenticated={Boolean(authSession && state)}
        parentName={authSession?.fullName || state?.parentName || ""}
        onGoLogin={() => setAuthView("login")}
        onGoRegister={() => setAuthView("register")}
        onGoDashboard={() => setAuthView("dashboard")}
        onDemoLogin={handleDemoLogin}
        onLogout={handleLogout}
      />
    );
  }

  if (authView === "login") {
    return (
      <LoginPage
        notice={loginNotice}
        onGoLanding={() => setAuthView("landing")}
        onGoRegister={() => setAuthView("register")}
        onLoginSuccess={handleAuthSuccess}
      />
    );
  }

  if (authView === "register") {
    return (
      <RegisterPage
        onGoLanding={() => setAuthView("landing")}
        onGoLogin={() => setAuthView("login")}
        onRegisterSuccess={handleAuthSuccess}
      />
    );
  }

  if (!state) {
    return (
      <LandingPage
        isAuthenticated={false}
        parentName=""
        onGoLogin={() => setAuthView("login")}
        onGoRegister={() => setAuthView("register")}
        onGoDashboard={() => setAuthView("dashboard")}
        onDemoLogin={handleDemoLogin}
        onLogout={handleLogout}
      />
    );
  }

  const activeChild =
    state.children.find((c) => c.id === activeChildId) ||
    state.children[0] ||
    null;
  const activeDevice = activeChild
    ? activeChild.devices.find((d) => d.id === activeDeviceId) ||
      activeChild.devices[0] ||
      null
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
    setPairingModal({
      open: true,
      childId: childId || activeChild?.id || null,
    });
  };

  const isRealChildViewAccount = authSession?.role === "child-view";

  if ((isRealChildViewAccount || isChildView) && activeChild) {
    return (
      <ChildView
        activeChild={activeChild}
        activeDevice={activeDevice}
        auditLogs={state.auditLogs}
        isChildAccount={isRealChildViewAccount}
        onBackToParent={isRealChildViewAccount ? null : () => setIsChildView(false)}
        onLogout={handleLogout}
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
      onGoLanding={() => setAuthView("landing")}
      onLogout={handleLogout}
      onStateChange={applyDashboardState}
      pairingModal={pairingModal}
      onOpenPairingModal={openPairingModal}
      onClosePairingModal={() =>
        setPairingModal((prev) => ({ ...prev, open: false }))
      }
    >
      {activeTab === "children" || !activeChild ? (
        activeTab !== "children" && !activeChild ? (
          <div className="bg-white border-2 border-dashed border-sky-200 rounded-3xl p-8 sm:p-10 text-center space-y-4 shadow-storybook max-w-lg mx-auto">
            <div className="flex justify-center">
              <PlayfulMascot mood="happy" size="lg" />
            </div>
            <div className="space-y-1.5">
              <h2 className="text-lg sm:text-xl font-black text-slate-900">
                Chưa có hồ sơ của Bé
              </h2>
              <p className="text-sm font-medium text-slate-600">
                Thêm hồ sơ đầu tiên để bắt đầu hẹn giờ dùng máy cho con nhé.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab("children")}
              className="btn-toy inline-flex items-center gap-2 px-5 py-3 bg-sky-600 hover:bg-sky-700 border-sky-800 text-white text-sm shadow-sm"
            >
              <UserPlus className="w-4 h-4" />
              <span>Thêm hồ sơ Bé</span>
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

      {activeTab === "overview" && activeChild && (
        <Overview
          activeChild={activeChild}
          activeDevice={activeDevice}
          onOpenPairingModal={openPairingModal}
          onStateChange={applyDashboardState}
        />
      )}
      {activeTab === "schedule" && activeChild && (
        <Schedule
          activeChild={activeChild}
          activeDevice={activeDevice}
          onStateChange={applyDashboardState}
        />
      )}
      {activeTab === "filtering" && activeChild && (
        <Filtering
          activeChild={activeChild}
          activeDevice={activeDevice}
          nt6Allowlist={state.nt6Allowlist}
          onStateChange={applyDashboardState}
        />
      )}
      {activeTab === "reports" && activeChild && (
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
