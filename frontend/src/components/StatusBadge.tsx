import { Tag } from 'antd';
import type { Status } from '../api/types';

const colors: Record<string, string> = {
  PASS: 'success',
  WARN: 'warning',
  FAIL: 'error',
  ERROR: 'volcano',
  RUNNING: 'processing',
  UNKNOWN: 'default',
  ACTIVE: 'success',
  DESIGNED: 'blue',
  normal: 'success',
  abnormal: 'error',
  missing_in_left: 'warning',
  missing_in_right: 'warning',
  missing_in_safurisk: 'warning',
  missing_in_riskhub: 'warning',
};

export function StatusBadge({ status }: { status: Status | string }) {
  const text = String(status || 'UNKNOWN');
  const normalized = text.toUpperCase();
  return (
    <Tag className={`status-badge status-badge-${normalized.toLowerCase()}`} color={colors[text] || colors[normalized] || 'default'}>
      {text}
    </Tag>
  );
}
