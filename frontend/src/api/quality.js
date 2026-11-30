import client from './client';

export const checkQuality = (projectId) =>
  client.post('/quality/check', { project_id: projectId });

export const extractKeywords = (text, topN = 10) =>
  client.post('/quality/keywords', { text, top_n: topN });

export const checkGrammar = ({
  text,
  provider = 'groq',
  model = 'openai/gpt-oss-120b',
  apiKey = null,
}) => {
  const key = apiKey || localStorage.getItem(`articleaid_key_${provider}`) || '';
  return client.post('/quality/grammar-check', {
    text,
    provider,
    model,
    api_key: key || null,
  });
};
