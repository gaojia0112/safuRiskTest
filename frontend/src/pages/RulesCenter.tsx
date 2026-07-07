import { App, Button, Card, Col, Drawer, Input, Row, Select, Space, Table, Tag, Typography } from 'antd';
import { AlertTriangle, Braces, FlaskConical, GitCompareArrows, Scale3d, SlidersHorizontal } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { api } from '../api/client';
import type { CompareRuleDefinition, CompareRulePreview, MetricDefinition } from '../api/types';
import { JsonBlock } from '../components/JsonBlock';
import { StatusBadge } from '../components/StatusBadge';

export default function RulesCenter() {
  const { message } = App.useApp();
  const [rules, setRules] = useState<CompareRuleDefinition[]>([]);
  const [metrics, setMetrics] = useState<MetricDefinition[]>([]);
  const [selected, setSelected] = useState<CompareRuleDefinition | null>(null);
  const [type, setType] = useState('ALL');
  const [keyword, setKeyword] = useState('');
  const [loading, setLoading] = useState(true);
  const [preview, setPreview] = useState<CompareRulePreview | null>(null);
  const [previewing, setPreviewing] = useState(false);

  useEffect(() => {
    Promise.all([api.compareRules(), api.metrics()])
      .then(([ruleData, metricData]) => {
        setRules(ruleData);
        setMetrics(metricData);
      })
      .finally(() => setLoading(false));
  }, []);

  const types = useMemo(() => Array.from(new Set(rules.map((rule) => rule.rule_type))), [rules]);
  const filtered = useMemo(() => filterRules(rules, type, keyword), [rules, type, keyword]);

  const runPreview = async (rule: CompareRuleDefinition) => {
    setPreviewing(true);
    try {
      const result = await api.previewCompareRule(rule.id);
      setPreview(result);
      message.success(`预览完成：${result.status}`);
    } catch (error) {
      message.error(error instanceof Error ? error.message : '规则预览失败');
    } finally {
      setPreviewing(false);
    }
  };

  return (
    <Space direction="vertical" size={18} className="page">
      <div className="page-heading">
        <div>
          <div className="page-kicker">
            <GitCompareArrows size={14} />
            Rule Registry
          </div>
          <Typography.Title level={2}>规则中心</Typography.Title>
          <Typography.Text type="secondary">管理对齐方式、阈值、缺失策略、严重级别和复用关系。</Typography.Text>
        </div>
      </div>

      <Row gutter={[16, 16]}>
        <Col xs={12} lg={6}><RuleMetric title="规则" value={rules.length} icon={<Scale3d size={18} />} /></Col>
        <Col xs={12} lg={6}><RuleMetric title="类型" value={types.length} icon={<Braces size={18} />} /></Col>
        <Col xs={12} lg={6}><RuleMetric title="绑定指标" value={metrics.filter((metric) => arrayFrom(metric.compare_rule_ids).length).length} icon={<SlidersHorizontal size={18} />} /></Col>
        <Col xs={12} lg={6}><RuleMetric title="告警策略" value={rules.filter((rule) => Object.keys(rule.severity_policy || {}).length).length} icon={<AlertTriangle size={18} />} /></Col>
      </Row>

      <Card className="data-card">
        <div className="data-card-header">
          <div>
            <h3>Compare Policies</h3>
            <span>规则可以被多个指标复用，runner 按 rule type 分发到对应比较引擎</span>
          </div>
          <div className="catalog-filter">
            <Input.Search allowClear placeholder="搜索 rule / description" value={keyword} onChange={(event) => setKeyword(event.target.value)} />
            <Select
              value={type}
              onChange={setType}
              options={[
                { label: '全部类型', value: 'ALL' },
                ...types.map((item) => ({ label: item, value: item })),
              ]}
            />
          </div>
        </div>
        <div className="table-wrap">
          <Table
            rowKey="id"
            loading={loading}
            dataSource={filtered}
            pagination={{ pageSize: 10 }}
            onRow={(record) => ({
              onClick: () => {
                setSelected(record);
                setPreview(null);
              },
            })}
            columns={[
              { title: '规则', dataIndex: 'name', render: (value, row) => <NameCell title={value} meta={row.id} /> },
              { title: '类型', dataIndex: 'rule_type', render: (value) => <Tag color="blue">{value}</Tag> },
              { title: '描述', dataIndex: 'description', ellipsis: true },
              { title: '绑定指标', render: (_, row) => metricTitlesForRule(row, metrics).join(', ') || '-' },
              { title: 'Tags', dataIndex: 'tags', render: (tags) => tagList(tags).map((tag) => <Tag key={tag}>{tag}</Tag>) },
            ]}
          />
        </div>
      </Card>

      <Drawer
        width={860}
        title={selected?.name}
        open={Boolean(selected)}
        onClose={() => {
          setSelected(null);
          setPreview(null);
        }}
      >
        {selected ? (
          <Space direction="vertical" size={16} className="page">
            <div className="drawer-summary">
              <SummaryItem label="Type" value={selected.rule_type} />
              <SummaryItem label="Metrics" value={metricTitlesForRule(selected, metrics).length} />
              <SummaryItem label="Config Keys" value={Object.keys(selected.config || {}).length} />
              <SummaryItem label="Policy Keys" value={Object.keys(selected.severity_policy || {}).length} />
            </div>
            <Card className="rule-preview-card">
              <div className="section-heading">
                <div>
                  <h3>Rule Dry Run</h3>
                  <span>用内置样本验证规则阈值、缺失策略和异常输出</span>
                </div>
                <Button icon={<FlaskConical size={15} />} loading={previewing} onClick={() => runPreview(selected)}>
                  运行预览
                </Button>
              </div>
              {preview ? (
                <Space direction="vertical" size={12} className="page">
                  <div className="drawer-summary">
                    <SummaryItem label="Result" value={<StatusBadge status={preview.status} />} />
                    <SummaryItem label="Details" value={preview.detail_count} />
                    <SummaryItem label="Rule Type" value={<span className="compact-value">{preview.rule_type}</span>} />
                    <SummaryItem label="Max Diff" value={formatPreviewNumber(preview.summary.max_abs_diff)} />
                  </div>
                  <div className="table-wrap">
                    <Table
                      rowKey={(row) => String(row._row_key)}
                      size="small"
                      pagination={false}
                      dataSource={preview.details.slice(0, 8).map((detail, index) => ({
                        ...detail,
                        _row_key: `${detail.target_id || 'preview'}-${detail.status || 'row'}-${detail.time ?? 'na'}-${detail.abs_diff ?? 'na'}-${index}`,
                      }))}
                      columns={[
                        { title: 'Status', dataIndex: 'status', render: (value) => <StatusBadge status={String(value || 'UNKNOWN')} /> },
                        { title: 'Severity', dataIndex: 'severity' },
                        { title: 'Left', dataIndex: 'left_value', render: formatPreviewNumber },
                        { title: 'Right', dataIndex: 'right_value', render: formatPreviewNumber },
                        { title: 'Abs Diff', dataIndex: 'abs_diff', render: formatPreviewNumber },
                        { title: 'Flags', dataIndex: 'flags', render: (flags) => <span className="flag-text-cell">{Array.isArray(flags) ? flags.join(', ') : '-'}</span> },
                      ]}
                    />
                  </div>
                </Space>
              ) : (
                <div className="rule-preview-empty">点击运行预览，查看规则如何判定样本数据。</div>
              )}
            </Card>
            <JsonBlock value={selected} />
          </Space>
        ) : null}
      </Drawer>
    </Space>
  );
}

function filterRules(rules: CompareRuleDefinition[], type: string, keyword: string) {
  const text = keyword.trim().toLowerCase();
  return rules.filter((rule) => {
    const typeMatch = type === 'ALL' || rule.rule_type === type;
    const haystack = `${rule.id} ${rule.name} ${rule.rule_type} ${rule.description}`.toLowerCase();
    return typeMatch && (!text || haystack.includes(text));
  });
}

function metricTitlesForRule(rule: CompareRuleDefinition, metrics: MetricDefinition[]) {
  return metrics
    .filter((metric) => arrayFrom(metric.compare_rule_ids).some((ruleId) => String(ruleId) === rule.id))
    .map((metric) => metric.title);
}

function arrayFrom(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function tagList(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

function formatPreviewNumber(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  const numberValue = Number(value);
  return Number.isFinite(numberValue) ? numberValue.toFixed(4) : String(value);
}

function NameCell({ title, meta }: { title: string; meta: string }) {
  return (
    <div className="run-id-cell">
      <strong>{title}</strong>
      <span>{meta}</span>
    </div>
  );
}

function RuleMetric({ title, value, icon }: { title: string; value: number; icon: ReactNode }) {
  return (
    <Card className="metric-card metric-teal">
      <div className="metric-body">
        <div className="metric-title">
          <span>{title}</span>
          <span className="metric-icon">{icon}</span>
        </div>
        <div>
          <div className="metric-value">{value}</div>
          <div className="metric-note">policy</div>
        </div>
      </div>
    </Card>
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
