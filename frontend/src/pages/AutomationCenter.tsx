import { App, Button, Card, Col, Drawer, Row, Space, Table, Tag, Typography } from 'antd';
import { Bot, CheckCircle2, FlaskConical, GitBranch, PlayCircle, RadioTower, Workflow, Zap } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { api } from '../api/client';
import type { AutomationDefinition, AutomationExecution, AutomationPreview } from '../api/types';
import { JsonBlock } from '../components/JsonBlock';
import { StatusBadge } from '../components/StatusBadge';

export default function AutomationCenter() {
  const { message } = App.useApp();
  const [automations, setAutomations] = useState<AutomationDefinition[]>([]);
  const [executions, setExecutions] = useState<AutomationExecution[]>([]);
  const [selected, setSelected] = useState<AutomationDefinition | null>(null);
  const [preview, setPreview] = useState<AutomationPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const [automationData, executionData] = await Promise.all([api.automations(), api.automationExecutions()]);
      setAutomations(automationData);
      setExecutions(executionData);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const stats = useMemo(() => ({
    total: automations.length,
    enabled: automations.filter((item) => item.enabled).length,
    matched: executions.filter((item) => item.matched).length,
    executed: executions.length,
  }), [automations, executions]);

  const runPreview = async (automation: AutomationDefinition) => {
    setPreviewing(true);
    try {
      const result = await api.previewAutomation(automation.id);
      setPreview(result);
      message.success(result.matched ? '预览命中' : '预览未命中');
    } catch (error) {
      message.error(error instanceof Error ? error.message : '预览失败');
    } finally {
      setPreviewing(false);
    }
  };

  const toggle = async (automation: AutomationDefinition) => {
    try {
      await api.saveAutomation({ ...automation, enabled: !automation.enabled });
      message.success(!automation.enabled ? '已启用' : '已停用');
      await load();
    } catch (error) {
      message.error(error instanceof Error ? error.message : '保存失败');
    }
  };

  return (
    <Space direction="vertical" size={18} className="page">
      <section className="hero-panel automation-hero">
        <div className="hero-layout">
          <div>
            <div className="page-kicker">
              <Bot size={14} />
              Condition Action Automation
            </div>
            <h1 className="hero-title">Automation 中心</h1>
            <div className="hero-copy">
              用 Zendesk 式 WHEN / IF / THEN 管理自动处理程序。Run 完成后，系统按条件命中 Automation，再执行创建 Incident、设置级别、通知和生成报表等动作。
            </div>
          </div>
          <div className="hero-command">
            <div className="command-tile">
              <strong>WHEN</strong>
              <span>run_completed、schedule、webhook、data arrival</span>
            </div>
            <div className="command-tile">
              <strong>IF</strong>
              <span>metric、target、run、finding、incident 条件组</span>
            </div>
            <div className="command-tile">
              <strong>THEN</strong>
              <span>incident、severity、notify、report、suppress、escalate</span>
            </div>
          </div>
        </div>
      </section>

      <Row gutter={[16, 16]}>
        <Col xs={12} md={6}><AutomationMetric title="Automations" value={stats.total} icon={<Workflow size={18} />} /></Col>
        <Col xs={12} md={6}><AutomationMetric title="Enabled" value={stats.enabled} icon={<CheckCircle2 size={18} />} /></Col>
        <Col xs={12} md={6}><AutomationMetric title="Executions" value={stats.executed} icon={<PlayCircle size={18} />} /></Col>
        <Col xs={12} md={6}><AutomationMetric title="Matched" value={stats.matched} icon={<Zap size={18} />} /></Col>
      </Row>

      <Card className="data-card">
        <div className="data-card-header">
          <div>
            <h3>Automation Programs</h3>
            <span>程序由 Trigger、Condition 组和 Action 列表组成，可以预览最近 run 是否命中</span>
          </div>
        </div>
        <div className="table-wrap">
          <Table
            rowKey="id"
            loading={loading}
            dataSource={automations}
            pagination={false}
            onRow={(record) => ({
              onClick: () => {
                setSelected(record);
                setPreview(null);
              },
            })}
            columns={[
              { title: 'Automation', dataIndex: 'name', render: (value, row) => <NameCell title={value} meta={row.description} /> },
              { title: 'Trigger', dataIndex: 'trigger_type', render: (value) => <Tag color="blue">{value}</Tag> },
              { title: '状态', dataIndex: 'enabled', render: (value) => <StatusBadge status={value ? 'ACTIVE' : 'DESIGNED'} /> },
              { title: 'Priority', dataIndex: 'priority', align: 'right' as const },
              { title: 'Actions', dataIndex: 'actions', align: 'right' as const, render: (value) => actionList(value).length },
              { title: 'Tags', dataIndex: 'tags', render: (tags) => tagList(tags).map((tag) => <Tag key={tag}>{tag}</Tag>) },
              {
                title: '操作',
                render: (_, row) => (
                  <Space>
                    <Button size="small" icon={<FlaskConical size={14} />} onClick={(event) => { event.stopPropagation(); setSelected(row); runPreview(row); }}>预览</Button>
                    <Button size="small" onClick={(event) => { event.stopPropagation(); toggle(row); }}>{row.enabled ? '停用' : '启用'}</Button>
                  </Space>
                ),
              },
            ]}
          />
        </div>
      </Card>

      <Card className="data-card">
        <div className="data-card-header">
          <div>
            <h3>Automation Executions</h3>
            <span>每次 run 完成后都会记录 Automation 是否命中和执行动作</span>
          </div>
        </div>
        <div className="table-wrap">
          <Table
            rowKey="id"
            loading={loading}
            dataSource={executions}
            pagination={{ pageSize: 8 }}
            columns={[
              { title: 'Execution', dataIndex: 'id', render: (value, row) => <NameCell title={value} meta={row.automation_id} /> },
              { title: 'Matched', dataIndex: 'matched', render: (value) => <StatusBadge status={value ? 'PASS' : 'UNKNOWN'} /> },
              { title: 'Status', dataIndex: 'status' },
              { title: 'Monitor', dataIndex: 'monitor_id', ellipsis: true },
              { title: 'Run', dataIndex: 'run_id', ellipsis: true },
              { title: '时间', dataIndex: 'created_at', render: (value) => new Date(value).toLocaleString() },
            ]}
          />
        </div>
      </Card>

      <Drawer
        width={900}
        title={selected?.name}
        open={Boolean(selected)}
        onClose={() => {
          setSelected(null);
          setPreview(null);
        }}
      >
        {selected ? (
          <Space direction="vertical" size={16} className="page">
            <div className="automation-flow">
              <FlowBlock icon={<RadioTower size={16} />} title="WHEN" value={selected.trigger_type} />
              <FlowBlock icon={<GitBranch size={16} />} title="IF" value={conditionSummary(selected.conditions)} />
              <FlowBlock icon={<Zap size={16} />} title="THEN" value={`${actionList(selected.actions).length} actions`} />
            </div>
            <Card className="rule-preview-card">
              <div className="section-heading">
                <div>
                  <h3>Automation Preview</h3>
                  <span>使用最近一次 run 试算条件是否命中，以及将执行哪些动作</span>
                </div>
                <Button icon={<FlaskConical size={15} />} loading={previewing} onClick={() => runPreview(selected)}>
                  运行预览
                </Button>
              </div>
              {preview ? (
                <Space direction="vertical" size={12} className="page">
                  <div className="drawer-summary">
                    <SummaryItem label="Matched" value={<StatusBadge status={preview.matched ? 'PASS' : 'UNKNOWN'} />} />
                    <SummaryItem label="Trigger" value={preview.trigger_type} />
                    <SummaryItem label="Actions" value={preview.planned_actions.length} />
                    <SummaryItem label="Run" value={<span className="compact-value">{String(asRecord(preview.context.run).id || '-')}</span>} />
                  </div>
                  <div className="automation-action-list">
                    {preview.planned_actions.map((action, index) => (
                      <div className="automation-action-item" key={`${action.type}-${index}`}>
                        <strong>{String(action.label || action.type)}</strong>
                        <span>{JSON.stringify(action.payload)}</span>
                      </div>
                    ))}
                  </div>
                </Space>
              ) : (
                <div className="rule-preview-empty">点击运行预览，查看最近 run 是否命中。</div>
              )}
            </Card>
            <Row gutter={[16, 16]}>
              <Col xs={24} xl={12}><Card title="Conditions"><JsonBlock value={selected.conditions} /></Card></Col>
              <Col xs={24} xl={12}><Card title="Actions"><JsonBlock value={selected.actions} /></Card></Col>
            </Row>
          </Space>
        ) : null}
      </Drawer>
    </Space>
  );
}

function AutomationMetric({ title, value, icon }: { title: string; value: number; icon: ReactNode }) {
  return (
    <Card className="metric-card metric-info">
      <div className="metric-body">
        <div className="metric-title">
          <span>{title}</span>
          <span className="metric-icon">{icon}</span>
        </div>
        <div>
          <div className="metric-value">{value}</div>
          <div className="metric-note">automation</div>
        </div>
      </div>
    </Card>
  );
}

function FlowBlock({ icon, title, value }: { icon: ReactNode; title: string; value: string }) {
  return (
    <div className="automation-flow-block">
      <span>{icon}</span>
      <strong>{title}</strong>
      <em>{value}</em>
    </div>
  );
}

function SummaryItem({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="summary-tile">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function NameCell({ title, meta }: { title: string; meta: string }) {
  return (
    <div className="run-id-cell">
      <strong>{title}</strong>
      <span>{meta}</span>
    </div>
  );
}

function actionList(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? value as Array<Record<string, unknown>> : value && typeof value === 'object' ? [value as Record<string, unknown>] : [];
}

function tagList(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

function conditionSummary(value: unknown): string {
  const record = asRecord(value);
  const conditions = Array.isArray(record.conditions) ? record.conditions.length : 0;
  return `${String(record.operator || 'ALL')} · ${conditions} conditions`;
}

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return value as Record<string, unknown>;
}
