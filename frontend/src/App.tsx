import { Activity, BellRing, FileJson, FileSpreadsheet, FileText, Gauge, GitCompareArrows, LineChart, ListPlus, PlayCircle, Radar, ShieldAlert, ShieldCheck, Table2, UsersRound } from 'lucide-react';
import { Layout, Menu, Typography } from 'antd';
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import TimeDecayCompare from './pages/TimeDecayCompare';
import Alerts from './pages/Alerts';
import ActiveTraders from './pages/ActiveTraders';
import SafuTradeRecords from './pages/SafuTradeRecords';
import SafuOverview from './pages/SafuOverview';
import WatchListAutomation from './pages/WatchListAutomation';
import RateLimitSecurity from './pages/RateLimitSecurity';

const { Header, Sider, Content } = Layout;

export default function App() {
  const location = useLocation();
  const selectedKey = selectedMenuKey(location.pathname);
  const topbarTitle = topbarTitleFor(selectedKey);

  return (
    <Layout className="app-shell basic-shell">
      <Sider width={260} theme="light" className="sidebar">
        <div className="brand">
          <div className="brand-mark">
            <Radar size={22} />
          </div>
          <div className="brand-copy">
            <Typography.Title level={4}>safu自动化测试</Typography.Title>
          </div>
        </div>
        <Menu
          mode="inline"
          inlineIndent={16}
          defaultOpenKeys={[]}
          selectedKeys={[selectedKey]}
          items={[
            {
              key: 'time-decay-module',
              icon: <GitCompareArrows size={18} />,
              label: 'Time Decay',
              children: [
                {
                  key: 'time-decay-close-submodule',
                  icon: <LineChart size={16} />,
                  label: 'Close 执行对比',
                  children: [
                    {
                      key: 'time-decay-close-overview',
                      icon: <GitCompareArrows size={16} />,
                      label: <Link to="/time-decay/close">对比执行</Link>,
                    },
                    {
                      key: 'time-decay-close-allure-report',
                      icon: <FileText size={16} />,
                      label: <Link to="/time-decay/close/allure-report">测试报告</Link>,
                    },
                    {
                      key: 'time-decay-close-xy-detail',
                      icon: <Table2 size={16} />,
                      label: <Link to="/time-decay/close/xy-detail">X-Y 明细</Link>,
                    },
                    {
                      key: 'time-decay-close-safurisk-json',
                      icon: <FileJson size={16} />,
                      label: <Link to="/time-decay/close/safurisk-json">Safu JSON</Link>,
                    },
                    {
                      key: 'time-decay-close-riskhub-json',
                      icon: <FileJson size={16} />,
                      label: <Link to="/time-decay/close/riskhub-json">RiskHub JSON</Link>,
                    },
                    {
                      key: 'time-decay-close-login-report',
                      icon: <FileSpreadsheet size={16} />,
                      label: <Link to="/time-decay/close/login-report">Login 报表</Link>,
                    },
                  ],
                },
                {
                  key: 'time-decay-open-submodule',
                  icon: <LineChart size={16} />,
                  label: 'Open 执行对比',
                  children: [
                    {
                      key: 'time-decay-open-overview',
                      icon: <GitCompareArrows size={16} />,
                      label: <Link to="/time-decay/open">对比执行</Link>,
                    },
                    {
                      key: 'time-decay-open-allure-report',
                      icon: <FileText size={16} />,
                      label: <Link to="/time-decay/open/allure-report">测试报告</Link>,
                    },
                    {
                      key: 'time-decay-open-xy-detail',
                      icon: <Table2 size={16} />,
                      label: <Link to="/time-decay/open/xy-detail">X-Y 明细</Link>,
                    },
                    {
                      key: 'time-decay-open-safurisk-json',
                      icon: <FileJson size={16} />,
                      label: <Link to="/time-decay/open/safurisk-json">Safu JSON</Link>,
                    },
                    {
                      key: 'time-decay-open-riskhub-json',
                      icon: <FileJson size={16} />,
                      label: <Link to="/time-decay/open/riskhub-json">RiskHub JSON</Link>,
                    },
                    {
                      key: 'time-decay-open-login-report',
                      icon: <FileSpreadsheet size={16} />,
                      label: <Link to="/time-decay/open/login-report">Login 报表</Link>,
                    },
                  ],
                },
                {
                  key: 'time-decay-close-open-submodule',
                  icon: <LineChart size={16} />,
                  label: 'Close&Open 执行对比',
                  children: [
                    {
                      key: 'time-decay-close-open-overview',
                      icon: <GitCompareArrows size={16} />,
                      label: <Link to="/time-decay/close-open">对比执行</Link>,
                    },
                    {
                      key: 'time-decay-close-open-allure-report',
                      icon: <FileText size={16} />,
                      label: <Link to="/time-decay/close-open/allure-report">测试报告</Link>,
                    },
                    {
                      key: 'time-decay-close-open-xy-detail',
                      icon: <Table2 size={16} />,
                      label: <Link to="/time-decay/close-open/xy-detail">X-Y 明细</Link>,
                    },
                    {
                      key: 'time-decay-close-open-safurisk-json',
                      icon: <FileJson size={16} />,
                      label: <Link to="/time-decay/close-open/safurisk-json">Safu JSON</Link>,
                    },
                    {
                      key: 'time-decay-close-open-riskhub-json',
                      icon: <FileJson size={16} />,
                      label: <Link to="/time-decay/close-open/riskhub-json">RiskHub JSON</Link>,
                    },
                    {
                      key: 'time-decay-close-open-login-report',
                      icon: <FileSpreadsheet size={16} />,
                      label: <Link to="/time-decay/close-open/login-report">Login 报表</Link>,
                    },
                  ],
                },
              ],
            },
            {
              key: 'safu-alter-module',
              icon: <BellRing size={18} />,
              label: 'Safu Alter',
              children: [
                {
                  key: 'safu-alter-case-submodule',
                  icon: <GitCompareArrows size={16} />,
                  label: 'Alert Case',
                  children: [
                    {
                      key: 'safu-alter-overview',
                      icon: <PlayCircle size={16} />,
                      label: <Link to="/safu-alter">对比执行</Link>,
                    },
                    {
                      key: 'safu-alter-allure-report',
                      icon: <FileText size={16} />,
                      label: <Link to="/safu-alter/allure-report">报告</Link>,
                    },
                  ],
                },
                {
                  key: 'safu-alter-trade-records-submodule',
                  icon: <Table2 size={16} />,
                  label: '平仓交易记录',
                  children: [
                    {
                      key: 'safu-alter-trade-records',
                      icon: <PlayCircle size={16} />,
                      label: <Link to="/safu-alter/trade-records">对比执行</Link>,
                    },
                    {
                      key: 'safu-alter-trade-records-report',
                      icon: <FileText size={16} />,
                      label: <Link to="/safu-alter/trade-records/report">报告</Link>,
                    },
                  ],
                },
              ],
            },
            {
              key: 'active-traders-module',
              icon: <UsersRound size={18} />,
              label: '今日活跃用户',
              children: [
                {
                  key: 'active-traders-compare-submodule',
                  icon: <GitCompareArrows size={16} />,
                  label: '活跃用户对比',
                  children: [
                    {
                      key: 'active-traders-overview',
                      icon: <PlayCircle size={16} />,
                      label: <Link to="/active-traders">对比执行</Link>,
                    },
                    {
                      key: 'active-traders-report',
                      icon: <FileText size={16} />,
                      label: <Link to="/active-traders/report">报告</Link>,
                    },
                  ],
                },
              ],
            },
            {
              key: 'watch-list-module',
              icon: <ListPlus size={18} />,
              label: 'Watch List',
              children: [
                {
                  key: 'watch-list-automation',
                  icon: <PlayCircle size={16} />,
                  label: <Link to="/watch-list">自动化执行</Link>,
                },
              ],
            },
            {
              key: 'security-module',
              icon: <ShieldAlert size={18} />,
              label: 'Security Testing',
              children: [
                {
                  key: 'rate-limit-security',
                  icon: <Gauge size={16} />,
                  label: <Link to="/security/rate-limit">API Rate Limit</Link>,
                },
              ],
            },
            {
              key: 'safu-overview-module',
              icon: <Radar size={18} />,
              label: 'Safu Overview',
              children: [
                {
                  key: 'safu-overview-compare-submodule',
                  icon: <GitCompareArrows size={16} />,
                  label: 'Overview 对比',
                  children: [
                    {
                      key: 'safu-overview-overview',
                      icon: <PlayCircle size={16} />,
                      label: <Link to="/safu-overview">对比执行</Link>,
                    },
                    {
                      key: 'safu-overview-report',
                      icon: <FileText size={16} />,
                      label: <Link to="/safu-overview/report">报告</Link>,
                    },
                  ],
                },
              ],
            },
          ]}
        />
        <div className="sidebar-footer">
          <PlayCircle size={16} />
          <span>Safurisk / RiskHub</span>
        </div>
      </Sider>
      <Layout>
        <Header className="topbar basic-topbar">
          <div className="topbar-title">
            <GitCompareArrows size={18} />
            <span>{topbarTitle}</span>
          </div>
          <div className="topbar-actions">
            <span className="topbar-pill">
              <Activity size={14} />
              API Online
            </span>
            <span className="topbar-pill topbar-pill-strong">
              <ShieldCheck size={14} />
              基础版
            </span>
          </div>
        </Header>
        <Content className="content basic-content">
          <Routes>
            <Route path="/" element={<Navigate to="/time-decay/close" replace />} />
            <Route path="/dashboard" element={<Navigate to="/time-decay/close" replace />} />
            <Route path="/monitors" element={<Navigate to="/time-decay/close" replace />} />
            <Route path="/monitors/:id" element={<Navigate to="/time-decay/close" replace />} />
            <Route path="/time-decay" element={<Navigate to="/time-decay/close" replace />} />
            <Route path="/time-decay/login-report" element={<Navigate to="/time-decay/close/login-report" replace />} />
            <Route path="/time-decay/allure-report" element={<Navigate to="/time-decay/close/allure-report" replace />} />
            <Route path="/time-decay/xy-detail" element={<Navigate to="/time-decay/close/xy-detail" replace />} />
            <Route path="/time-decay/close" element={<TimeDecayCompare view="overview" positionMode="close" />} />
            <Route path="/time-decay/close/login-report" element={<TimeDecayCompare view="login-report" positionMode="close" />} />
            <Route path="/time-decay/close/allure-report" element={<TimeDecayCompare view="allure-report" positionMode="close" />} />
            <Route path="/time-decay/close/xy-detail" element={<TimeDecayCompare view="xy-detail" positionMode="close" />} />
            <Route path="/time-decay/close/safurisk-json" element={<TimeDecayCompare view="safurisk-json" positionMode="close" />} />
            <Route path="/time-decay/close/riskhub-json" element={<TimeDecayCompare view="riskhub-json" positionMode="close" />} />
            <Route path="/time-decay/open" element={<TimeDecayCompare view="overview" positionMode="open" />} />
            <Route path="/time-decay/open/login-report" element={<TimeDecayCompare view="login-report" positionMode="open" />} />
            <Route path="/time-decay/open/allure-report" element={<TimeDecayCompare view="allure-report" positionMode="open" />} />
            <Route path="/time-decay/open/xy-detail" element={<TimeDecayCompare view="xy-detail" positionMode="open" />} />
            <Route path="/time-decay/open/safurisk-json" element={<TimeDecayCompare view="safurisk-json" positionMode="open" />} />
            <Route path="/time-decay/open/riskhub-json" element={<TimeDecayCompare view="riskhub-json" positionMode="open" />} />
            <Route path="/time-decay/close-open" element={<TimeDecayCompare view="overview" positionMode="close&open" />} />
            <Route path="/time-decay/close-open/login-report" element={<TimeDecayCompare view="login-report" positionMode="close&open" />} />
            <Route path="/time-decay/close-open/allure-report" element={<TimeDecayCompare view="allure-report" positionMode="close&open" />} />
            <Route path="/time-decay/close-open/xy-detail" element={<TimeDecayCompare view="xy-detail" positionMode="close&open" />} />
            <Route path="/time-decay/close-open/safurisk-json" element={<TimeDecayCompare view="safurisk-json" positionMode="close&open" />} />
            <Route path="/time-decay/close-open/riskhub-json" element={<TimeDecayCompare view="riskhub-json" positionMode="close&open" />} />
            <Route path="/alter-alert" element={<Navigate to="/safu-alter" replace />} />
            <Route path="/safu-alter" element={<Alerts view="overview" />} />
            <Route path="/safu-alter/allure-report" element={<Alerts view="allure-report" />} />
            <Route path="/safu-alter/trade-records" element={<SafuTradeRecords />} />
            <Route path="/safu-alter/trade-records/report" element={<SafuTradeRecords view="report" />} />
            <Route path="/active-traders" element={<ActiveTraders view="overview" />} />
            <Route path="/active-traders/report" element={<ActiveTraders view="report" />} />
            <Route path="/safu-overview" element={<SafuOverview view="overview" />} />
            <Route path="/safu-overview/report" element={<SafuOverview view="report" />} />
            <Route path="/watch-list" element={<WatchListAutomation />} />
            <Route path="/security/rate-limit" element={<RateLimitSecurity />} />
            <Route path="*" element={<Navigate to="/time-decay/close" replace />} />
          </Routes>
        </Content>
      </Layout>
    </Layout>
  );
}

function selectedMenuKey(pathname: string) {
  if (pathname.startsWith('/security/rate-limit')) return 'rate-limit-security';
  if (pathname.startsWith('/watch-list')) return 'watch-list-automation';
  if (pathname.startsWith('/safu-overview/report')) return 'safu-overview-report';
  if (pathname.startsWith('/safu-overview')) return 'safu-overview-overview';
  if (pathname.startsWith('/active-traders/report')) return 'active-traders-report';
  if (pathname.startsWith('/active-traders')) return 'active-traders-overview';
  if (pathname.startsWith('/safu-alter/trade-records/report')) return 'safu-alter-trade-records-report';
  if (pathname.startsWith('/safu-alter/trade-records')) return 'safu-alter-trade-records';
  if (pathname.startsWith('/safu-alter/allure-report')) return 'safu-alter-allure-report';
  if (pathname.startsWith('/alter-alert') || pathname.startsWith('/safu-alter')) return 'safu-alter-overview';
  const modeKey = timeDecayModeKey(pathname);
  if (pathname.includes('/login-report')) return `time-decay-${modeKey}-login-report`;
  if (pathname.includes('/xy-detail')) return `time-decay-${modeKey}-xy-detail`;
  if (pathname.includes('/safurisk-json')) return `time-decay-${modeKey}-safurisk-json`;
  if (pathname.includes('/riskhub-json')) return `time-decay-${modeKey}-riskhub-json`;
  if (pathname.includes('/allure-report')) return `time-decay-${modeKey}-allure-report`;
  return `time-decay-${modeKey}-overview`;
}

function topbarTitleFor(selectedKey: string) {
  if (selectedKey === 'rate-limit-security') return 'Security · API Rate Limit';
  if (selectedKey === 'watch-list-automation') return 'Watch List · Playwright 自动化';
  if (selectedKey === 'safu-overview-overview') return 'Safu Overview · 对比执行';
  if (selectedKey === 'safu-overview-report') return 'Safu Overview · 报告';
  if (selectedKey === 'active-traders-overview') return '今日活跃用户 · 对比执行';
  if (selectedKey === 'active-traders-report') return '今日活跃用户 · 报告';
  if (selectedKey === 'safu-alter-overview') return 'Safu Alter · 对比执行';
  if (selectedKey === 'safu-alter-allure-report') return 'Safu Alter · 报告';
  if (selectedKey === 'safu-alter-trade-records') return 'Safu Alter · 平仓交易记录对比';
  if (selectedKey === 'safu-alter-trade-records-report') return 'Safu Alter · 平仓交易记录报告';
  if (selectedKey === 'time-decay-open-login-report') return 'Time Decay · Open Login 报表';
  if (selectedKey === 'time-decay-close-open-login-report') return 'Time Decay · Close&Open Login 报表';
  if (selectedKey === 'time-decay-close-login-report') return 'Time Decay · Close Login 报表';
  if (selectedKey === 'time-decay-open-xy-detail') return 'Time Decay · Open X-Y 明细';
  if (selectedKey === 'time-decay-close-open-xy-detail') return 'Time Decay · Close&Open X-Y 明细';
  if (selectedKey === 'time-decay-close-xy-detail') return 'Time Decay · Close X-Y 明细';
  if (selectedKey === 'time-decay-open-riskhub-json') return 'Time Decay · Open RiskHub JSON';
  if (selectedKey === 'time-decay-close-open-riskhub-json') return 'Time Decay · Close&Open RiskHub JSON';
  if (selectedKey === 'time-decay-close-riskhub-json') return 'Time Decay · Close RiskHub JSON';
  if (selectedKey === 'time-decay-open-safurisk-json') return 'Time Decay · Open Safu JSON';
  if (selectedKey === 'time-decay-close-open-safurisk-json') return 'Time Decay · Close&Open Safu JSON';
  if (selectedKey === 'time-decay-close-safurisk-json') return 'Time Decay · Close Safu JSON';
  if (selectedKey === 'time-decay-open-allure-report') return 'Time Decay · Open 测试报告';
  if (selectedKey === 'time-decay-close-open-allure-report') return 'Time Decay · Close&Open 测试报告';
  if (selectedKey === 'time-decay-close-allure-report') return 'Time Decay · Close 测试报告';
  if (selectedKey === 'time-decay-open-overview') return 'Time Decay · Open 执行对比';
  if (selectedKey === 'time-decay-close-open-overview') return 'Time Decay · Close&Open 执行对比';
  return 'Time Decay · Close 执行对比';
}

function timeDecayModeKey(pathname: string) {
  if (pathname.startsWith('/time-decay/open')) return 'open';
  if (pathname.startsWith('/time-decay/close-open')) return 'close-open';
  return 'close';
}
