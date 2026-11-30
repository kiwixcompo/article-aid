const FREE_TIER_PROVIDERS = new Set([
  'groq',
  'gemini',
  'nvidia',
  'huggingface',
  'ollama',
  'offline',
]);

export function isReasoningModelId(modelId, reasoningSet = null) {
  if (reasoningSet && reasoningSet.has(modelId)) return true;
  const low = String(modelId || '').toLowerCase();
  return [
    'reasoning',
    'thinking',
    'deepseek-r1',
    '-r1',
    'qwq',
    'magistral',
    'gpt-oss',
    'o1-',
    'o3-',
    'o4-',
    'gemini-2.5-pro',
    'gemini-2.5-flash',
    'gemini-3',
    'nemotron-3',
  ].some((tag) => low.includes(tag));
}

export function isFreeModelForProvider(providerId, modelId, freeSet = null, paidSet = null) {
  if (freeSet && freeSet.size > 0) return freeSet.has(modelId);
  if (paidSet && paidSet.size > 0) return !paidSet.has(modelId);
  if (providerId === 'openrouter') {
    return modelId === 'openrouter/free' || String(modelId).endsWith(':free');
  }
  return FREE_TIER_PROVIDERS.has(providerId);
}

/**
 * Filter a provider's model list by tier ('all' | 'free' | 'paid')
 * and then by capability mode ('all' | 'standard' | 'reasoning').
 */
export function filterProviderModels({
  provider,
  models = [],
  freeModels = [],
  paidModels = [],
  reasoningModels = [],
  tierFilter = 'all',
  modeFilter = 'all',
}) {
  const freeSet = new Set(freeModels);
  const paidSet = new Set(paidModels);
  const reasoningSet = new Set(reasoningModels);

  const freeList = models.filter((m) => isFreeModelForProvider(provider, m, freeSet, paidSet));
  const paidList = models.filter((m) => !isFreeModelForProvider(provider, m, freeSet, paidSet));

  const tierList =
    tierFilter === 'free' ? freeList : tierFilter === 'paid' ? paidList : models;

  const reasoningInTier = tierList.filter((m) => isReasoningModelId(m, reasoningSet));
  const standardInTier = tierList.filter((m) => !isReasoningModelId(m, reasoningSet));

  const filtered =
    modeFilter === 'reasoning'
      ? reasoningInTier
      : modeFilter === 'standard'
        ? standardInTier
        : tierList;

  return {
    filtered,
    counts: {
      all: models.length,
      free: freeList.length,
      paid: paidList.length,
      standard: standardInTier.length,
      reasoning: reasoningInTier.length,
    },
  };
}
