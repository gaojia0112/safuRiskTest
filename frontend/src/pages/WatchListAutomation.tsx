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
  const [inspecting, setInspecting] = useState(false);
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

  const inspectReportFilters = async () => {
    setInspecting(true);
    try {
      const next = await api.inspectWatchListReportFilters();
      setResult(next);
      if (next.status === 'PASS') message.success(`已检查 ${next.report_pass_pages.length} 个模块`);
      else message.error(next.message);
    } catch (error) {
      message.error(error instanceof Error ? error.message : '查看 10 个模块 Watchlist 下拉失败');
    } finally {
      setInspecting(false);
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
          <Space wrap>
            <Button type="primary" icon={<ListPlus size={16} />} loading={loading} disabled={inspecting} onClick={run}>创建 Watchlist</Button>
            <Button icon={<PlayCircle size={16} />} loading={inspecting} disabled={loading} onClick={inspectReportFilters}>查看 10 个模块 Watchlist 下拉</Button>
          </Space>
        </div>
        <Alert
          type="info"
          showIcon
          message="安全说明"
          description="两个按钮是独立功能：“创建 Watchlist”只执行创建和 Tab 交互，不检查报表；“查看 10 个模块 Watchlist 下拉”只读取当前 Watchlist 并检查报表，不创建、重命名或删除任何 Watchlist。"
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

          {result.creation_steps.length ? <Card title="创建 Watchlist 结果" className="data-card">
            <Typography.Paragraph type="secondary">本功能只创建 Watchlist 并验证 Tab 交互，不会进入 10 个报表模块。</Typography.Paragraph>
            <div className="watch-list-created-names">
              {result.created_names.map((name, index) => (
                <span key={`${name}-${index}`}>
                  <b>{index + 1}</b>
                  {name}
                  {!result.remaining_created_names.includes(name) && <small>已删除</small>}
                </span>
              ))}
            </div>
          </Card> : null}

          {result.report_steps.length ? <Card title="查看 10 个模块的 Watchlist 下拉结果" className="data-card">
            <Space direction="vertical" size={12} style={{ width: '100%' }}>
              <Alert
                type="info"
                showIcon
                message="10 个模块截图直接保存在本次 Watch List 自动化页面结果中"
                description="截图不写入项目目录。每个模块都保持 Watchlist 下拉展开并显示本轮创建的名称；点击图片可查看原图。"
              />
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
          </Card> : null}

          {result.creation_steps.length ? <Card title="创建与 Tab 交互明细" className="data-card">
            <Table
              rowKey={(_row, index) => String(index)}
              dataSource={result.creation_steps}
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
                    <div>
                      <strong>{value}</strong>
                      {row.target_url && <div><Typography.Text type="secondary" copyable>目标：{row.target_url}</Typography.Text></div>}
                      {row.report_url && <div><Typography.Text type="secondary" copyable>实际：{row.report_url}</Typography.Text></div>}
                    </div>
                  ) : '-',
                },
                { title: '测试项', dataIndex: 'name', width: 210 },
                {
                  title: '结果说明',
                  dataIndex: 'message',
                  width: 520,
                  render: (value, row) => (
                    <Space direction="vertical" size={6}>
                      <span>{value}</span>
                      {row.expected_watchlists?.length ? (
                        <div><Typography.Text type="secondary">本轮创建：</Typography.Text>{row.expected_watchlists.map((name) => <Tag key={`expected-${name}`}>{name}</Tag>)}</div>
                      ) : null}
                      {row.visible_watchlists?.length ? (
                        <div><Typography.Text type="secondary">截图时可见：</Typography.Text>{row.visible_watchlists.map((name) => <Tag color="processing" key={`visible-${name}`}>{name}</Tag>)}</div>
                      ) : null}
                      {row.missing_watchlists?.length ? (
                        <div><Typography.Text type="danger">未同步：</Typography.Text>{row.missing_watchlists.map((name) => <Tag color="error" key={`missing-${name}`}>{name}</Tag>)}</div>
                      ) : null}
                    </Space>
                  ),
                },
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
          </Card> : null}

          {result.report_steps.length ? <Card title="10 个模块下拉与截图明细" className="data-card">
            <Table
              rowKey={(_row, index) => `report-${index}`}
              dataSource={result.report_steps}
              pagination={false}
              size="small"
              scroll={{ x: 1500 }}
              columns={[
                { title: '状态', dataIndex: 'status', width: 90, fixed: 'left', render: (status) => <StatusBadge status={status} /> },
                {
                  title: '页面模块', dataIndex: 'report_page', width: 210, fixed: 'left',
                  render: (value, row) => (
                    <div>
                      <strong>{value || '-'}</strong>
                      {row.target_url && <div><Typography.Text type="secondary" copyable>目标：{row.target_url}</Typography.Text></div>}
                      {row.report_url && <div><Typography.Text type="secondary" copyable>实际：{row.report_url}</Typography.Text></div>}
                    </div>
                  ),
                },
                {
                  title: '下拉同步结果', dataIndex: 'message', width: 510,
                  render: (value, row) => (
                    <Space direction="vertical" size={6}>
                      <span>{value}</span>
                      <div><Typography.Text type="secondary">本轮创建：</Typography.Text>{row.expected_watchlists?.map((name) => <Tag key={`report-expected-${name}`}>{name}</Tag>) || '-'}</div>
                      <div><Typography.Text type="secondary">截图时可见：</Typography.Text>{row.visible_watchlists?.map((name) => <Tag color="processing" key={`report-visible-${name}`}>{name}</Tag>) || '-'}</div>
                      {row.missing_watchlists?.length ? <div><Typography.Text type="danger">未同步：</Typography.Text>{row.missing_watchlists.map((name) => <Tag color="error" key={`report-missing-${name}`}>{name}</Tag>)}</div> : null}
                    </Space>
                  ),
                },
                {
                  title: 'Watchlist 下拉截图', dataIndex: 'screenshot_url', width: 260,
                  render: (value, row) => value ? (
                    <Image width={220} src={value} alt={`${row.report_page || '报表'} Watchlist 下拉截图`} />
                  ) : <Typography.Text type="danger">未生成截图</Typography.Text>,
                },
              ]}
            />
          </Card> : null}
        </>
      ) : (
        <Card className="empty-state-card">
          <div className="empty-state"><ShieldCheck size={28} /><strong>等待执行 Watch List 自动化</strong><span>设置创建数量和名称前缀后，点击“开始执行”。</span></div>
        </Card>
      )}
    </Space>
  );
}
