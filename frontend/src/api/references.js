import client from './client';

export const getReferences = (projectId) =>
  client.get(`/projects/${projectId}/references`);

export const addReference = (projectId, data) =>
  client.post(`/projects/${projectId}/references`, data);

export const updateReference = (projectId, refId, data) =>
  client.put(`/projects/${projectId}/references/${refId}`, data);

export const deleteReference = (projectId, refId) =>
  client.delete(`/projects/${projectId}/references/${refId}`);

export const syncInternalReferences = (projectId, text) =>
  client.post(`/projects/${projectId}/references/sync-internal`, { text });

export const analyzeReferencesRelevance = (
  projectId,
  { titleOverride = null, strictness = 'recall_first', provider = 'groq', model = 'openai/gpt-oss-120b' } = {}
) =>
  client.post(`/projects/${projectId}/references/analyze-relevance`, {
    title_override: titleOverride || null,
    strictness,
    provider,
    model,
  });

const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';

export const analyzeReferencesRelevanceStream = async (
  projectId,
  {
    titleOverride = null,
    strictness = 'recall_first',
    provider = 'groq',
    model = 'openai/gpt-oss-120b',
  } = {},
  onEvent = null
) => {
  const response = await fetch(`${API_BASE}/projects/${projectId}/references/analyze-relevance-stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      title_override: titleOverride || null,
      strictness,
      provider,
      model,
    }),
  });

  if (!response.ok) {
    let detail = `Server error: ${response.status}`;
    try {
      const errData = await response.json();
      if (errData?.detail) detail = errData.detail;
    } catch {
      // keep default message
    }
    throw new Error(detail);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let finalResult = null;
  let streamError = null;

  const handleLine = (line) => {
    const trimmed = line.trim();
    if (!trimmed.startsWith('data:')) return;
    const payload = trimmed.slice(5).trim();
    if (!payload) return;
    let event;
    try {
      event = JSON.parse(payload);
    } catch {
      return;
    }
    if (event.type === 'result') finalResult = event.data;
    if (event.type === 'error') streamError = event.detail || 'Analysis failed.';
    onEvent?.(event);
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n');
    buffer = lines.pop() || '';
    lines.forEach(handleLine);
  }
  if (buffer) handleLine(buffer);

  if (streamError) throw new Error(streamError);
  return finalResult;
};

export const cleanReferencesBatch = (projectId, removeIds = []) =>
  client.post(`/projects/${projectId}/references/clean-batch`, {
    remove_ids: removeIds,
  });
