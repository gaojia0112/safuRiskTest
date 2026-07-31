import { Alert, App, Button, Card, Descriptions, Space, Table, Tag, Typography } from 'antd';
import { Gauge, PlayCircle, ShieldAlert } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api/client';
import type { RateLimitScenario, RateLimitSecurityRun } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';

const scenarios: Array<{
  key: RateLimitScenario;
  title: string;
  endpoint: string;
  rule: string;
  detail: string;
}> = [
  { key: 'login_ip', title: '登录 · IP 桶', endpoint: 'POST /api/auth/login', rule: '容量 30 · 每 2 秒补 1', detail: '31 个不同测试邮箱形成同 IP 瞬时突发。' },
  { key: 'login_email', title: '登录 · Email 桶', endpoint: 'POST /api/auth/login', rule: '容量 5 · 每 12 秒补 1', detail: '同一个随机不存在邮箱瞬时请求 6 次。' },
  { key: 'mfa_ip', title: 'MFA · IP 桶', endpoint: 'POST /api/auth/mfa/verify', rule: '容量 30 · 每 2 秒补 1', detail: '31 个不同无效 Ticket 形成同 IP 瞬时突发。' },
  { key: 'mfa_ticket', title: 'MFA · Ticket 桶', endpoint: 'POST /api/auth/mfa/verify', rule: '容量 5 · 每 12 秒补 1', detail: '同一个随机无效 Ticket 瞬时请求 6 次，避免锁定真实账号。' },
];

export default function RateLimitSecurity() {
  const { message, modal } = App.useApp();
  const [running, setRunning] = useState<RateLimitScenario | null>(null);
  const [results, setResults] = useState<Partial<Record<RateLimitScenario, RateLimitSecurityRun>>>({});

  const execute = async (scenario: RateLimitScenario) => {
    setRunning(scenario);
    try {
      const result = await api.runRateLimitSecurity(scenario);
      setResults((current) => ({ ...current, [scenario]: result }));
      result.status === 'PASS' ? message.success(`${result.scenario_name} 通过`) : message.error(`${result.scenario_name} 未通过`);
    } catch (error) {
      message.error(error instanceof Error ? error.message : '限流安全测试失败');
    } finally {
      setRunning(null);
    }
  };

  const run = (scenario: RateLimitScenario) => {
    const selected = scenarios.find((item) => item.key === scenario);
    modal.confirm({
      title: `确认执行 ${selected?.title || '限流安全测试'}？`,
      content: (
        <Space direction="vertical" size={6}>
          <span>目标固定为 Safurisk 测试环境。</span>
          <span>{selected?.detail}</span>
          <Typography.Text type="warning">该操作会主动耗尽对应 Token Bucket 并触发 429。</Typography.Text>
        </Space>
      ),
      okText: '确认执行',
      cancelText: '取消',
      okButtonProps: { danger: true },
      onOk: () => execute(scenario),
    });
  };

  return (
    <Space direction="vertical" size={18} className="page rate-limit-security-page">
      <div className="page-heading">
        <div>
          <div className="page-kicker"><ShieldAlert size={14} /> API SECURITY AUTOMATION</div>
          <Typography.Title level={2}>API Rate Limit 安全测试</Typography.Title>
          <Typography.Text type="secondary">验证登录与 MFA 接口的 Token Bucket 初始突发容量、429 拦截和连续补充速度。</Typography.Text>
        </div>
      </div>

      <Alert
        type="warning"
        showIcon
        message="仅允许在 Safurisk 测试环境执行"
        description="测试会产生 6 或 31 个瞬时请求，并在桶耗尽后等待一个补充周期。登录测试使用随机不存在邮箱和错误密码；敏感凭据、Token 与完整 MFA Ticket 不会显示在页面。"
      />
      <div className="rate-limit-scenario-grid">
        {scenarios.map((scenario) => {
          const result = results[scenario.key];
          return (
            <Card key={scenario.key} className="data-card" title={<Space><Gauge size={17} />{scenario.title}</Space>}>
              <Space direction="vertical" size={10} style={{ width: '100%' }}>
                <Typography.Text code>{scenario.endpoint}</Typography.Text>
                <Typography.Text strong>{scenario.rule}</Typography.Text>
                <Typography.Text type="secondary">{scenario.detail}</Typography.Text>
                <Button
                  type="primary"
                  icon={<PlayCircle size={16} />}
                  disabled={running !== null}
                  loading={running === scenario.key}
                  onClick={() => run(scenario.key)}
                >执行此场景</Button>
                {result ? <Space><StatusBadge status={result.status} /><span>{result.summary}</span></Space> : null}
              </Space>
            </Card>
          );
        })}
      </div>

      {scenarios.map((scenario) => {
        const result = results[scenario.key];
        if (!result) return null;
        return (
          <Card key={`result-${scenario.key}`} title={`${result.scenario_name} · ${result.run_id}`} className="data-card">
            <Descriptions bordered size="small" column={{ xs: 1, md: 3 }}>
              <Descriptions.Item label="结果"><StatusBadge status={result.status} /></Descriptions.Item>
              <Descriptions.Item label="初始容量">{result.capacity}</Descriptions.Item>
              <Descriptions.Item label="补充速度">每 {result.refill_seconds} 秒 1 个</Descriptions.Item>
              <Descriptions.Item label="突发允许">{result.burst_allowed_count}</Descriptions.Item>
              <Descriptions.Item label="突发限流">{result.burst_limited_count}</Descriptions.Item>
              <Descriptions.Item label="补充后恢复">{result.refill_pass ? '是' : '否'}</Descriptions.Item>
            </Descriptions>
            <Table
              style={{ marginTop: 16 }}
              rowKey={(row) => `${row.phase}-${row.request_no}`}
              dataSource={result.attempts}
              pagination={{ pageSize: 20, showSizeChanger: true }}
              size="small"
              columns={[
                { title: '#', dataIndex: 'request_no', width: 65 },
                { title: '阶段', dataIndex: 'phase', width: 90, render: (value) => <Tag color={value === 'refill' ? 'blue' : 'default'}>{value === 'refill' ? '补充验证' : '瞬时突发'}</Tag> },
                { title: 'HTTP', dataIndex: 'http_status', width: 80 },
                { title: '业务码', dataIndex: 'business_code', width: 130, render: (value) => value ?? '-' },
                { title: '限流', dataIndex: 'limited', width: 100, render: (value, row) => <Tag color={value ? 'error' : row.account_locked ? 'warning' : 'success'}>{value ? '限流' : row.account_locked ? '账号锁定' : '未限流'}</Tag> },
                { title: 'Retry-After', dataIndex: 'retry_after', width: 110, render: (value) => value ?? '-' },
                { title: 'Remaining', dataIndex: 'rate_limit_remaining', width: 105, render: (value) => value ?? '-' },
                { title: '耗时 ms', dataIndex: 'duration_ms', width: 90 },
                { title: '脱敏响应', dataIndex: 'message', ellipsis: true },
                { title: '时间', dataIndex: 'timestamp', width: 205 },
              ]}
            />
          </Card>
        );
      })}
    </Space>
  );
}
