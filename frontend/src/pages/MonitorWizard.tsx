import { App, Button, Card, Col, Input, Row, Select, Space, Steps, Table, Tag, Typography } from 'antd';
import { CheckCircle2, DatabaseZap, GitBranch, GitCompareArrows, Play, RadioTower, Rocket, Workflow } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import type { AutomationDefinition, CompareRuleDefinition, DataSourceDefinition, MetricDefinition, Monitor } from '../api/types';
import { JsonBlock } from '../components/JsonBlock';
import { StatusBadge } from '../components/StatusBadge';

export default function MonitorWizard() {
  const { message } = App.useApp();
  const navigate = useNavigate();
  const [metrics, setMetrics] = useState<MetricDefinition[]>([]);
  const [sources, setSources] = useState<DataSourceDefinition[]>([]);
  const [rules, setRules] = useState<CompareRuleDefinition[]>([]);
  const [monitors, setMonitors] = useState<Monitor[]>([]);
  const [automations, setAutomations] = useState<AutomationDefinition[]>([]);
  const [selectedMetricId, setSelectedMetricId] = useState<string>('');
  const [title, setTitle] = useState('业务一致性监控');
  const [owner, setOwner] = useState('risk-data-quality');
  const [targetMode, setTargetMode] = useState('static');
  const [selectedAutomationIds, setSelectedAutomationIds] = useState<string[]>([]);
  const [current, setCurrent] = useState(0);
  const [publishing, setPublishing] = useState(false);

  useEffect(() => {
    Promise.all([api.metrics(), api.dataSources(), api.compareRules(), api.monitors(), api.automations()]).then(
      ([metricData, sourceData, ruleData, monitorData, automationData]) => {
        setMetrics(metricData);
        setSources(sourceData);
        setRules(ruleData);
        setMonitors(monitorData);
        setAutomations(automationData);
        const firstMetric = metricData.find((metric) => metric.status === 'ACTIVE') || metricData[0];
        if (firstMetric) {
          setSelectedMetricId(firstMetric.id);
          setTitle(`${firstMetric.title}监控`);
        }
        setSelectedAutomationIds(automationData.filter((item) => item.enabled).map((item) => item.id));
      },
    );
  }, []);

  const selectedMetric = metrics.find((metric) => metric.id === selectedMetricId) || null;
  const templateMonitor = monitors.find((monitor) => monitorMetricId(monitor) === selectedMetricId) || null;
  const metricSources = sources.filter((source) => sourceIdsForMetric(selectedMetric).includes(source.id));
  const metricRules = rules.filter((rule) => stringList(selectedMetric?.compare_rule_ids).includes(rule.id));
  const selectedAutomations = automations.filter((automation) => selectedAutomationIds.includes(automation.id));
  const publishReady = Boolean(selectedMetric && templateMonitor && metricSources.length && metricRules.length);
  const generatedMonitor = useMemo(
    () => buildMonitorDraft({ selectedMetric, templateMonitor, title, owner, targetMode, selectedAutomations }),
    [selectedMetric, templateMonitor, title, owner, targetMode, selectedAutomations],
  );

  const publish = async () => {
    if (!generatedMonitor) return;
    setPublishing(true);
    try {
      const created = await api.saveMonitor(generatedMonitor);
      message.success('监控已发布');
      navigate(`/monitors/${created.id}`);
    } catch (error) {
      message.error(error instanceof Error ? error.message : '发布失败');
    } finally {
      setPublishing(false);
    }
  };

  return (
    <Space direction="vertical" size={18} className="page">
      <section className="hero-panel wizard-hero">
        <div className="hero-layout">
          <div>
            <div className="page-kicker">
              <Rocket size={14} />
              Guided Monitor Builder
            </div>
            <h1 className="hero-title">监控向导</h1>
            <div className="hero-copy">
              按 SOP 创建一条可运行的监控：选择指标、确认数据源、定义目标范围、绑定规则和 Automation，最后发布成真实 monitor。
            </div>
          </div>
          <div className="hero-command">
            <div className="command-tile">
              <strong>Metric First</strong>
              <span>从业务指标开始，不从脚本或接口开始</span>
            </div>
            <div className="command-tile">
              <strong>Condition Action</strong>
              <span>异常后由 Automation 自动创建 incident 和报表</span>
            </div>
            <div className="command-tile">
              <strong>Publishable</strong>
              <span>完成后生成 monitor，可运行、可追踪、可复盘</span>
            </div>
          </div>
        </div>
      </section>

      <Card className="wizard-shell">
        <Steps
          current={current}
          onChange={setCurrent}
          items={[
            { title: '指标', description: '选择模板' },
            { title: '数据源', description: '确认左右数据集' },
            { title: '目标范围', description: '账户/币种/产品' },
            { title: '规则', description: '阈值与缺失策略' },
            { title: 'Automation', description: '异常后动作' },
            { title: '发布', description: '生成 Monitor' },
          ]}
        />
      </Card>

      {current === 0 ? (
        <WizardSection
          icon={<RadioTower size={18} />}
          title="选择要监控的指标"
          subtitle="指标决定数据模型、维度、规则类型和默认报表视图。"
        >
          <Row gutter={[16, 16]}>
            <Col xs={24} lg={9}>
              <Card className="wizard-control-card">
                <Space direction="vertical" size={14} className="page">
                  <Select
                    value={selectedMetricId}
                    onChange={(value) => {
                      setSelectedMetricId(value);
                      const metric = metrics.find((item) => item.id === value);
                      if (metric) setTitle(`${metric.title}监控`);
                    }}
                    options={metrics.map((metric) => ({ value: metric.id, label: metric.title }))}
                  />
                  <Input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="监控名称" />
                  <Input value={owner} onChange={(event) => setOwner(event.target.value)} placeholder="负责人" />
                </Space>
              </Card>
            </Col>
            <Col xs={24} lg={15}>
              <Card>
                {selectedMetric ? <MetricReadiness metric={selectedMetric} templateMonitor={templateMonitor} /> : null}
              </Card>
            </Col>
          </Row>
        </WizardSection>
      ) : null}

      {current === 1 ? (
        <WizardSection icon={<DatabaseZap size={18} />} title="确认数据源" subtitle="监控必须明确左右数据源和 record type。">
          <Table
            rowKey="id"
            dataSource={metricSources}
            pagination={false}
            columns={[
              { title: '数据源', dataIndex: 'name', render: (value, row) => <NameCell title={value} meta={row.id} /> },
              { title: '系统', dataIndex: 'system' },
              { title: '类型', dataIndex: 'source_type', render: (value) => <Tag>{value}</Tag> },
              { title: '环境', dataIndex: 'environment' },
              { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={value} /> },
            ]}
          />
        </WizardSection>
      ) : null}

      {current === 2 ? (
        <WizardSection icon={<GitBranch size={18} />} title="选择目标范围策略" subtitle="当前可发布 static 目标；HTTP/SQL 账户来源已在 schema 中预留。">
          <Row gutter={[16, 16]}>
            {[
              { value: 'static', title: 'Static Source', copy: '当前启用，适合试点账户、样本账户和临时名单。' },
              { value: 'http', title: 'HTTP Registry', copy: '后续接账户服务接口，支持分页、筛选、增量刷新。' },
              { value: 'sql', title: 'SQL Registry', copy: '后续接业务库或数仓账户表，支持只读查询。' },
            ].map((item) => (
              <Col xs={24} md={8} key={item.value}>
                <button className={`wizard-choice ${targetMode === item.value ? 'active' : ''}`} onClick={() => setTargetMode(item.value)}>
                  <strong>{item.title}</strong>
                  <span>{item.copy}</span>
                </button>
              </Col>
            ))}
          </Row>
          <Card className="wizard-json-card">
            <JsonBlock value={(templateMonitor?.schema_definition || {})['target_resolution'] || {}} />
          </Card>
        </WizardSection>
      ) : null}

      {current === 3 ? (
        <WizardSection icon={<GitCompareArrows size={18} />} title="确认对比规则" subtitle="规则定义如何对齐、阈值如何判定、缺失如何处理。">
          <Row gutter={[16, 16]}>
            {metricRules.map((rule) => (
              <Col xs={24} xl={12} key={rule.id}>
                <Card>
                  <NameCell title={rule.name} meta={rule.rule_type} />
                  <Typography.Paragraph type="secondary" style={{ marginTop: 10 }}>{rule.description}</Typography.Paragraph>
                  <JsonBlock value={rule.config} />
                </Card>
              </Col>
            ))}
          </Row>
        </WizardSection>
      ) : null}

      {current === 4 ? (
        <WizardSection icon={<Workflow size={18} />} title="绑定 Automation" subtitle="Automation 决定异常后自动创建 incident、通知、报表和升级策略。">
          <Select
            mode="multiple"
            value={selectedAutomationIds}
            onChange={setSelectedAutomationIds}
            className="wizard-wide-select"
            options={automations.map((automation) => ({ value: automation.id, label: automation.name }))}
          />
          <div className="automation-mini-grid">
            {selectedAutomations.map((automation) => (
              <div className="automation-mini-card" key={automation.id}>
                <strong>{automation.name}</strong>
                <span>{automation.description}</span>
                <em>{automation.trigger_type} · priority {automation.priority}</em>
              </div>
            ))}
          </div>
        </WizardSection>
      ) : null}

      {current === 5 ? (
        <WizardSection icon={<CheckCircle2 size={18} />} title="Review & Publish" subtitle="检查配置完整性，发布后会生成真实 monitor。">
          <Row gutter={[16, 16]}>
            <Col xs={24} xl={10}>
              <div className="wizard-readiness-list">
                <ReadinessItem label="Metric" ok={Boolean(selectedMetric)} value={selectedMetric?.title || '-'} />
                <ReadinessItem label="Template Monitor" ok={Boolean(templateMonitor)} value={templateMonitor?.title || '-'} />
                <ReadinessItem label="Data Sources" ok={metricSources.length > 0} value={`${metricSources.length}`} />
                <ReadinessItem label="Compare Rules" ok={metricRules.length > 0} value={`${metricRules.length}`} />
                <ReadinessItem label="Automations" ok={selectedAutomations.length > 0} value={`${selectedAutomations.length}`} />
              </div>
              <Button type="primary" size="large" icon={<Rocket size={16} />} disabled={!publishReady} loading={publishing} onClick={publish}>
                发布 Monitor
              </Button>
            </Col>
            <Col xs={24} xl={14}>
              <JsonBlock value={generatedMonitor || {}} />
            </Col>
          </Row>
        </WizardSection>
      ) : null}

      <div className="wizard-footer-actions">
        <Button disabled={current === 0} onClick={() => setCurrent((value) => Math.max(0, value - 1))}>上一步</Button>
        <Button type="primary" disabled={current === 5} onClick={() => setCurrent((value) => Math.min(5, value + 1))}>下一步</Button>
      </div>
    </Space>
  );
}

function WizardSection({ icon, title, subtitle, children }: { icon: ReactNode; title: string; subtitle: string; children: ReactNode }) {
  return (
    <Card className="wizard-section">
      <div className="section-heading">
        <div>
          <h3>{title}</h3>
          <span>{subtitle}</span>
        </div>
        <span className="wizard-section-icon">{icon}</span>
      </div>
      <div className="wizard-section-body">{children}</div>
    </Card>
  );
}

function MetricReadiness({ metric, templateMonitor }: { metric: MetricDefinition; templateMonitor: Monitor | null }) {
  return (
    <Space direction="vertical" size={12} className="page">
      <div className="page-kicker">{metric.domain}</div>
      <Typography.Title level={3} style={{ margin: 0 }}>{metric.title}</Typography.Title>
      <Typography.Text type="secondary">{metric.description}</Typography.Text>
      <div className="metric-tags">
        {stringList(metric.tags).map((tag) => <Tag key={tag}>{tag}</Tag>)}
      </div>
      <div className="wizard-readiness-list">
        <ReadinessItem label="Metric Status" ok={metric.status === 'ACTIVE'} value={metric.status} />
        <ReadinessItem label="Template Monitor" ok={Boolean(templateMonitor)} value={templateMonitor?.title || '未配置'} />
        <ReadinessItem label="Dimensions" ok={stringList(metric.dimensions).length > 0} value={`${stringList(metric.dimensions).length}`} />
      </div>
    </Space>
  );
}

function ReadinessItem({ label, ok, value }: { label: string; ok: boolean; value: string }) {
  return (
    <div className={`wizard-readiness-item ${ok ? 'ok' : 'blocked'}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <StatusBadge status={ok ? 'PASS' : 'WARN'} />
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

function buildMonitorDraft({
  selectedMetric,
  templateMonitor,
  title,
  owner,
  targetMode,
  selectedAutomations,
}: {
  selectedMetric: MetricDefinition | null;
  templateMonitor: Monitor | null;
  title: string;
  owner: string;
  targetMode: string;
  selectedAutomations: AutomationDefinition[];
}): Monitor | null {
  if (!selectedMetric || !templateMonitor) return null;
  const suffix = Date.now().toString(36);
  const schemaDefinition = JSON.parse(JSON.stringify(templateMonitor.schema_definition || {}));
  const targetResolution = asRecord(schemaDefinition.target_resolution);
  const sources = targetResolution.sources;
  if (Array.isArray(sources)) {
    targetResolution.sources = sources.map((source: Record<string, unknown>) => ({
      ...source,
      enabled: String(source.type || 'static') === targetMode,
    }));
    const updatedSources = targetResolution.sources as Array<Record<string, unknown>>;
    if (!updatedSources.some((source) => source.enabled)) {
      targetResolution.sources = updatedSources.map((source, index) => ({ ...source, enabled: index === 0 }));
    }
  }
  schemaDefinition.target_resolution = targetResolution;
  schemaDefinition.automation_ids = selectedAutomations.map((automation) => automation.id);
  return {
    ...templateMonitor,
    id: `monitor_${selectedMetric.name}_${suffix}`,
    name: `${selectedMetric.name}_${suffix}`,
    title,
    owner,
    status: 'UNKNOWN',
    enabled: true,
    tags: Array.from(new Set([...stringList(templateMonitor.tags), 'wizard-created'])),
    schema_definition: schemaDefinition,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  };
}

function monitorMetricId(monitor: Monitor) {
  return String((monitor.schema_definition || {}).metric_id || '');
}

function sourceIdsForMetric(metric: MetricDefinition | null) {
  return arrayFrom(metric?.datasets).map((dataset) => String(dataset.source_id)).filter(Boolean);
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

function arrayFrom(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? value as Array<Record<string, unknown>> : [];
}

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return value as Record<string, unknown>;
}
