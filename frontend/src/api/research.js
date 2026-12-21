import client from './client';

export const discoverPublicationCount = (
  projectId,
  title,
  query = null,
  yearFrom = null,
  yearTo = null
) =>
  client.post('/research/discover-count', {
    project_id: projectId,
    title,
    query: query || null,
    year_from: yearFrom ? parseInt(yearFrom, 10) : null,
    year_to: yearTo ? parseInt(yearTo, 10) : null,
  });

export const autoResearch = (
  projectId,
  title,
  limit = 25,
  page = 1,
  query = null,
  yearFrom = null,
  yearTo = null,
  fetchAll = false
) =>
  client.post(
    '/research/auto-research',
    {
      project_id: projectId,
      title,
      limit,
      page,
      query: query || null,
      year_from: yearFrom ? parseInt(yearFrom, 10) : null,
      year_to: yearTo ? parseInt(yearTo, 10) : null,
      fetch_all: fetchAll,
    },
    {
      timeout: fetchAll ? 180000 : 60000,
    }
  );

export const verifyCitations = (projectId, text) =>
  client.post('/research/verify-citations', {
    project_id: projectId,
    text,
  });

export const searchPapers = (
  query,
  sources = ['openalex', 'semantic_scholar', 'arxiv'],
  limit = 10,
  yearFrom = null,
  yearTo = null
) =>
  client.post('/research/search', {
    query,
    sources,
    limit,
    year_from: yearFrom ? parseInt(yearFrom, 10) : null,
    year_to: yearTo ? parseInt(yearTo, 10) : null,
  });

export const summarizePapers = (papers, instruction, provider = 'groq', model = 'llama3-8b-8192') =>
  client.post('/research/summarize', {
    papers,
    instruction,
    provider,
    model,
  });

export const suggestTitles = (
  keywords,
  topicType = 'applied_solution',
  targetFocus = '',
  provider = 'groq',
  model = 'llama3-8b-8192'
) =>
  client.post('/research/suggest-titles', {
    keywords,
    topic_type: topicType,
    target_focus: targetFocus,
    provider,
    model,
  });

export const extractThesisArticles = (formData) =>
  client.post('/research/thesis-extract', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });

export const suggestKeywords = (
  seedKeyword,
  existingKeywords = [],
  targetFocus = '',
  geo = 'US',
  provider = 'groq',
  model = 'llama3-8b-8192'
) =>
  client.post('/research/suggest-keywords', {
    seed_keyword: seedKeyword,
    existing_keywords: existingKeywords,
    target_focus: targetFocus,
    geo,
    provider,
    model,
  });

export const getGoogleTrends = (geo = 'US', domain = '', limit = 20) =>
  client.get('/research/trends', {
    params: { geo, domain, limit },
  });

export const getTrendResearchIdeas = (
  geo = 'US',
  domainFilter = '',
  topicType = 'applied_solution',
  provider = 'groq',
  model = 'llama3-8b-8192',
  limit = 12
) =>
  client.post('/research/trends/ideas', {
    geo,
    domain_filter: domainFilter,
    topic_type: topicType,
    provider,
    model,
    limit,
  });

export const buildGapTopics = (
  keywords,
  yearFrom = null,
  limit = 12,
  topicType = 'gap_driven',
  targetFocus = '',
  provider = 'groq',
  model = 'llama3-8b-8192'
) =>
  client.post('/research/gap-topics', {
    keywords,
    year_from: yearFrom ? parseInt(yearFrom, 10) : null,
    limit,
    topic_type: topicType,
    target_focus: targetFocus,
    provider,
    model,
  });

