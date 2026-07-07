import { Alert, App, Button, Card, Checkbox, Col, Row, Space, Table, Typography } from 'antd';
import { BarChart3, Database, ExternalLink, GitCompareArrows, PlayCircle, RotateCcw, Save, ShieldCheck, ShieldX } from 'lucide-react';
import type { ReactNode } from 'react';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { SafuAlterCaseResult, SafuAlterDiff, SafuAlterRun, SafuAlterStatusResult } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';
import { downloadFileFromUrl } from '../utils/download';

const STATUS_OPTIONS = [
  { label: 'monitoring', value: 'monitoring' },
  { label: 'non_risk', value: 'non_risk' },
  { label: 'resolved', value: 'resolved' },
];
const SAFU_ALTER_STATUS_ORDER = ['monitoring', 'non_risk', 'resolved'];

const SAFU_ALTER_RESULT_STORAGE_KEY = 'safu-alter:last-run';
const SAFU_ALTER_FIELD_LABELS: Record<string, string> = {
  last_trigger_at: 'LAST TRIGGER',
  login: 'LOGIN',
  case_number: 'CASE NUMBER',
  name: 'NAME',
  source: 'SOURCE',
  first_trigger_at: 'FIRST TRIGGER',
  rule_name: 'RULE NAME',
};

type SafuAlterView = 'overview' | 'allure-report';

export default function Alerts({ view = 'overview' }: { view?: SafuAlterView }) {
  const { message } = App.useApp();
  const [selectedStatuses, setSelectedStatuses] = useState<string[]>(['monitoring', 'non_risk', 'resolved']);
  const [result, setResult] = useState<SafuAlterRun | null>(() => loadStoredSafuAlterResult());
  const [loading, setLoading] = useState(false);
  const [savingReport, setSavingReport] = useState(false);

  const diffRows = useMemo(() => flattenDiffs(result), [result]);
  const caseRows = useMemo(() => flattenCaseResults(result), [result]);

  const clearResult = () => {
    setResult(null);
    sessionStorage.removeItem(SAFU_ALTER_RESULT_STORAGE_KEY);
  };

  const run = async () => {
    if (!selectedStatuses.length) {
      message.warning('至少选择一个 status');
      return;
    }
    setLoading(true);
    try {
      const next = await api.runSafuAlter(selectedStatuses);
      setResult(next);
      sessionStorage.setItem(SAFU_ALTER_RESULT_STORAGE_KEY, JSON.stringify(next));
      if (next.status === 'PASS') {
        message.success('Safu Alter 对比通过');
      } else {
        message.error(`Safu Alter 对比失败：${next.total_diff_rows} 条差异`);
      }
    } catch (error) {
      message.error(error instanceof Error ? error.message : 'Safu Alter 执行失败');
    } finally {
      setLoading(false);
    }
  };

  const saveReport = async () => {
    if (!result) return;
    setSavingReport(true);
    try {
      const filename = `safu-alter-report-${result.run_id}.html`;
      const saved = await api.saveSafuAlterReport(result);
      const next = { ...result, ...saved };
      setResult(next);
      sessionStorage.setItem(SAFU_ALTER_RESULT_STORAGE_KEY, JSON.stringify(next));
      downloadFileFromUrl(saved.download_url, filename);
      message.success('Safu Alter 报告已保存到本地');
    } catch (error) {
      message.error(error instanceof Error ? error.message : '保存本地报告失败');
    } finally {
      setSavingReport(false);
    }
  };

  if (view === 'allure-report') {
    return (
      <Space direction="vertical" size={18} className="page">
        <div className="page-heading">
          <div>
            <div className="page-kicker">
              <BarChart3 size={14} />
              Report
            </div>
            <Typography.Title level={2}>Safu Alter 报告</Typography.Title>
            <Typography.Text type="secondary">Safu alert/daily-monitoring API 与数据库的最近一次对比结果。</Typography.Text>
          </div>
          <div className="page-actions">
            <Button type="primary" icon={<Save size={16} />} onClick={saveReport} loading={savingReport} disabled={!result}>
              保存本地报告
            </Button>
            {result?.local_report_url ? (
              <Button icon={<ExternalLink size={16} />} href={result.local_report_url} target="_blank">
                打开本地报告
              </Button>
            ) : null}
            <Link to="/safu-alter">
              <Button icon={<GitCompareArrows size={16} />}>返回对比执行</Button>
            </Link>
          </div>
        </div>

        {result ? (
          <SafuAlterAllureReport result={result} caseRows={caseRows} diffRows={diffRows} />
        ) : (
          <Card className="data-card">
            <div className="empty-state">
              <BarChart3 size={24} />
              <strong>暂无对比结果</strong>
              <span>先执行 Safu Alter 对比，完成后可在这里查看和保存报告。</span>
              <Link to="/safu-alter">
                <Button type="primary" icon={<PlayCircle size={16} />}>
                  去执行对比
                </Button>
              </Link>
            </div>
          </Card>
        )}
      </Space>
    );
  }

  return (
    <Space direction="vertical" size={18} className="page">
      <div className="page-heading">
        <div>
          <div className="page-kicker">
            <GitCompareArrows size={14} />
            API VS DB
          </div>
          <Typography.Title level={2}>Safu Alter</Typography.Title>
          <Typography.Text type="secondary">
            对 Safu 系统 alert/daily-monitoring 模块做自动化测试，校验接口返回的 case 数据是否与数据库一致。
          </Typography.Text>
        </div>
        <div className="page-actions">
          {result ? (
            <Link to="/safu-alter/allure-report">
              <Button icon={<BarChart3 size={16} />}>查看报告</Button>
            </Link>
          ) : null}
          <Button icon={<RotateCcw size={16} />} onClick={clearResult} disabled={loading || !result}>
            清空结果
          </Button>
          <Button type="primary" icon={<PlayCircle size={16} />} onClick={run} loading={loading}>
            立即运行
          </Button>
        </div>
      </div>

      <Card className="data-card">
        <div className="data-card-header">
          <div>
            <h3>对比范围</h3>
            <span>默认覆盖 daily-monitoring 的三个状态：monitoring、non_risk、resolved</span>
          </div>
          <Checkbox.Group
            options={STATUS_OPTIONS}
            value={selectedStatuses}
            onChange={(values) => setSelectedStatuses(values.map(String))}
          />
        </div>
      </Card>

      {result ? (
        <>
          <Row gutter={[16, 16]}>
            <Col xs={12} md={6}>
              <SafuAlterMetric
                className={result.status === 'PASS' ? 'metric-pass' : 'metric-error'}
                title="测试结果"
                value={result.status}
                icon={result.status === 'PASS' ? <ShieldCheck size={18} /> : <ShieldX size={18} />}
              />
            </Col>
            <Col xs={12} md={6}>
              <SafuAlterMetric className="metric-info" title="API Rows" value={result.total_api_rows} icon={<GitCompareArrows size={18} />} />
            </Col>
            <Col xs={12} md={6}>
              <SafuAlterMetric className="metric-info" title="DB Rows" value={result.total_db_rows} icon={<Database size={18} />} />
            </Col>
            <Col xs={12} md={6}>
              <SafuAlterMetric
                className={result.total_diff_rows > 0 ? 'metric-error' : 'metric-pass'}
                title="Diff Rows"
                value={result.total_diff_rows}
                icon={<ShieldX size={18} />}
              />
            </Col>
          </Row>

          <Alert
            type={result.status === 'PASS' ? 'success' : 'error'}
            showIcon
            message={`${result.module} · ${result.status}`}
            description={`接口：${result.api_url}；数据源：接口 / 数据库；耗时：${result.duration_ms}ms。`}
          />

          <Card className="data-card">
            <div className="data-card-header">
              <div>
                <h3>Status 对比结果</h3>
                <span>每个 status 独立对比 API 和 DB 的 case 数量、字段差异</span>
              </div>
            </div>
            <div className="table-wrap">
              <Table
                rowKey="status"
                dataSource={sortSafuAlterStatuses(result.statuses)}
                pagination={false}
                columns={[
                  { title: 'Status', dataIndex: 'status' },
                  { title: '结果', dataIndex: 'result', render: (value) => <StatusBadge status={value} /> },
                  { title: 'API Rows', dataIndex: 'api_count', align: 'right' as const },
                  { title: 'DB Rows', dataIndex: 'db_count', align: 'right' as const },
                  { title: 'Diff Rows', dataIndex: 'diff_count', align: 'right' as const },
                ]}
              />
            </div>
          </Card>

          <Card className="data-card">
            <div className="data-card-header">
              <div>
                <h3>Case 对比明细</h3>
                <span>成功和失败 case 全量展示；字段列内直接展示 API / DB 对比。</span>
              </div>
            </div>
            <SafuAlterCaseTable rows={caseRows} />
          </Card>

          <Card className="data-card">
            <div className="data-card-header">
              <div>
                <h3>字段差异明细</h3>
                <span>仅展示失败 case 的字段级差异；完整 PASS / FAIL 请查看 Case 对比明细。</span>
              </div>
            </div>
            <div className="table-wrap">
              <Table
                rowKey={(row) => `${row.status}:${row.case_id}:${row.field}:${row.index}`}
                dataSource={diffRows}
                pagination={{
                  total: diffRows.length,
                  pageSize: 12,
                  hideOnSinglePage: false,
                  showSizeChanger: false,
                  showTotal: (total) => `共 ${total} 条`,
                }}
                columns={[
                  { title: 'Status', dataIndex: 'status', width: 120 },
                  { title: 'Case ID', dataIndex: 'case_id', width: 120 },
                  { title: '字段', dataIndex: 'field', width: 160 },
                  { title: 'API', dataIndex: 'api', ellipsis: true, render: valueCell },
                  { title: 'DB', dataIndex: 'db', ellipsis: true, render: valueCell },
                  { title: '说明', dataIndex: 'message', width: 180 },
                ]}
              />
            </div>
          </Card>
        </>
      ) : (
        <Card className="data-card">
          <div className="empty-state">
            <GitCompareArrows size={24} />
            <strong>等待执行 Safu Alter 自动化测试</strong>
            <span>点击“立即运行”后，系统会请求 Safu alert/daily-monitoring 接口，并与数据库做字段级对比。</span>
          </div>
        </Card>
      )}
    </Space>
  );
}

function SafuAlterMetric({
  title,
  value,
  icon,
  className,
}: {
  title: string;
  value: number | string;
  icon: React.ReactNode;
  className: string;
}) {
  return (
    <Card className={`metric-card ${className}`}>
      <div className="metric-body">
        <div className="metric-title">
          <span>{title}</span>
          <span className="metric-icon">{icon}</span>
        </div>
        <div>
          <div className="metric-value">{value}</div>
          <div className="metric-note">Safu Alter</div>
        </div>
      </div>
    </Card>
  );
}

function SafuAlterAllureReport({
  result,
  caseRows,
  diffRows,
}: {
  result: SafuAlterRun;
  caseRows: SafuAlterCaseResult[];
  diffRows: Array<SafuAlterDiff & { status: string; index: number }>;
}) {
  const total = result.statuses.length;
  const passed = result.statuses.filter((item) => item.result === 'PASS').length;
  const failed = result.statuses.filter((item) => item.result === 'FAIL').length;
  const passedCases = caseRows.filter((item) => item.result === 'PASS').length;
  const failedCasesCount = caseRows.filter((item) => item.result === 'FAIL').length;
  const passRate = total ? Math.round((passed / total) * 100) : 0;
  const verdictTone = result.status === 'PASS' ? 'pass' : 'fail';
  const failedCases = result.statuses.filter((item) => item.result === 'FAIL');
  const highlights = [
    `本次覆盖 ${total} 个 status，API 共 ${result.total_api_rows} 条，DB 共 ${result.total_db_rows} 条。`,
    result.total_diff_rows > 0
      ? `发现 ${result.total_diff_rows} 条字段差异，需要优先查看差异明细。`
      : '未发现 API 与 DB 字段差异。',
    `校验字段数 ${result.compare_fields.length} 个，ai_context_json 已按 JSON key 排序后比较。`,
  ];

  return (
    <div className="allure-report-page">
      <Card className="allure-hero-card">
        <div className="allure-hero">
          <div>
            <div className="allure-kicker">
              <BarChart3 size={15} />
              结果概览
            </div>
            <h2>执行结果</h2>
            <p>{result.status === 'PASS' ? 'Safu alert/daily-monitoring API 与 DB 数据一致。' : 'Safu Alter 自动化测试发现 API / DB 数据差异。'}</p>
          </div>
          <div className={`allure-verdict allure-verdict-${verdictTone}`}>
            <span>{result.status === 'PASS' ? 'PASSED' : 'FAILED'}</span>
            <strong>{passRate}%</strong>
            <small>Pass Rate</small>
          </div>
        </div>

        <div className="allure-meta-grid">
          <AllureInfo label="Run" value={result.run_id} />
          <AllureInfo label="接口" value="risk-alert/cases" />
          <AllureInfo label="数据源" value="接口 / 数据库" />
          <AllureInfo label="耗时" value={`${result.duration_ms}ms`} />
          <AllureInfo label="本地报告" value={result.local_report?.latest_path || '未保存'} />
        </div>
      </Card>

      <div className="allure-summary-grid">
        <AllureMetric label="Test Cases" value={total} caption="status cases" />
        <AllureMetric label="Passed" value={passed} caption="API / DB 一致" tone="passed" />
        <AllureMetric label="Failed" value={failed} caption="存在差异" tone="failed" />
        <AllureMetric label="Case Passed" value={passedCases} caption="通过 case" tone="passed" />
        <AllureMetric label="Case Failed" value={failedCasesCount} caption="异常 case" tone={failedCasesCount > 0 ? 'failed' : 'passed'} />
        <AllureMetric label="API Rows" value={result.total_api_rows} caption="接口 case 总数" />
        <AllureMetric label="Diff Rows" value={result.total_diff_rows} caption="字段差异总数" tone={result.total_diff_rows > 0 ? 'failed' : 'passed'} />
      </div>

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Overview</h3>
            <span>API / DB 对比结果分布</span>
          </div>
          <StatusBadge status={result.status} />
        </div>
        <div className="allure-overview-grid">
          <div className="allure-status-block">
            <div className="allure-status-bar" aria-label="status distribution">
              <AllureStatusSegment status="passed" count={passed} total={total} />
              <AllureStatusSegment status="failed" count={failed} total={total} />
              <AllureStatusSegment status="broken" count={0} total={total} />
            </div>
            <div className="allure-status-legend">
              <AllureLegend status="passed" label="PASS" value={passed} />
              <AllureLegend status="failed" label="FAIL" value={failed} />
              <AllureLegend status="broken" label="BROKEN" value={0} />
            </div>
          </div>
          <div className="allure-facts">
            <AllureInfo label="API Rows" value={result.total_api_rows} />
            <AllureInfo label="DB Rows" value={result.total_db_rows} />
            <AllureInfo label="Diff Rows" value={result.total_diff_rows} />
            <AllureInfo label="Fields" value={result.compare_fields.length} />
          </div>
        </div>
        <div className="allure-highlights">
          {highlights.map((item) => (
            <div key={item}>{item}</div>
          ))}
        </div>
      </Card>

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Test Cases</h3>
            <span>每个 status 一行，展示 API 与 DB 的 case 数据一致性结论</span>
          </div>
        </div>
        {failedCases.length ? (
          <div className="allure-failure-list">
            {failedCases.map((row) => (
              <div key={`failure-${row.status}`} className="allure-failure-item allure-failure-item-failed">
                <div>
                  <strong>{row.status}</strong>
                  <span>{row.diff_count} 条差异</span>
                </div>
                <div>
                  <small>diff</small>
                  <b>{row.diff_count}</b>
                </div>
              </div>
            ))}
          </div>
        ) : null}
        <div className="table-wrap">
          <Table
            rowKey="status"
            dataSource={sortSafuAlterStatuses(result.statuses)}
            pagination={false}
            columns={[
              { title: 'Status', dataIndex: 'status', width: 160 },
              { title: '测试结果', dataIndex: 'result', width: 140, render: (value: string) => <StatusBadge status={value} /> },
              { title: 'API Rows', dataIndex: 'api_count', align: 'right' as const },
              { title: 'DB Rows', dataIndex: 'db_count', align: 'right' as const },
              { title: 'Diff Rows', dataIndex: 'diff_count', align: 'right' as const },
              { title: '结论', render: (_value, row: SafuAlterStatusResult) => (row.diff_count > 0 ? 'API / DB 存在字段差异' : '通过') },
            ]}
          />
        </div>
      </Card>

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Case 对比明细</h3>
            <span>PASS / FAIL case 全量展示，字段列内直接展示 API / DB 对比</span>
          </div>
          <StatusBadge status={result.status} />
        </div>
        <SafuAlterCaseTable rows={caseRows} pageSize={12} />
      </Card>

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Field Diff Details</h3>
            <span>仅展示失败 case 的字段级差异，完整 PASS / FAIL 请查看 Case 对比明细</span>
          </div>
        </div>
        <div className="table-wrap">
          <Table
            rowKey={(row) => `allure:${row.status}:${row.case_id}:${row.field}:${row.index}`}
            dataSource={diffRows}
            pagination={{
              total: diffRows.length,
              pageSize: 8,
              hideOnSinglePage: false,
              showSizeChanger: false,
              showTotal: (totalCount) => `共 ${totalCount} 条`,
            }}
            columns={[
              { title: 'Status', dataIndex: 'status', width: 120 },
              { title: 'Case ID', dataIndex: 'case_id', width: 120 },
              { title: '字段', dataIndex: 'field', width: 160 },
              { title: 'API', dataIndex: 'api', ellipsis: true, render: valueCell },
              { title: 'DB', dataIndex: 'db', ellipsis: true, render: valueCell },
              { title: '说明', dataIndex: 'message', width: 180 },
            ]}
          />
        </div>
      </Card>
    </div>
  );
}

function SafuAlterCaseTable({ rows, pageSize = 12 }: { rows: SafuAlterCaseResult[]; pageSize?: number }) {
  return (
    <div className="table-wrap trade-records-table safu-alter-case-table">
      <Table
        size="middle"
        rowKey={(row) => `${row.status}:${row.case_id}`}
        dataSource={rows}
        tableLayout="fixed"
        scroll={{ x: 1540 }}
        pagination={{
          total: rows.length,
          pageSize,
          hideOnSinglePage: false,
          showSizeChanger: false,
          showTotal: (totalCount) => `共 ${totalCount} 条`,
        }}
        columns={[
          { title: '结果', dataIndex: 'result', width: 86, fixed: 'left', render: (value: string) => <StatusBadge status={value} /> },
          {
            title: 'Status / Case',
            width: 140,
            render: (_value, row) => <AlterCompactCell primary={row.case_id} secondary={row.status} strong />,
          },
          { title: 'Last Trigger', width: 170, render: (_value, row) => renderCaseFieldPair(row, 'last_trigger_at') },
          { title: 'Login', width: 110, render: (_value, row) => renderCaseFieldPair(row, 'login') },
          { title: 'Case Number', width: 120, render: (_value, row) => renderCaseFieldPair(row, 'case_number') },
          { title: 'Name', width: 210, render: (_value, row) => renderCaseFieldPair(row, 'name') },
          { title: 'Source', width: 120, render: (_value, row) => renderCaseFieldPair(row, 'source') },
          { title: 'First Trigger', width: 170, render: (_value, row) => renderCaseFieldPair(row, 'first_trigger_at') },
          { title: 'Rule Name', width: 160, render: (_value, row) => renderCaseFieldPair(row, 'rule_name') },
          {
            title: 'Fields',
            width: 104,
            render: (_value, row) => (
              <AlterComparePair
                leftLabel="API"
                leftValue={row.fields?.length ?? '-'}
                rightLabel="DB"
                rightValue={row.fields?.length ?? '-'}
              />
            ),
          },
          {
            title: 'Matched',
            width: 96,
            align: 'right' as const,
            render: (_value, row) => (
              <AlterCompactCell
                primary={fieldPassCount(row)}
                secondary={`fail ${fieldFailCount(row)}`}
                align="right"
              />
            ),
          },
          { title: '差异字段', dataIndex: 'diff_fields', width: 170, render: (_value, row) => alterFieldDiffSummary(row) },
          { title: '结论', dataIndex: 'message', width: 150, render: valueCell },
        ]}
      />
    </div>
  );
}

function AlterCompactCell({
  primary,
  secondary,
  strong = false,
  align = 'left',
}: {
  primary: ReactNode;
  secondary?: ReactNode;
  strong?: boolean;
  align?: 'left' | 'right';
}) {
  return (
    <div className={`compact-cell compact-cell-${align}`}>
      <span className={strong ? 'compact-cell-primary compact-cell-strong' : 'compact-cell-primary'}>{primary}</span>
      {secondary ? <small>{secondary}</small> : null}
    </div>
  );
}

function AlterComparePair({
  leftLabel,
  leftValue,
  rightLabel,
  rightValue,
  mismatch = false,
  title,
  rawValues = false,
}: {
  leftLabel: string;
  leftValue: unknown;
  rightLabel: string;
  rightValue: unknown;
  mismatch?: boolean;
  title?: string;
  rawValues?: boolean;
}) {
  return (
    <div className={mismatch ? 'compare-pair compare-pair-mismatch' : 'compare-pair'} title={title}>
      <span>{leftLabel}</span>
      <b>{rawValues ? valueCell(leftValue) : numberCell(leftValue)}</b>
      <span>{rightLabel}</span>
      <b>{rawValues ? valueCell(rightValue) : numberCell(rightValue)}</b>
    </div>
  );
}

function alterFieldDiffSummary(row: SafuAlterCaseResult) {
  const failedFields = row.diff_fields?.length
    ? row.diff_fields
    : (row.fields || []).filter((field) => field.result !== 'PASS').map((field) => field.field);
  if (!failedFields.length) return '无';
  const visibleFields = failedFields.slice(0, 4);
  const hiddenCount = Math.max(0, failedFields.length - visibleFields.length);
  return (
    <div className="field-diff-list">
      {visibleFields.map((field) => (
        <div className="field-diff-item" key={`${row.status}:${row.case_id}:${field}`}>
          <strong>{SAFU_ALTER_FIELD_LABELS[field] || field}</strong>
        </div>
      ))}
      {hiddenCount ? (
        <div className="field-diff-item field-diff-more">
          <strong>+{hiddenCount}</strong>
        </div>
      ) : null}
    </div>
  );
}

function renderCaseFieldPair(row: SafuAlterCaseResult, field: string) {
  const fieldResult = caseFieldResult(row, field);
  return (
    <AlterComparePair
      leftLabel="API"
      leftValue={fieldResult?.api}
      rightLabel="DB"
      rightValue={fieldResult?.db}
      mismatch={!fieldResult || fieldResult.result !== 'PASS'}
      title={fieldResult?.message}
      rawValues
    />
  );
}

function fieldPassCount(row: SafuAlterCaseResult) {
  return (row.fields || []).filter((field) => field.result === 'PASS').length;
}

function fieldFailCount(row: SafuAlterCaseResult) {
  return (row.fields || []).filter((field) => field.result !== 'PASS').length || row.diff_count || 0;
}

function numberCell(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  return number.toLocaleString(undefined, { maximumFractionDigits: 4 });
}

function caseFieldResult(row: SafuAlterCaseResult, field: string) {
  return (row.fields || []).find((item) => item.field === field);
}

function AllureMetric({
  label,
  value,
  caption,
  tone = 'neutral',
}: {
  label: string;
  value: number | string;
  caption: string;
  tone?: 'neutral' | 'passed' | 'failed' | 'broken' | 'warning';
}) {
  return (
    <div className={`allure-metric allure-metric-${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{caption}</small>
    </div>
  );
}

function AllureStatusSegment({ status, count, total }: { status: string; count: number; total: number }) {
  if (!count || !total) return null;
  return <span className={`allure-status-segment allure-status-${status}`} style={{ width: `${(count / total) * 100}%` }} />;
}

function AllureLegend({ status, label, value }: { status: string; label: string; value: number }) {
  return (
    <span>
      <i className={`allure-dot allure-status-${status}`} />
      {label} <b>{value}</b>
    </span>
  );
}

function AllureInfo({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="summary-tile">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function flattenDiffs(result: SafuAlterRun | null): Array<SafuAlterDiff & { status: string; index: number }> {
  if (!result) return [];
  return result.statuses.flatMap((statusResult: SafuAlterStatusResult) =>
    statusResult.diffs.map((diff, index) => ({ ...diff, status: statusResult.status, index })),
  );
}

function flattenCaseResults(result: SafuAlterRun | null): SafuAlterCaseResult[] {
  if (!result) return [];
  return result.statuses.flatMap((statusResult: SafuAlterStatusResult) => {
    if (Array.isArray(statusResult.cases) && statusResult.cases.length) {
      return statusResult.cases.map((caseRow) => ({
        ...caseRow,
        status: String(caseRow.status || statusResult.status),
      }));
    }
    return [
      {
        status: statusResult.status,
        case_id: `${statusResult.status}-summary`,
        result: statusResult.result,
        diff_count: statusResult.diff_count,
        message: statusResult.diff_count > 0 ? 'API / DB 存在字段差异' : '通过',
      },
    ];
  }).sort(compareSafuAlterCaseRows);
}

function sortSafuAlterStatuses(rows: SafuAlterStatusResult[]) {
  return [...rows].sort(
    (left, right) =>
      statusPriority(left.status) - statusPriority(right.status) ||
      resultPriority(left.result) - resultPriority(right.result) ||
      right.diff_count - left.diff_count ||
      left.status.localeCompare(right.status),
  );
}

function compareSafuAlterCaseRows(left: SafuAlterCaseResult, right: SafuAlterCaseResult) {
  const statusDiff = statusPriority(left.status) - statusPriority(right.status);
  if (statusDiff !== 0) return statusDiff;
  const resultDiff = resultPriority(left.result) - resultPriority(right.result);
  if (resultDiff !== 0) return resultDiff;
  const diffRows = right.diff_count - left.diff_count;
  if (diffRows !== 0) return diffRows;
  return left.status.localeCompare(right.status) || String(right.case_id).localeCompare(String(left.case_id), undefined, { numeric: true });
}

function statusPriority(status: string) {
  const index = SAFU_ALTER_STATUS_ORDER.indexOf(String(status || ''));
  return index >= 0 ? index : SAFU_ALTER_STATUS_ORDER.length;
}

function resultPriority(result: string) {
  return String(result || '').toUpperCase() === 'FAIL' ? 0 : 1;
}

function loadStoredSafuAlterResult(): SafuAlterRun | null {
  try {
    const raw = sessionStorage.getItem(SAFU_ALTER_RESULT_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<SafuAlterRun> & { db?: unknown };
    if (!parsed || typeof parsed !== 'object' || !Array.isArray(parsed.statuses)) return null;
    const { db: _legacyDb, ...safeResult } = parsed;
    const result = {
      ...safeResult,
      db_label: typeof safeResult.db_label === 'string' ? safeResult.db_label : 'Database',
    } as SafuAlterRun;
    sessionStorage.setItem(SAFU_ALTER_RESULT_STORAGE_KEY, JSON.stringify(result));
    return result;
  } catch {
    return null;
  }
}

function valueCell(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}
