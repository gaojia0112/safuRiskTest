import { App, Button, Card, Col, Drawer, Input, Row, Select, Space, Table, Tag, Typography } from 'antd';
import { Bell, CheckCheck, CircleSlash, RotateCcw, ShieldAlert, ShieldCheck, Siren, Timer, Workflow, XCircle } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { Incident } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';

export default function IncidentWorkbench() {
  const { message } = App.useApp();
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState('active');
  const [severity, setSeverity] = useState('ALL');
  const [keyword, setKeyword] = useState('');
  const [selected, setSelected] = useState<Incident | null>(null);
  const [acting, setActing] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      setIncidents(await api.incidents());
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const filtered = useMemo(
    () => filterIncidents(incidents, { status, severity, keyword }),
    [incidents, status, severity, keyword],
  );
  const activeCount = incidents.filter((item) => ['open', 'acknowledged'].includes(item.status)).length;
  const p1Count = incidents.filter((item) => item.severity === 'P1' && ['open', 'acknowledged'].includes(item.status)).length;
  const p2Count = incidents.filter((item) => item.severity === 'P2' && ['open', 'acknowledged'].includes(item.status)).length;
  const resolvedCount = incidents.filter((item) => item.status === 'resolved').length;

  const act = async (incident: Incident, action: 'ack' | 'resolve' | 'suppress' | 'reopen') => {
    setActing(`${incident.id}:${action}`);
    try {
      const actionMap = {
        ack: api.ackIncident,
        resolve: api.resolveIncident,
        suppress: api.suppressIncident,
        reopen: api.reopenIncident,
      };
      const updated = await actionMap[action](incident.id);
      message.success('状态已更新');
      setSelected((current) => (current?.id === incident.id ? updated : current));
      await load();
    } catch (error) {
      message.error(error instanceof Error ? error.message : '操作失败');
    } finally {
      setActing(null);
    }
  };

  return (
    <Space direction="vertical" size={18} className="page">
      <section className="hero-panel incident-hero">
        <div className="hero-layout">
          <div>
            <div className="page-kicker">
              <Siren size={14} />
              Incident Operations
            </div>
            <h1 className="hero-title">Incident 工作台</h1>
            <div className="hero-copy">
              Automation 命中后会创建或更新 Incident。这里是日常值班入口：确认、静默、解决、重开，并从 run、monitor、report 追溯证据。
            </div>
          </div>
          <div className="hero-command">
            <div className="command-tile">
              <strong>Detect</strong>
              <span>由 monitor run 和 automation 自动创建</span>
            </div>
            <div className="command-tile">
              <strong>Triage</strong>
              <span>按 P1/P2、账户组、指标和状态处理</span>
            </div>
            <div className="command-tile">
              <strong>Resolve</strong>
              <span>处理完成后关闭，并通过 report 复盘</span>
            </div>
          </div>
        </div>
      </section>

      <Row gutter={[16, 16]}>
        <Col xs={12} md={6}><IncidentMetric className="metric-error" title="Active" value={activeCount} icon={<Bell size={18} />} /></Col>
        <Col xs={12} md={6}><IncidentMetric className="metric-error" title="P1" value={p1Count} icon={<ShieldAlert size={18} />} /></Col>
        <Col xs={12} md={6}><IncidentMetric className="metric-warn" title="P2" value={p2Count} icon={<Timer size={18} />} /></Col>
        <Col xs={12} md={6}><IncidentMetric className="metric-pass" title="Resolved" value={resolvedCount} icon={<ShieldCheck size={18} />} /></Col>
      </Row>

      <Card className="data-card incident-board-card">
        <div className="data-card-header">
          <div>
            <h3>Incident Queue</h3>
            <span>按处理状态过滤，点击行查看证据和可执行动作</span>
          </div>
          <div className="catalog-filter incident-filter">
            <Input.Search allowClear placeholder="搜索 title / message / dedup key" value={keyword} onChange={(event) => setKeyword(event.target.value)} />
            <Select
              value={status}
              onChange={setStatus}
              options={[
                { label: '活动中', value: 'active' },
                { label: 'Open', value: 'open' },
                { label: 'Acknowledged', value: 'acknowledged' },
                { label: 'Resolved', value: 'resolved' },
                { label: 'Suppressed', value: 'suppressed' },
                { label: '全部', value: 'ALL' },
              ]}
            />
            <Select
              value={severity}
              onChange={setSeverity}
              options={[
                { label: '全部级别', value: 'ALL' },
                { label: 'P1', value: 'P1' },
                { label: 'P2', value: 'P2' },
                { label: 'P3', value: 'P3' },
              ]}
            />
          </div>
        </div>
        <div className="table-wrap">
          <Table
            rowKey="id"
            loading={loading}
            dataSource={filtered}
            pagination={{ pageSize: 12 }}
            onRow={(record) => ({ onClick: () => setSelected(record) })}
            columns={[
              { title: '级别', dataIndex: 'severity', render: (value) => <Severity value={value} /> },
              { title: '状态', dataIndex: 'status', render: (value) => <IncidentStatus value={value} /> },
              { title: 'Incident', dataIndex: 'title', render: (value, row) => <NameCell title={value} meta={row.message} /> },
              { title: 'Monitor', dataIndex: 'monitor_id', ellipsis: true },
              { title: 'Run', dataIndex: 'run_id', ellipsis: true },
              { title: '更新时间', dataIndex: 'updated_at', render: (value) => new Date(value).toLocaleString() },
              {
                title: '动作',
                render: (_, row) => (
                  <Space onClick={(event) => event.stopPropagation()}>
                    <Button size="small" icon={<CheckCheck size={14} />} disabled={row.status !== 'open'} loading={acting === `${row.id}:ack`} onClick={() => act(row, 'ack')}>确认</Button>
                    <Button size="small" icon={<ShieldCheck size={14} />} disabled={row.status === 'resolved'} loading={acting === `${row.id}:resolve`} onClick={() => act(row, 'resolve')}>解决</Button>
                  </Space>
                ),
              },
            ]}
          />
        </div>
      </Card>

      <Drawer width={820} title={selected?.title} open={Boolean(selected)} onClose={() => setSelected(null)}>
        {selected ? (
          <Space direction="vertical" size={16} className="page">
            <div className="drawer-summary">
              <SummaryItem label="Severity" value={<Severity value={selected.severity} />} />
              <SummaryItem label="Status" value={<IncidentStatus value={selected.status} />} />
              <SummaryItem label="Monitor" value={<span className="compact-value">{selected.monitor_id}</span>} />
              <SummaryItem label="Run" value={<span className="compact-value">{selected.run_id}</span>} />
            </div>
            <Card className="incident-evidence-card">
              <div className="section-heading">
                <div>
                  <h3>Evidence</h3>
                  <span>Incident 必须能行动：状态、消息、dedup、关联 run 和 monitor</span>
                </div>
                <Workflow size={18} color="#2567e8" />
              </div>
              <div className="incident-evidence-grid">
                <Evidence label="Message" value={selected.message} />
                <Evidence label="Dedup Key" value={selected.dedup_key} />
                <Evidence label="Target" value={selected.target_id || '-'} />
                <Evidence label="Created" value={new Date(selected.created_at).toLocaleString()} />
              </div>
            </Card>
            <Card>
              <div className="incident-actions">
                <Button icon={<CheckCheck size={15} />} disabled={selected.status !== 'open'} loading={acting === `${selected.id}:ack`} onClick={() => act(selected, 'ack')}>确认</Button>
                <Button icon={<ShieldCheck size={15} />} disabled={selected.status === 'resolved'} loading={acting === `${selected.id}:resolve`} onClick={() => act(selected, 'resolve')}>解决</Button>
                <Button icon={<CircleSlash size={15} />} disabled={selected.status === 'suppressed'} loading={acting === `${selected.id}:suppress`} onClick={() => act(selected, 'suppress')}>静默</Button>
                <Button icon={<RotateCcw size={15} />} disabled={selected.status === 'open'} loading={acting === `${selected.id}:reopen`} onClick={() => act(selected, 'reopen')}>重开</Button>
                <Link to={`/monitors/${selected.monitor_id}`}>查看 Monitor</Link>
                <Link to="/reports">查看 Reports</Link>
              </div>
            </Card>
          </Space>
        ) : null}
      </Drawer>
    </Space>
  );
}

function IncidentMetric({ title, value, icon, className }: { title: string; value: number; icon: ReactNode; className: string }) {
  return (
    <Card className={`metric-card ${className}`}>
      <div className="metric-body">
        <div className="metric-title">
          <span>{title}</span>
          <span className="metric-icon">{icon}</span>
        </div>
        <div>
          <div className="metric-value">{value}</div>
          <div className="metric-note">incident</div>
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

function Evidence({ label, value }: { label: string; value: string }) {
  return (
    <div className="incident-evidence-item">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function NameCell({ title, meta }: { title: string; meta: string }) {
  return (
    <div className="run-id-cell incident-name-cell">
      <strong>{title}</strong>
      <span>{meta}</span>
    </div>
  );
}

function Severity({ value }: { value: string }) {
  const severity = String(value || 'info').toLowerCase();
  return (
    <span className={`severity-cell severity-${severity}`}>
      <span className="severity-dot" />
      {value}
    </span>
  );
}

function IncidentStatus({ value }: { value: string }) {
  const normalized = String(value || 'open');
  if (normalized === 'resolved') return <StatusBadge status="PASS" />;
  if (normalized === 'suppressed') return <StatusBadge status="DESIGNED" />;
  if (normalized === 'acknowledged') return <StatusBadge status="WARN" />;
  return <StatusBadge status="ERROR" />;
}

function filterIncidents(
  incidents: Incident[],
  filters: { status: string; severity: string; keyword: string },
) {
  const keyword = filters.keyword.trim().toLowerCase();
  return incidents.filter((incident) => {
    const statusMatch =
      filters.status === 'ALL' ||
      (filters.status === 'active' && ['open', 'acknowledged'].includes(incident.status)) ||
      incident.status === filters.status;
    const severityMatch = filters.severity === 'ALL' || incident.severity === filters.severity;
    const haystack = `${incident.title} ${incident.message} ${incident.dedup_key} ${incident.monitor_id} ${incident.run_id}`.toLowerCase();
    return statusMatch && severityMatch && (!keyword || haystack.includes(keyword));
  });
}
