export function downloadFileFromUrl(url: string, fallbackFilename: string) {
  const targetUrl = new URL(url, window.location.origin);
  targetUrl.searchParams.set('_download_ts', String(Date.now()));
  const anchor = document.createElement('a');
  anchor.href = targetUrl.toString();
  anchor.download = ensureHtmlFilename(fallbackFilename);
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}

export async function downloadHtmlFromUrl(url: string, fallbackFilename: string) {
  const targetUrl = new URL(url, window.location.origin);
  targetUrl.searchParams.set('_download_ts', String(Date.now()));

  const response = await fetch(targetUrl.toString(), {
    cache: 'no-store',
    credentials: 'same-origin',
  });
  const contentType = response.headers.get('content-type') || '';
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || response.statusText);
  }
  if (!contentType.toLowerCase().includes('text/html')) {
    const text = await response.text();
    throw new Error(`下载内容不是 HTML：${text.slice(0, 200)}`);
  }

  const html = await response.text();
  if (!html.trimStart().toLowerCase().startsWith('<!doctype html') && !html.trimStart().toLowerCase().startsWith('<html')) {
    throw new Error(`下载内容不是有效 HTML：${html.slice(0, 200)}`);
  }

  const filename = ensureHtmlFilename(fallbackFilename || filenameFromDisposition(response.headers.get('content-disposition')));
  const blob = new Blob(['\ufeff', html], { type: 'text/html;charset=utf-8' });
  downloadBlob(blob, filename);
}

export async function saveHtmlText(filename: string, html: string) {
  const blob = new Blob(['\ufeff', html], { type: 'text/html;charset=utf-8' });
  downloadBlob(blob, ensureHtmlFilename(filename));
  return true;
}

export function saveBinaryFile(filename: string, content: BlobPart, type = 'application/octet-stream') {
  const blob = new Blob([content], { type });
  downloadBlob(blob, filename.trim() || 'download.bin');
  return true;
}

function downloadBlob(blob: Blob, filename: string) {
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60000);
}

function filenameFromDisposition(disposition: string | null) {
  if (!disposition) return '';
  const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) return decodeURIComponent(utf8Match[1].trim());
  const asciiMatch = disposition.match(/filename="?([^";]+)"?/i);
  return asciiMatch?.[1]?.trim() || '';
}

function ensureHtmlFilename(filename: string) {
  const safe = filename.trim() || 'test-report.html';
  return safe.toLowerCase().endsWith('.html') ? safe : `${safe}.html`;
}
