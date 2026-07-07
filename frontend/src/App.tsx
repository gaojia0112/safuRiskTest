import { Activity, BellRing, FileSpreadsheet, FileText, GitCompareArrows, LineChart, PlayCircle, Radar, ShieldCheck, Table2, UsersRound } from 'lucide-react';
import { Layout, Menu, Typography } from 'antd';
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import TimeDecayCompare from './pages/TimeDecayCompare';
import Alerts from './pages/Alerts';
import ActiveTraders from './pages/ActiveTraders';
import SafuTradeRecords from './pages/SafuTradeRecords';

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
          defaultOpenKeys={[
            'time-decay-module',
            'time-decay-curve-submodule',
            'safu-alter-module',
            'safu-alter-case-submodule',
            'safu-alter-trade-records-submodule',
            'active-traders-module',
            'active-traders-compare-submodule',
          ]}
          selectedKeys={[selectedKey]}
          items={[
            {
              key: 'time-decay-module',
              icon: <GitCompareArrows size={18} />,
              label: 'Time Decay',
              children: [
                {
                  key: 'time-decay-curve-submodule',
                  icon: <LineChart size={16} />,
                  label: '曲线对比',
                  children: [
                    {
                      key: 'time-decay-overview',
                      icon: <GitCompareArrows size={16} />,
                      label: <Link to="/time-decay">对比执行</Link>,
                    },
                    {
                      key: 'time-decay-allure-report',
                      icon: <FileText size={16} />,
                      label: <Link to="/time-decay/allure-report">报告</Link>,
                    },
                  ],
                },
                {
                  key: 'time-decay-xy-detail',
                  icon: <Table2 size={16} />,
                  label: <Link to="/time-decay/xy-detail">X-Y 对比明细</Link>,
                },
                {
                  key: 'time-decay-login-report',
                  icon: <FileSpreadsheet size={16} />,
                  label: <Link to="/time-decay/login-report">Login time decay对比报表</Link>,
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
            <Route path="/" element={<Navigate to="/time-decay" replace />} />
            <Route path="/dashboard" element={<Navigate to="/time-decay" replace />} />
            <Route path="/monitors" element={<Navigate to="/time-decay" replace />} />
            <Route path="/monitors/:id" element={<Navigate to="/time-decay" replace />} />
            <Route path="/time-decay" element={<TimeDecayCompare view="overview" />} />
            <Route path="/time-decay/login-report" element={<TimeDecayCompare view="login-report" />} />
            <Route path="/time-decay/allure-report" element={<TimeDecayCompare view="allure-report" />} />
            <Route path="/time-decay/xy-detail" element={<TimeDecayCompare view="xy-detail" />} />
            <Route path="/alter-alert" element={<Navigate to="/safu-alter" replace />} />
            <Route path="/safu-alter" element={<Alerts view="overview" />} />
            <Route path="/safu-alter/allure-report" element={<Alerts view="allure-report" />} />
            <Route path="/safu-alter/trade-records" element={<SafuTradeRecords />} />
            <Route path="/safu-alter/trade-records/report" element={<SafuTradeRecords view="report" />} />
            <Route path="/active-traders" element={<ActiveTraders view="overview" />} />
            <Route path="/active-traders/report" element={<ActiveTraders view="report" />} />
            <Route path="*" element={<Navigate to="/time-decay" replace />} />
          </Routes>
        </Content>
      </Layout>
    </Layout>
  );
}

function selectedMenuKey(pathname: string) {
  if (pathname.startsWith('/active-traders/report')) return 'active-traders-report';
  if (pathname.startsWith('/active-traders')) return 'active-traders-overview';
  if (pathname.startsWith('/safu-alter/trade-records/report')) return 'safu-alter-trade-records-report';
  if (pathname.startsWith('/safu-alter/trade-records')) return 'safu-alter-trade-records';
  if (pathname.startsWith('/safu-alter/allure-report')) return 'safu-alter-allure-report';
  if (pathname.startsWith('/alter-alert') || pathname.startsWith('/safu-alter')) return 'safu-alter-overview';
  if (pathname.startsWith('/time-decay/login-report')) return 'time-decay-login-report';
  if (pathname.startsWith('/time-decay/allure-report')) return 'time-decay-allure-report';
  if (pathname.startsWith('/time-decay/xy-detail')) return 'time-decay-xy-detail';
  return 'time-decay-overview';
}

function topbarTitleFor(selectedKey: string) {
  if (selectedKey === 'active-traders-overview') return '今日活跃用户 · 对比执行';
  if (selectedKey === 'active-traders-report') return '今日活跃用户 · 报告';
  if (selectedKey === 'safu-alter-overview') return 'Safu Alter · 对比执行';
  if (selectedKey === 'safu-alter-allure-report') return 'Safu Alter · 报告';
  if (selectedKey === 'safu-alter-trade-records') return 'Safu Alter · 平仓交易记录对比';
  if (selectedKey === 'safu-alter-trade-records-report') return 'Safu Alter · 平仓交易记录报告';
  if (selectedKey === 'time-decay-login-report') return 'Time Decay · Login time decay对比报表';
  if (selectedKey === 'time-decay-allure-report') return 'Time Decay · 报告';
  if (selectedKey === 'time-decay-xy-detail') return 'Time Decay · X-Y 对比明细';
  return 'Time Decay · 曲线对比';
}
