import React from 'react';
import ReactDOM from 'react-dom/client';
import { App as AntApp, ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { BrowserRouter } from 'react-router-dom';
import RootApp from './App';
import './styles.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ConfigProvider
      locale={zhCN}
      theme={{
        token: {
          colorPrimary: '#0f8f83',
          colorInfo: '#2f6fed',
          colorSuccess: '#16875a',
          colorWarning: '#b7791f',
          colorError: '#d64545',
          colorText: '#14201f',
          colorTextSecondary: '#66736f',
          colorBorder: '#dfe8e4',
          colorBgLayout: '#eef4f2',
          borderRadius: 8,
          boxShadow: '0 10px 30px rgba(19, 45, 42, 0.08)',
          fontFamily:
            'Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
        },
        components: {
          Button: {
            controlHeight: 38,
            borderRadius: 8,
            fontWeight: 650,
          },
          Card: {
            borderRadiusLG: 8,
            headerBg: 'transparent',
          },
          Menu: {
            itemBorderRadius: 8,
            itemHeight: 42,
            itemMarginBlock: 4,
            itemMarginInline: 12,
          },
          Table: {
            headerBg: '#f5f8f7',
            headerColor: '#53615d',
            rowHoverBg: '#f4faf8',
          },
          Tabs: {
            itemSelectedColor: '#0f8f83',
            inkBarColor: '#0f8f83',
          },
        },
      }}
    >
      <AntApp>
        <BrowserRouter>
          <RootApp />
        </BrowserRouter>
      </AntApp>
    </ConfigProvider>
  </React.StrictMode>,
);
