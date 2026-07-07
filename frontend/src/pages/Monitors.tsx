import { App, Button, Card, Space, Table, Typography } from 'antd';
import { Play, Workflow } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { Monitor } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';

export default function Monitors() {
  const { message } = App.useApp();
  const [monitors, setMonitors] = useState<Monitor[]>([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState<string | null>(null);

  const load = () => api.monitors().then(setMonitors).finally(() => setLoading(false));

  useEffect(() => {
    load();
  }, []);

  const run = async (monitor: Monitor) => {
    setRunning(monitor.id);
    try {
      const result = await api.runMonitor(monitor.id);
      message.success(`运行完成：${result.status}`);
      await load();
    } catch (error) {
      message.error(error instanceof Error ? error.message : '运行失败');
    } finally {
      setRunning(null);
    }
  };

  return (
    <Space direction="vertical" size={18} className="page">
      <div className="page-heading">
        <div>
          <div className="page-kicker">
            <Workflow size={14} />
            Monitor Registry
          </div>
          <Typography.Title level={2}>监控项</Typography.Title>
          <Typography.Text type="secondary">平台中所有可运行的数据质量 monitor。</Typography.Text>
        </div>
      </div>
      <Card className="data-card">
        <div className="data-card-header">
          <div>
            <h3>Monitor 清单</h3>
            <span>每个 monitor 由 schema、规则、目标和告警策略组成</span>
          </div>
        </div>
        <div className="table-wrap">
        <Table
          rowKey="id"
          loading={loading}
          dataSource={monitors}
          columns={[
            { title: '名称', dataIndex: 'title', render: (value, row) => <MonitorName title={value} id={row.id} name={row.name} /> },
            { title: '类型', dataIndex: 'monitor_type' },
            { title: '业务域', dataIndex: 'domain' },
            { title: '状态', dataIndex: 'status', render: (status) => <StatusBadge status={status} /> },
            { title: '负责人', dataIndex: 'owner' },
            {
              title: '操作',
              render: (_, row) => (
                <Button icon={<Play size={16} />} loading={running === row.id} onClick={() => run(row)}>
                  立即运行
                </Button>
              ),
            },
          ]}
        />
        </div>
      </Card>
    </Space>
  );
}

function MonitorName({ title, id, name }: { title: string; id: string; name: string }) {
  return (
    <div className="monitor-name">
      <Link to={`/monitors/${id}`}>{title}</Link>
      <span>{name}</span>
    </div>
  );
}
