const API_BASE = '/api';

async function fetchJson(path: string, options?: RequestInit) {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export async function uploadFile(file: File) {
  const form = new FormData();
  form.append('file', file);
  return fetchJson('/upload', { method: 'POST', body: form });
}

export async function parsePsd(filename: string) {
  return fetchJson(`/psd/parse/${encodeURIComponent(filename)}`, { method: 'POST' });
}

export async function uploadSheetCsv(
  projectId: string,
  file: File,
  sourceCol = '原文',
  targetCol = '译文'
) {
  const form = new FormData();
  form.append('project_id', projectId);
  form.append('file', file);
  form.append('source_col', sourceCol);
  form.append('target_col', targetCol);
  return fetchJson('/translate/sheet/csv', { method: 'POST', body: form });
}

export async function getSheet(projectId: string) {
  return fetchJson(`/translate/sheet/${encodeURIComponent(projectId)}`);
}

export async function previewMatch(projectId: string, psdFilename: string) {
  return fetchJson(`/translate/match/${encodeURIComponent(projectId)}/${encodeURIComponent(psdFilename)}`);
}

export async function replaceTexts(
  psdFilename: string,
  projectId: string,
  opts?: { autoShrink?: boolean; minFontSize?: number }
) {
  return fetchJson('/replace/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      psd_filename: psdFilename,
      project_id: projectId,
      auto_shrink: opts?.autoShrink ?? true,
      min_font_size: opts?.minFontSize ?? 8.0,
    }),
  });
}

export async function replaceTextsPsd(
  psdFilename: string,
  projectId: string,
  opts?: { autoShrink?: boolean; minFontSize?: number }
) {
  return fetchJson('/replace/psd', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      psd_filename: psdFilename,
      project_id: projectId,
      auto_shrink: opts?.autoShrink ?? true,
      min_font_size: opts?.minFontSize ?? 8.0,
    }),
  });
}

export async function previewReplacement(psdFilename: string, projectId: string) {
  return fetchJson('/replace/preview', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      psd_filename: psdFilename,
      project_id: projectId,
    }),
  });
}
