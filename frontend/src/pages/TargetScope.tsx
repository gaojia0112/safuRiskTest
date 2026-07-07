import { Card, Col, Drawer, Input, Row, Select, Space, Table, Tag, Typography } from 'antd';
import { Boxes, Compass, DatabaseZap, Gauge, Layers3, LocateFixed, RadioTower, UsersRound } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { TargetInventoryOverview } from '../api/types';
import { JsonBlock } from '../components/JsonBlock';
import { StatusBadge } from '../components/StatusBadge';

type TargetRow = Record<string, unknown>;

export default function TargetScope() {
  const [overview, setOverview] = useState<TargetInventoryOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [metric, setMetric] = useState('ALL');
  const [status, setStatus] = useState('ALL');
  const [sourceType, setSourceType] = useState('ALL');
  const [keyword, setKeyword] = useState('');
  const [selected, setSelected] = useState<TargetRow | null>(null);

  useEffect(() => {
    api.targetOverview()
      .then(setOverview)
      .finally(() => setLoading(false));
  }, []);

  const targets = useMemo(() => overview?.targets || [], [overview]);
  const filteredTargets = useMemo(
    () => filterTargets(targets, { metric, status, sourceType, keyword }),
    [targets, metric, status, sourceType, keyword],
  );
  const metricOptions = useMemo(() => uniqueOptions(targets, 'metric_title'), [targets]);
  const statusOptions = useMemo(() => uniqueOptions(targets, 'status'), [targets]);
  const sourceTypeOptions = useMemo(() => uniqueOptions(targets, 'source_type'), [targets]);
  const rollups = overview?.rollups || {};

  return (
    <Space direction="vertical" size={18} className="page">
      <section className="hero-panel scope-hero">
        <div className="hero-layout">
          <div>
            <div className="page-kicker">
              <LocateFixed size={14} />
              Target Scope
            </div>
            <h1 className="hero-title">目标池</h1>
            <div className="hero-copy">
              把所有指标下的账户、币种、server、产品和来源统一纳入监控范围管理。无论目标来自静态配置、账户接口还是数据库，最终都会落到标准 target schema。
            </div>
          </div>
          <div className="hero-command">
            <div className="command-tile">
              <strong>Multi Account</strong>
              <span>一个 monitor 可以覆盖一组账户、钱包、币种或产品</span>
            </div>
            <div className="command-tile">
              <strong>Source Strategy</strong>
              <span>支持 static、HTTP registry、SQL registry 等目标来源</span>
            </div>
            <div className="command-tile">
              <strong>Run Overlay</strong>
              <span>目标定义叠加最近运行结果，直接看到状态与偏差</span>
            </div>
          </div>
        </div>
      </section>

      <Row gutter={[16, 16]}>
        <Col xs={12} md={8} xl={4}>
          <ScopeMetric icon={<UsersRound size={18} />} title="Targets" value={overview?.total_targets || 0} note="resolved scope" />
        </Col>
        <Col xs={12} md={8} xl={4}>
          <ScopeMetric icon={<Gauge size={18} />} title="Active" value={overview?.active_target_count || 0} note="enabled targets" />
        </Col>
        <Col xs={12} md={8} xl={4}>
          <ScopeMetric icon={<Boxes size={18} />} title="Metrics" value={overview?.metric_count || 0} note="covered" />
        </Col>
        <Col xs={12} md={8} xl={4}>
          <ScopeMetric icon={<RadioTower size={18} />} title="Monitors" value={overview?.monitor_count || 0} note="definitions" />
        </Col>
        <Col xs={12} md={8} xl={4}>
          <ScopeMetric icon={<DatabaseZap size={18} />} title="Sources" value={overview?.source_count || 0} note="target origins" />
        </Col>
        <Col xs={12} md={8} xl={4}>
          <ScopeMetric icon={<Layers3 size={18} />} title="Visible" value={filteredTargets.length} note="after filters" />
        </Col>
      </Row>

      <div className="scope-layout">
        <Card className="scope-panel">
          <div className="section-heading">
            <div>
              <h3>维度分布</h3>
              <span>按指标、状态、来源、账户组、币种和钱包类型聚合目标范围</span>
            </div>
            <Compass size={18} color="#2567e8" />
          </div>
          <div className="scope-rollup-grid">
            <RollupBlock title="Status" data={recordFrom(rollups.by_status)} />
            <RollupBlock title="Metric" data={recordFrom(rollups.by_metric)} />
            <RollupBlock title="Source Type" data={recordFrom(rollups.by_source_type)} />
            <RollupBlock title="Account Group" data={recordFrom(rollups.by_account_group)} />
            <RollupBlock title="Symbol" data={recordFrom(rollups.by_symbol)} />
            <RollupBlock title="Currency" data={recordFrom(rollups.by_currency)} />
            <RollupBlock title="Wallet Type" data={recordFrom(rollups.by_wallet_type)} />
            <RollupBlock title="Priority" data={recordFrom(rollups.by_priority)} />
          </div>
        </Card>

        <Card className="scope-panel">
          <div className="section-heading">
            <div>
              <h3>Target Source Strategy</h3>
              <span>每个 monitor 的目标解析策略、来源数量和最近运行结果</span>
            </div>
            <DatabaseZap size={18} color="#0f9f8c" />
          </div>
          <div className="table-wrap">
            <Table
              rowKey={(row) => String(row.monitor_id)}
              size="small"
              loading={loading}
              dataSource={overview?.monitors || []}
              pagination={false}
              columns={[
                {
                  title: 'Monitor',
                  dataIndex: 'monitor_title',
                  render: (value, row) => (
                    <div className="run-id-cell">
                      <Link to={`/monitors/${String(row.monitor_id)}`}>{String(value || '-')}</Link>
                      <span>{String(row.metric_title || row.metric_id || '-')}</span>
                    </div>
                  ),
                },
                { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={String(value || 'UNKNOWN')} /> },
                { title: 'Targets', dataIndex: 'target_count', align: 'right' as const },
                { title: 'Sources', dataIndex: 'source_count', align: 'right' as const },
                { title: 'Strategy', dataIndex: 'source_strategy', render: (value) => <Tag>{String(value || '-')}</Tag> },
              ]}
            />
          </div>
        </Card>
      </div>

      <Card className="data-card scope-inventory-card">
        <div className="data-card-header">
          <div>
            <h3>Target Inventory</h3>
            <span>统一 target schema：账户、产品、币种、来源、最近状态和偏差指标</span>
          </div>
          <div className="catalog-filter scope-filter">
            <Input.Search allowClear placeholder="搜索 target / account / symbol / currency" value={keyword} onChange={(event) => setKeyword(event.target.value)} />
            <Select
              value={metric}
              onChange={setMetric}
              options={[{ label: '全部指标', value: 'ALL' }, ...metricOptions]}
            />
            <Select
              value={status}
              onChange={setStatus}
              options={[{ label: '全部状态', value: 'ALL' }, ...statusOptions]}
            />
            <Select
              value={sourceType}
              onChange={setSourceType}
              options={[{ label: '全部来源', value: 'ALL' }, ...sourceTypeOptions]}
            />
          </div>
        </div>
        <div className="table-wrap">
          <Table
            rowKey={(row) => String(row.target_id)}
            loading={loading}
            dataSource={filteredTargets}
            pagination={{ pageSize: 12 }}
            onRow={(record) => ({ onClick: () => setSelected(record) })}
            columns={[
              {
                title: 'Target',
                dataIndex: 'target_id',
                render: (_, row) => <TargetName row={row} />,
              },
              {
                title: 'Account',
                render: (_, row) => (
                  <div className="run-id-cell">
                    <strong>{String(row.account_id || row.login || '-')}</strong>
                    <span>{String(row.account_group || '-')} · {String(row.priority || '-')}</span>
                  </div>
                ),
              },
              {
                title: 'Instrument',
                render: (_, row) => (
                  <div className="run-id-cell">
                    <strong>{String(row.currency || row.symbol || '-')}</strong>
                    <span>{String(row.wallet_type || row.riskhub_server_id || '-')}</span>
                  </div>
                ),
              },
              { title: '来源', dataIndex: 'source_type', render: (value, row) => <Tag>{String(value || row.source_id || '-')}</Tag> },
              { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={String(value || 'UNKNOWN')} /> },
              { title: 'Max Diff', dataIndex: 'max_abs_diff', align: 'right' as const, render: numberCell },
              { title: '缺失', dataIndex: 'missing_points', align: 'right' as const },
              { title: '异常', dataIndex: 'abnormal_points', align: 'right' as const },
              {
                title: 'Last Run',
                dataIndex: 'last_run_at',
                render: (value, row) => (
                  <div className="run-id-cell">
                    <strong>{value ? new Date(String(value)).toLocaleString() : '-'}</strong>
                    <span>{String(row.last_run_id || '-')}</span>
                  </div>
                ),
              },
            ]}
          />
        </div>
      </Card>

      <Drawer
        width={760}
        title={selected ? String(selected.target_id || '-') : ''}
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
      >
        {selected ? (
          <Space direction="vertical" size={16} className="page">
            <div className="drawer-summary">
              <SummaryItem label="Status" value={<StatusBadge status={String(selected.status || 'UNKNOWN')} />} />
              <SummaryItem label="Metric" value={<span className="compact-value">{String(selected.metric_title || '-')}</span>} />
              <SummaryItem label="Source" value={String(selected.source_type || selected.source_id || '-')} />
              <SummaryItem label="Max Diff" value={numberCell(selected.max_abs_diff)} />
            </div>
            <Card className="scope-dim-card">
              <div className="section-heading">
                <div>
                  <h3>Target Dimensions</h3>
                  <span>标准维度会用于筛选、聚合、报表和告警路由</span>
                </div>
              </div>
              <div className="scope-dimension-tags">
                {Object.entries(asRecord(selected.dimensions)).map(([key, value]) => (
                  <span key={key}>
                    <em>{key}</em>
                    <strong>{String(value)}</strong>
                  </span>
                ))}
              </div>
            </Card>
            <JsonBlock value={selected} />
          </Space>
        ) : null}
      </Drawer>
    </Space>
  );
}

function ScopeMetric({ title, value, icon, note }: { title: string; value: number; icon: ReactNode; note: string }) {
  return (
    <Card className="metric-card metric-teal scope-metric-card">
      <div className="metric-body">
        <div className="metric-title">
          <span>{title}</span>
          <span className="metric-icon">{icon}</span>
        </div>
        <div>
          <div className="metric-value">{value}</div>
          <div className="metric-note">{note}</div>
        </div>
      </div>
    </Card>
  );
}

function RollupBlock({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, 6);
  const max = Math.max(...entries.map(([, value]) => value), 1);
  return (
    <div className="scope-rollup-block">
      <span>{title}</span>
      {entries.length ? (
        entries.map(([key, value]) => (
          <div className="scope-bar" key={key}>
            <div>
              <strong>{key}</strong>
              <em>{value}</em>
            </div>
            <i style={{ width: `${Math.max(8, (value / max) * 100)}%` }} />
          </div>
        ))
      ) : (
        <div className="dimension-empty">No data</div>
      )}
    </div>
  );
}

function TargetName({ row }: { row: TargetRow }) {
  const metricId = String(row.metric_id || '');
  return (
    <div className="run-id-cell">
      <strong>{String(row.target_id || '-')}</strong>
      <span>
        {metricId ? <Link to={`/metrics?metric=${metricId}`}>{String(row.metric_title || metricId)}</Link> : String(row.metric_title || '-')}
        {' · '}
        <Link to={`/monitors/${String(row.monitor_id)}`}>{String(row.monitor_title || '-')}</Link>
      </span>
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

function filterTargets(
  targets: TargetRow[],
  filters: { metric: string; status: string; sourceType: string; keyword: string },
) {
  const keyword = filters.keyword.trim().toLowerCase();
  return targets.filter((target) => {
    const metricMatch = filters.metric === 'ALL' || String(target.metric_title || '') === filters.metric;
    const statusMatch = filters.status === 'ALL' || String(target.status || '') === filters.status;
    const sourceTypeMatch = filters.sourceType === 'ALL' || String(target.source_type || '') === filters.sourceType;
    const haystack = [
      target.target_id,
      target.metric_title,
      target.monitor_title,
      target.login,
      target.account_id,
      target.symbol,
      target.currency,
      target.wallet_type,
      target.account_group,
      target.account_source,
      target.source_type,
      target.source_id,
    ]
      .map((value) => String(value || '').toLowerCase())
      .join(' ');
    return metricMatch && statusMatch && sourceTypeMatch && (!keyword || haystack.includes(keyword));
  });
}

function uniqueOptions(targets: TargetRow[], key: string) {
  return Array.from(new Set(targets.map((target) => String(target[key] || '')).filter(Boolean)))
    .sort((a, b) => a.localeCompare(b))
    .map((value) => ({ label: value, value }));
}

function recordFrom(value: unknown): Record<string, number> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return Object.fromEntries(
    Object.entries(value as Record<string, unknown>).map(([key, count]) => [key, Number(count || 0)]),
  );
}

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return value as Record<string, unknown>;
}

function numberCell(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric.toFixed(2) : String(value);
}
