import { Card, Col, Row, Space, Typography } from 'antd';
import { Braces, GitCompareArrows, Settings2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { JsonBlock } from '../components/JsonBlock';

export default function SchemaStudio() {
  const [schemas, setSchemas] = useState<Array<Record<string, unknown>>>([]);

  useEffect(() => {
    api.schemaDefinitions().then(setSchemas);
  }, []);

  return (
    <Space direction="vertical" size={18} className="page">
      <div className="page-heading">
        <div>
          <div className="page-kicker">
            <Settings2 size={14} />
            Extensible Rules
          </div>
          <Typography.Title level={2}>Schema Studio</Typography.Title>
          <Typography.Text type="secondary">Monitor 的数据 schema 与 compare rule 配置视图，后续可扩展在线预览、版本发布和 dry run。</Typography.Text>
        </div>
      </div>
      <Row gutter={[16, 16]}>
        {schemas.map((schema) => (
          <Col span={24} key={String(schema.monitor_id)}>
            <Card>
              <div className="data-card-header" style={{ padding: 0, marginBottom: 16 }}>
                <div>
                  <h3>{String(schema.monitor_name)}</h3>
                  <span>{String(schema.monitor_id)}</span>
                </div>
              </div>
              <div className="schema-studio-grid">
                <div>
                  <div className="section-heading" style={{ marginBottom: 10 }}>
                    <div>
                      <h3>Dataset Schema</h3>
                      <span>字段、时间轴、序列和值归一化定义</span>
                    </div>
                    <Braces size={18} color="#0f8f83" />
                  </div>
                  <JsonBlock value={schema.schema_definition} />
                </div>
                <div>
                  <div className="section-heading" style={{ marginBottom: 10 }}>
                    <div>
                      <h3>Compare Rule</h3>
                      <span>窗口、阈值、缺失点和特殊情况规则</span>
                    </div>
                    <GitCompareArrows size={18} color="#2f6fed" />
                  </div>
                  <JsonBlock value={schema.compare_rule} />
                </div>
              </div>
            </Card>
          </Col>
        ))}
      </Row>
    </Space>
  );
}
