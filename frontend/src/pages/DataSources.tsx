import { Card, Col, Drawer, Input, Row, Select, Space, Table, Tag, Typography } from 'antd';
import { Cable, DatabaseZap, Globe2, KeyRound, ServerCog } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { api } from '../api/client';
import type { DataSourceDefinition, MetricDefinition } from '../api/types';
import { JsonBlock } from '../components/JsonBlock';
import { StatusBadge } from '../components/StatusBadge';

export default function DataSources() {
  const [sources, setSources] = useState<DataSourceDefinition[]>([]);
  const [metrics, setMetrics] = useState<MetricDefinition[]>([]);
  const [selected, setSelected] = useState<DataSourceDefinition | null>(null);
  const [status, setStatus] = useState('ALL');
  const [keyword, setKeyword] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([api.dataSources(), api.metrics()])
      .then(([sourceData, metricData]) => {
        setSources(sourceData);
        setMetrics(metricData);
      })
      .finally(() => setLoading(false));
  }, []);

  const filtered = useMemo(
    () => filterSources(sources, status, keyword),
    [sources, status, keyword],
  );

  return (
    <Space direction="vertical" size={18} className="page">
      <div className="page-heading">
        <div>
          <div className="page-kicker">
            <DatabaseZap size={14} />
            Source Registry
          </div>
          <Typography.Title level={2}>数据源中心</Typography.Title>
          <Typography.Text type="secondary">统一管理 HTTP、SQL、静态样本和未来消息流数据源。</Typography.Text>
        </div>
      </div>

      <Row gutter={[16, 16]}>
        <Col xs={12} lg={6}><SourceMetric title="数据源" value={sources.length} icon={<DatabaseZap size={18} />} /></Col>
        <Col xs={12} lg={6}><SourceMetric title="Active" value={sources.filter((item) => item.status === 'ACTIVE').length} icon={<Cable size={18} />} /></Col>
        <Col xs={12} lg={6}><SourceMetric title="系统" value={new Set(sources.map((item) => item.system)).size} icon={<ServerCog size={18} />} /></Col>
        <Col xs={12} lg={6}><SourceMetric title="绑定指标" value={metrics.length} icon={<Globe2 size={18} />} /></Col>
      </Row>

      <Card className="connector-health-card">
        <div className="section-heading">
          <div>
            <h3>Connector Health</h3>
            <span>按连接器类型查看可运行状态、设计态和指标覆盖</span>
          </div>
          <Cable size={18} color="#2567e8" />
        </div>
        <div className="connector-grid">
          {connectorGroups(sources, metrics).map((group) => (
            <div className="connector-tile" key={group.type}>
              <div className="connector-tile-head">
                <strong>{group.type}</strong>
                <StatusBadge status={group.active ? 'ACTIVE' : 'DESIGNED'} />
              </div>
              <div className="connector-stats">
                <span><b>{group.total}</b> sources</span>
                <span><b>{group.active}</b> active</span>
                <span><b>{group.metrics}</b> metrics</span>
              </div>
              <div className="connector-meter">
                <span style={{ width: `${group.total ? (group.active / group.total) * 100 : 0}%` }} />
              </div>
            </div>
          ))}
        </div>
      </Card>

      <Card className="data-card">
        <div className="data-card-header">
          <div>
            <h3>Source Inventory</h3>
            <span>每个 source 声明系统、连接方式、凭证引用、支持的指标和执行配置</span>
          </div>
          <div className="catalog-filter">
            <Input.Search allowClear placeholder="搜索 source / system / endpoint" value={keyword} onChange={(event) => setKeyword(event.target.value)} />
            <Select
              value={status}
              onChange={setStatus}
              options={[
                { label: '全部状态', value: 'ALL' },
                { label: 'ACTIVE', value: 'ACTIVE' },
                { label: 'DESIGNED', value: 'DESIGNED' },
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
            onRow={(record) => ({ onClick: () => setSelected(record) })}
            columns={[
              { title: '数据源', dataIndex: 'name', render: (value, row) => <NameCell title={value} meta={row.id} /> },
              { title: '系统', dataIndex: 'system' },
              { title: '类型', dataIndex: 'source_type', render: (value) => <Tag>{value}</Tag> },
              { title: '环境', dataIndex: 'environment' },
              { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={value} /> },
              { title: '凭证', dataIndex: 'credential_ref', render: (value) => value ? <span className="muted-cell"><KeyRound size={13} /> {value}</span> : '-' },
              { title: 'Endpoint', dataIndex: 'endpoint', ellipsis: true },
              { title: '指标', render: (_, row) => metricTitlesForSource(row, metrics).join(', ') || '-' },
            ]}
          />
        </div>
      </Card>

      <Drawer
        width={720}
        title={selected?.name}
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
      >
        {selected ? (
          <Space direction="vertical" size={16} className="page">
            <div className="drawer-summary">
              <SummaryItem label="System" value={selected.system} />
              <SummaryItem label="Type" value={selected.source_type} />
              <SummaryItem label="Status" value={<StatusBadge status={selected.status} />} />
              <SummaryItem label="Metrics" value={metricTitlesForSource(selected, metrics).length || 0} />
            </div>
            <JsonBlock value={selected} />
          </Space>
        ) : null}
      </Drawer>
    </Space>
  );
}

function filterSources(sources: DataSourceDefinition[], status: string, keyword: string) {
  const text = keyword.trim().toLowerCase();
  return sources.filter((source) => {
    const statusMatch = status === 'ALL' || source.status === status;
    const haystack = `${source.id} ${source.name} ${source.system} ${source.source_type} ${source.endpoint || ''}`.toLowerCase();
    return statusMatch && (!text || haystack.includes(text));
  });
}

function metricTitlesForSource(source: DataSourceDefinition, metrics: MetricDefinition[]) {
  return metrics
    .filter((metric) => arrayFrom(metric.datasets).some((dataset) => String(dataset.source_id) === source.id))
    .map((metric) => metric.title);
}

function connectorGroups(sources: DataSourceDefinition[], metrics: MetricDefinition[]) {
  const groups = new Map<string, { type: string; total: number; active: number; metrics: number }>();
  for (const source of sources) {
    const key = source.source_type;
    const group = groups.get(key) || { type: key, total: 0, active: 0, metrics: 0 };
    group.total += 1;
    if (source.status === 'ACTIVE') group.active += 1;
    group.metrics += metricTitlesForSource(source, metrics).length;
    groups.set(key, group);
  }
  return Array.from(groups.values()).sort((a, b) => b.total - a.total || a.type.localeCompare(b.type));
}

function arrayFrom(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? value as Array<Record<string, unknown>> : [];
}

function NameCell({ title, meta }: { title: string; meta: string }) {
  return (
    <div className="run-id-cell">
      <strong>{title}</strong>
      <span>{meta}</span>
    </div>
  );
}

function SourceMetric({ title, value, icon }: { title: string; value: number; icon: ReactNode }) {
  return (
    <Card className="metric-card metric-info">
      <div className="metric-body">
        <div className="metric-title">
          <span>{title}</span>
          <span className="metric-icon">{icon}</span>
        </div>
        <div>
          <div className="metric-value">{value}</div>
          <div className="metric-note">registry</div>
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
