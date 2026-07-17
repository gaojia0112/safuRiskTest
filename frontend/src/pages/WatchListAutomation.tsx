import { Alert, App, Button, Card, Checkbox, Image, Input, InputNumber, Space, Table, Tag, Typography } from 'antd';
import { ListPlus, PlayCircle, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/client';
import type { WatchListAutomationRun } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';

export default function WatchListAutomation() {
  const { message } = App.useApp();
  const [count, setCount] = useState(5);
  const [prefix, setPrefix] = useState('Auto Watchlist');
  const [runLifecycleTests, setRunLifecycleTests] = useState(false);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<WatchListAutomationRun | null>(null);

  const run = async () => {
    setLoading(true);
    try {
      const next = await api.runWatchListAutomation(count, prefix, runLifecycleTests);
      setResult(next);
      if (next.status === 'PASS') message.success(`成功创建 ${next.created_count} 个 Watchlist`);
      else message.error(next.message);
    } catch (error) {
      message.error(error instanceof Error ? error.message : 'Watch List 自动化执行失败');
    } finally {
      setLoading(false);
    }
  };

  return (
    <Space direction="vertical" size={18} className="page watch-list-automation-page">
      <div className="page-heading">
        <div>
          <div className="page-kicker"><ListPlus size={14} /> PLAYWRIGHT UI AUTOMATION</div>
          <Typography.Title level={2}>Watch List 自动化</Typography.Title>
          <Typography.Text type="secondary">通过 Playwright 操作 Safurisk Watch List，验证自定义 Tab 生命周期，并巡检 10 个报表页面的 Watchlist 筛选与账户过滤。</Typography.Text>
        </div>
      </div>

      <Card title="执行配置" className="data-card">
        <div className="watch-list-config-grid">
          <label><span>创建数量</span><InputNumber min={1} max={50} value={count} onChange={(value) => setCount(value || 1)} /></label>
          <label><span>名称前缀（取前 3 个字符）</span><Input maxLength={60} value={prefix} onChange={(event) => setPrefix(event.target.value)} placeholder="Auto Watchlist" /></label>
          <label className="watch-list-lifecycle-option">
            <Checkbox checked={runLifecycleTests} onChange={(event) => setRunLifecycleTests(event.target.checked)} />
            <span>执行重命名与单删生命周期测试</span>
          </label>
          <Button type="primary" icon={<PlayCircle size={16} />} loading={loading} onClick={run}>开始执行</Button>
        </div>
        <Alert
          type="info"
          showIcon
          message="安全说明"
          description="自动生成不超过 10 个字符且互不重复的随机名称。默认保留本次创建的 Watchlist；开启生命周期测试后会执行重命名和单删。批量删除仅在运行前没有自定义 Watchlist 时实际执行，避免影响已有数据。"
          style={{ marginTop: 16 }}
        />
      </Card>

      {result ? (
        <>
          <div className="watch-list-summary-grid">
            <Card><span>执行结果</span><strong><StatusBadge status={result.status} /></strong></Card>
            <Card><span>计划创建</span><strong>{result.requested_count}</strong></Card>
            <Card><span>实际创建</span><strong>{result.created_count}</strong></Card>
            <Card><span>本次删除</span><strong>{result.deleted_count}</strong></Card>
            <Card><span>规则通过</span><strong>{result.pass_steps}</strong></Card>
            <Card><span>安全跳过</span><strong>{result.skip_steps}</strong></Card>
            <Card><span>规则失败</span><strong>{result.fail_steps}</strong></Card>
          </div>

          <Card title="创建结果" className="data-card">
            <div className="watch-list-created-names">
              {result.created_names.map((name, index) => (
                <span key={`${name}-${index}`}>
                  <b>{index + 1}</b>
                  {name}
                  {!result.remaining_created_names.includes(name) && <small>已删除</small>}
                </span>
              ))}
            </div>
          </Card>

          <Card title="报表 Watchlist 筛选模块结果" className="data-card">
            <Space direction="vertical" size={12} style={{ width: '100%' }}>
              <div>
                <Typography.Text strong>成功模块（{result.report_pass_pages.length}）</Typography.Text>
                <div style={{ marginTop: 8 }}>
                  {result.report_pass_pages.length
                    ? result.report_pass_pages.map((page) => <Tag color="success" key={`pass-${page}`}>{page}</Tag>)
                    : <Typography.Text type="secondary">无</Typography.Text>}
                </div>
              </div>
              <div>
                <Typography.Text strong>失败模块（{result.report_fail_pages.length}）</Typography.Text>
                <div style={{ marginTop: 8 }}>
                  {result.report_fail_pages.length
                    ? result.report_fail_pages.map((page) => <Tag color="error" key={`fail-${page}`}>{page}</Tag>)
                    : <Typography.Text type="secondary">无</Typography.Text>}
                </div>
              </div>
            </Space>
          </Card>

          <Card title="产品规则验证" className="data-card">
            <Table
              rowKey={(_row, index) => String(index)}
              dataSource={result.steps}
              pagination={false}
              size="small"
              scroll={{ x: 1650 }}
              columns={[
                { title: '状态', dataIndex: 'status', width: 90, fixed: 'left', render: (status) => <StatusBadge status={status} /> },
                {
                  title: '页面模块',
                  dataIndex: 'report_page',
                  width: 220,
                  fixed: 'left',
                  render: (value, row) => value ? (
                    <div><strong>{value}</strong>{row.report_url && <div><Typography.Text type="secondary" copyable>{row.report_url}</Typography.Text></div>}</div>
                  ) : '-',
                },
                { title: '测试项', dataIndex: 'name', width: 210 },
                { title: '结果说明', dataIndex: 'message' },
                {
                  title: '交互截图',
                  dataIndex: 'screenshot_url',
                  width: 150,
                  render: (value, row) => value ? (
                    <Image width={120} src={value} alt={`${row.report_page || '报表'} Watchlist 筛选交互截图`} />
                  ) : '-',
                },
                { title: 'Watchlist', dataIndex: 'watchlist', width: 240, render: (value) => value || '-' },
              ]}
            />
          </Card>
        </>
      ) : (
        <Card className="empty-state-card">
          <div className="empty-state"><ShieldCheck size={28} /><strong>等待执行 Watch List 自动化</strong><span>设置创建数量和名称前缀后，点击“开始执行”。</span></div>
        </Card>
      )}
    </Space>
  );
}
