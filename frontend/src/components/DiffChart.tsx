import ReactECharts from 'echarts-for-react';

interface Point {
  time?: number | null;
  time_value?: number | null;
  left_value: number | null;
  right_value: number | null;
  diff?: number | null;
  abs_diff: number | null;
}

export function DiffChart({
  points,
  threshold = 40,
  minTime = -30,
  maxTime = 480,
  maxTimeExclusive = false,
  login,
  symbol,
}: {
  points: Point[];
  threshold?: number;
  minTime?: number;
  maxTime?: number;
  maxTimeExclusive?: boolean;
  login?: string;
  symbol?: string;
}) {
  const filtered = points
    .map((point) => ({ ...point, axisTime: point.time ?? point.time_value ?? null }))
    .filter((point) => point.axisTime !== null && point.axisTime >= minTime && (maxTimeExclusive ? point.axisTime < maxTime : point.axisTime <= maxTime))
    .sort((left, right) => Number(left.axisTime) - Number(right.axisTime));
  const labelContext = [login, symbol].filter(Boolean).join(' · ');
  const diffMarkers = filtered.flatMap((point, index) => {
    const leftValue = numericValue(point.left_value);
    const rightValue = numericValue(point.right_value);
    if (leftValue === null || rightValue === null) return [];
    const absDiff = numericValue(point.abs_diff) ?? Math.abs(leftValue - rightValue);
    return [[index, leftValue, rightValue, absDiff, absDiff >= threshold ? 1 : 0]];
  });
  const option = {
    color: ['#0f8f83', '#2f6fed', '#e0ad16'],
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      borderWidth: 0,
      backgroundColor: 'rgba(14, 25, 24, 0.92)',
      textStyle: { color: '#edf8f5' },
      padding: 12,
      formatter: (params: unknown) => tooltipHtml(params, labelContext, threshold),
    },
    legend: {
      top: 2,
      left: 8,
      data: ['Safurisk', 'RiskHub', '差异间距'],
      itemWidth: 18,
      itemHeight: 10,
      textStyle: { color: '#53615d', fontWeight: 700 },
    },
    grid: { left: 58, right: 20, top: 54, bottom: 40 },
    xAxis: {
      type: 'category',
      data: filtered.map((point) => `${point.axisTime}s`),
      axisLine: { lineStyle: { color: '#c9d7d1' } },
      axisTick: { show: false },
      axisLabel: { color: '#66736f', fontWeight: 600 },
    },
    yAxis: {
      type: 'value',
      name: 'Y',
      scale: true,
      nameTextStyle: { color: '#66736f', fontWeight: 700 },
      splitLine: { lineStyle: { color: '#e5eeea', type: 'dashed' } },
      axisLabel: { color: '#66736f', fontWeight: 600 },
    },
    series: [
      {
        name: 'Safurisk',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        symbolSize: 5,
        lineStyle: { width: 3 },
        emphasis: { focus: 'series' },
        areaStyle: { opacity: 0.06 },
        z: 4,
        data: filtered.map((point) => point.left_value),
      },
      {
        name: 'RiskHub',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        symbolSize: 5,
        lineStyle: { width: 3 },
        emphasis: { focus: 'series' },
        areaStyle: { opacity: 0.05 },
        z: 4,
        data: filtered.map((point) => point.right_value),
      },
      {
        name: '差异间距',
        type: 'custom',
        silent: true,
        renderItem: (_params: unknown, api: CustomRenderApi) => renderDiffMarker(api),
        data: diffMarkers,
        z: 2,
      },
    ],
  };

  return <ReactECharts option={option} style={{ height: 390 }} />;
}

type CustomRenderApi = {
  value: (dimension: number) => unknown;
  coord: (value: [number, number]) => [number, number];
};

function renderDiffMarker(api: CustomRenderApi) {
  const xIndex = Number(api.value(0));
  const leftValue = Number(api.value(1));
  const rightValue = Number(api.value(2));
  const absDiff = Number(api.value(3));
  const overThreshold = Number(api.value(4)) === 1;
  if (![xIndex, leftValue, rightValue, absDiff].every(Number.isFinite)) {
    return { type: 'group', children: [] };
  }

  const [x1, y1] = api.coord([xIndex, leftValue]);
  const [x2, y2] = api.coord([xIndex, rightValue]);
  if (![x1, y1, x2, y2].every(Number.isFinite)) {
    return { type: 'group', children: [] };
  }

  const midY = (y1 + y2) / 2;
  const opacity = overThreshold ? 0.95 : 0.22;
  const lineWidth = overThreshold ? 2.6 : 1.2;
  const markerRadius = overThreshold ? 3.8 : 1.8;

  return {
    type: 'group',
    children: [
      {
        type: 'line',
        shape: { x1, y1, x2, y2 },
        style: {
          stroke: '#e0ad16',
          lineWidth,
          opacity,
          lineCap: 'round',
        },
      },
      {
        type: 'circle',
        shape: { cx: x1, cy: midY, r: markerRadius },
        style: {
          fill: overThreshold ? '#e0ad16' : 'rgba(224, 173, 22, 0.42)',
          stroke: overThreshold ? '#8a5b00' : 'transparent',
          lineWidth: 1,
          opacity,
        },
      },
    ],
  };
}

function tooltipHtml(params: unknown, labelContext: string, threshold: number) {
  const items = Array.isArray(params) ? params : [params];
  const first = asTooltipItem(items[0]);
  const byName = new Map(
    items
      .map(asTooltipItem)
      .filter((item): item is TooltipItem => Boolean(item))
      .map((item) => [item.seriesName, item]),
  );
  const safurisk = byName.get('Safurisk');
  const riskhub = byName.get('RiskHub');
  const lines = [
    `<div style="font-weight:800;margin-bottom:6px">${escapeHtml(first?.axisValueLabel || first?.name || '')}</div>`,
  ];
  if (labelContext) {
    lines.push(`<div style="opacity:.78;margin-bottom:6px">${escapeHtml(labelContext)}</div>`);
  }
  lines.push(seriesLine(safurisk, 'Safurisk Y'));
  lines.push(seriesLine(riskhub, 'RiskHub Y'));
  const safuriskValue = numericValue(safurisk?.value);
  const riskhubValue = numericValue(riskhub?.value);
  if (safuriskValue !== null && riskhubValue !== null) {
    const absDiff = Math.abs(safuriskValue - riskhubValue);
    const diffState = absDiff >= threshold ? '达到/超过阈值' : '阈值内';
    lines.push(
      `<div style="margin-top:6px;color:#ffd45c;font-weight:800">Abs Diff = |${formatValue(safuriskValue)} - ${formatValue(
        riskhubValue,
      )}| = ${formatValue(absDiff)}</div>`,
    );
    lines.push(
      `<div style="margin-top:4px;color:#d8f3ed">Threshold ${formatValue(threshold)} · ${escapeHtml(diffState)}</div>`,
    );
  }
  return lines.filter(Boolean).join('');
}

function seriesLine(item: TooltipItem | null | undefined, label: string) {
  if (!item) return '';
  return `<div>${item.marker || ''}<span>${escapeHtml(label)}</span><b style="float:right;margin-left:16px">${formatTooltipValue(
    item.value,
  )}</b></div>`;
}

type TooltipItem = {
  seriesName: string;
  axisValueLabel?: string;
  name?: string;
  marker?: string;
  value?: unknown;
};

function asTooltipItem(value: unknown): TooltipItem | null {
  if (!value || typeof value !== 'object') return null;
  return value as TooltipItem;
}

function numericValue(value: unknown) {
  if (Array.isArray(value)) return numericValue(value[value.length - 1]);
  if (value === null || value === undefined || value === '') return null;
  const numberValue = Number(value);
  return Number.isFinite(numberValue) ? numberValue : null;
}

function formatTooltipValue(value: unknown) {
  const numberValue = numericValue(value);
  return numberValue === null ? '-' : formatValue(numberValue);
}

function formatValue(value: number) {
  return value.toFixed(4);
}

function escapeHtml(value: string) {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
