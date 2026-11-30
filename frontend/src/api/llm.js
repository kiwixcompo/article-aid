import client from './client';

/**
 * Generate text via LLM with client API key support.
 */
export const generateText = async (
  provider,
  model,
  prompt,
  stream = false,
  onChunk = null,
  apiKey = null
) => {
  const key = apiKey || localStorage.getItem(`articleaid_key_${provider}`) || '';

  if (stream && onChunk) {
    const response = await fetch('http://localhost:8000/api/llm/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        provider,
        model,
        prompt,
        stream: true,
        api_key: key || null,
      }),
    });

    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error(errData.detail || `Server error: ${response.status}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let fullText = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const chunk = decoder.decode(value, { stream: true });
      fullText += chunk;
      onChunk(chunk, fullText);
    }
    return fullText;
  }

  const response = await client.post('/llm/generate', {
    provider,
    model,
    prompt,
    stream: false,
    api_key: key || null,
  });
  return response.data.text;
};

export const getKeyStatus = () => client.get('/llm/key-status');

export const saveApiKey = (provider, apiKey) =>
  client.post('/llm/save-key', { provider, api_key: apiKey });

export const fetchProviderModels = (provider, apiKey = null) =>
  client.post('/llm/models', { provider, api_key: apiKey || null });
