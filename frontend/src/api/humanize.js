import client from './client';

// NOTE: provider API keys belong on the server (environment variables).
// Nothing is read from or written to localStorage here. Pass `apiKey` explicitly
// only for one-off requests; it is not persisted.

export const getProviders = () => client.get('/humanize/providers');
export const getUsage = () => client.get('/humanize/usage');
export const getHumanizeProfiles = () => client.get('/humanize/profiles');

const _sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const _formatJobError = (detail) => {
  const err = new Error(detail || 'Humanization failed.');
  err.response = { data: { detail: err.message } };
  return err;
};

export const cancelHumanizeJob = (jobId) =>
  client.post(`/humanize/jobs/${jobId}/cancel`, {}, { timeout: 10000 });

export async function runTrackedHumanizeJob({
  startUrl,
  fallbackUrl,
  payload,
  onProgress,
  fallbackTimeout = 240000,
  signal = null,
}) {
  let startRes;
  try {
    startRes = await client.post(startUrl, payload, { timeout: 30000 });
  } catch (err) {
    if (err?.response?.status === 404 && fallbackUrl) {
      return client.post(fallbackUrl, payload, { timeout: fallbackTimeout });
    }
    throw err;
  }

  const initialSnap = startRes.data || {};
  const jobId = initialSnap.job_id;
  if (!jobId) {
    return startRes;
  }

  onProgress?.({ ...initialSnap, job_id: jobId });

  let consecutiveErrors = 0;
  while (true) {
    if (signal?.aborted) {
      throw _formatJobError('Humanization polling cancelled.');
    }
    await _sleep(350);
    if (signal?.aborted) {
      throw _formatJobError('Humanization polling cancelled.');
    }

    try {
      const pollRes = await client.get(`/humanize/jobs/${jobId}`, { timeout: 20000 });
      consecutiveErrors = 0;
      const snap = { ...(pollRes.data || {}), job_id: jobId };
      onProgress?.(snap);

      if (snap.status === 'completed') {
        return { data: snap.result };
      }
      if (snap.status === 'failed') {
        throw _formatJobError(snap.error || snap.detail || 'Humanization failed.');
      }
    } catch (pollErr) {
      if (pollErr?.response?.status === 404) {
        throw _formatJobError('Humanization job session expired.');
      }
      if (pollErr?.message && pollErr?.response?.data?.detail === pollErr.message) {
        throw pollErr;
      }
      consecutiveErrors += 1;
      if (consecutiveErrors >= 5) {
        throw pollErr;
      }
    }
  }
}

export const humanizeText = ({
  text,
  mode = 'standard',
  tone = 'academic',
  style = 'balanced',
  length = 'maintain',
  targetWordCount = null,
  language = null,
  customKeywords = [],
  provider = 'kiwix',
  llmProvider = null,
  model = null,
  apiKey = null,
  instructions = null,
  verifyZeroGpt = false,
  profile = null,
  authorSample = null,
  sectionType = null,
  maxIterations = null,
  targetAiPercent = null,
  stealthTier = null,
  readability = null,
  purpose = null,
  candidatesPerPass = null,
  untilZero = false,
  onProgress = null,
  signal = null,
}) =>
  runTrackedHumanizeJob({
    startUrl: '/humanize/jobs',
    fallbackUrl: '/humanize/process',
    payload: {
      text,
      mode,
      tone,
      style,
      length,
      target_word_count: targetWordCount ? parseInt(targetWordCount, 10) : null,
      language,
      custom_keywords: customKeywords,
      provider,
      llm_provider: llmProvider || null,
      model: model || null,
      api_key: apiKey || null,
      instructions,
      verify_zerogpt: untilZero ? true : verifyZeroGpt,
      profile,
      author_sample: authorSample || null,
      section_type: sectionType || null,
      max_iterations: untilZero ? 15 : maxIterations,
      target_ai_percent: untilZero ? 0.0 : targetAiPercent,
      until_zero: Boolean(untilZero),
      stealth_tier: stealthTier || null,
      readability: readability || null,
      purpose: purpose || null,
      candidates_per_pass: candidatesPerPass ? parseInt(candidatesPerPass, 10) : null,
    },
    onProgress,
    fallbackTimeout: 240000,
    signal,
  });

export const runStructuralPass = ({
  text,
  customKeywords = [],
  authorSample = null,
  sectionType = null,
}) =>
  client.post('/humanize/structural-pass', {
    text,
    custom_keywords: customKeywords,
    author_sample: authorSample,
    section_type: sectionType,
  });

export const analyzeQuality = (text, originalText = null) =>
  client.post('/humanize/analyze-quality', {
    text,
    original_text: originalText,
  });

export const analyzeSurrogates = (
  text,
  originalText = null,
  includeGpt2 = true,
  includeSentences = true
) =>
  client.post(
    '/humanize/surrogate-analyze',
    {
      text,
      original_text: originalText || null,
      include_gpt2: includeGpt2,
      include_sentences: includeSentences,
    },
    { timeout: 120000 }
  );

export const rewriteTone = ({
  text,
  toneKey = 'simple_english',
  customToneDesc = '',
  customKeywords = [],
  provider = 'dadananjesha',
  model = 'dadananjesha-spacy-engine',
  apiKey = null,
}) =>
  client.post('/humanize/rewrite', {
    text,
    tone_key: toneKey,
    custom_tone_desc: customToneDesc || null,
    custom_keywords: customKeywords,
    provider,
    model,
    api_key: apiKey || null,
  });

export const checkZeroGPT = (text) => client.post('/humanize/zerogpt-check', { text });

export const checkUndetectableDetector = (text, apiKey = null) =>
  client.post('/humanize/undetectable-check', {
    text,
    api_key: apiKey || localStorage.getItem('articleaid_key_undetectable') || null,
  });

export const runMultiDetectorCheck = (text, apiKey = null) =>
  client.post(
    '/humanize/detect',
    {
      text,
      api_key: apiKey || localStorage.getItem('articleaid_key_undetectable') || null,
    },
    { timeout: 30000 }
  );

export const repairTablesAndFigures = (text, originalText = null) =>
  client.post('/humanize/repair-tables-figures', {
    text,
    original_text: originalText || null,
  });

export const humanizeCleverDual = ({
  text,
  writingStyle = 'normal',
  provider = 'auto',
  model = null,
  apiKey = null,
  customKeywords = [],
  sectionType = null,
  onProgress = null,
  signal = null,
}) =>
  runTrackedHumanizeJob({
    startUrl: '/humanize/clever-dual/jobs',
    fallbackUrl: '/humanize/clever-dual',
    payload: {
      text,
      writing_style: writingStyle,
      provider,
      model: model || null,
      api_key: apiKey || null,
      custom_keywords: customKeywords,
      section_type: sectionType || null,
    },
    onProgress,
    fallbackTimeout: 180000,
    signal,
  });

export const humanizeWithZeroGPTLoop = ({
  text,
  tone = 'academic',
  provider = 'groq',
  model = null,
  apiKey = null,
  customKeywords = [],
  instructions = null,
  maxIterations = 3,
  targetAiPercent = 15.0,
  verify = true,
  sectionType = null,
}) =>
  client.post('/humanize/zerogpt-loop', {
    text,
    tone,
    provider,
    model: model || null,
    api_key: apiKey || null,
    custom_keywords: customKeywords,
    instructions,
    max_iterations: maxIterations,
    target_ai_percent: targetAiPercent,
    verify,
    section_type: sectionType || null,
  });
