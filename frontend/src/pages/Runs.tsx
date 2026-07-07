import { Card, Space, Table, Typography } from 'antd';
import { History } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { MonitorRun } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';

export default function Runs() {
  const [runs, setRuns] = useState<MonitorRun[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.runs().then(setRuns).finally(() => setLoading(false));
  }, []);

  return (
    <Space direction="vertical" size={18} className="page">
      <div className="page-heading">
        <div>
          <div className="page-kicker">
            <History size={14} />
            Run Ledger
          </div>
          <Typography.Title level={2}>运行历史</Typography.Title>
          <Typography.Text type="secondary">每次 monitor 执行都会生成一个 run，包含状态、耗时、明细和证据路径。</Typography.Text>
        </div>
      </div>
      <Card className="data-card">
        <div className="data-card-header">
          <div>
            <h3>Run Timeline</h3>
            <span>回溯每一次手动或调度触发的监控执行</span>
          </div>
        </div>
        <div className="table-wrap">
        <Table
          rowKey="id"
          loading={loading}
          dataSource={runs}
          columns={[
            { title: 'Run', dataIndex: 'id', ellipsis: true, render: (value, row) => <RunCell id={value} meta={row.trigger} /> },
            { title: 'Monitor', dataIndex: 'monitor_id', render: (value) => <Link to={`/monitors/${value}`}>{value}</Link> },
            { title: '状态', dataIndex: 'status', render: (status) => <StatusBadge status={status} /> },
            { title: 'Targets', dataIndex: 'total_targets' },
            { title: '异常点', dataIndex: 'abnormal_points' },
            { title: '缺失点', dataIndex: 'missing_points' },
            { title: '最大偏差', dataIndex: 'max_abs_diff', render: (value) => (value == null ? '-' : value.toFixed(2)) },
            { title: '耗时', dataIndex: 'duration_ms', render: (value) => `${value ?? 0} ms` },
            { title: '开始时间', dataIndex: 'started_at', render: (value) => new Date(value).toLocaleString() },
          ]}
        />
        </div>
      </Card>
    </Space>
  );
}

function RunCell({ id, meta }: { id: string; meta: string }) {
  return (
    <div className="run-id-cell">
      <strong>{id}</strong>
      <span>{meta}</span>
    </div>
  );
}
