import client from './client';

export const generateOutline = (
  projectId,
  topic,
  provider = 'groq',
  model = 'openai/gpt-oss-120b',
  apiKey = null
) => {
  const key = apiKey || localStorage.getItem(`articleaid_key_${provider}`) || '';
  return client.post('/drafting/outline', {
    project_id: projectId,
    topic,
    provider,
    model,
    api_key: key || null,
  });
};

export const draftSection = (
  projectId,
  sectionId,
  provider = 'groq',
  model = 'openai/gpt-oss-120b',
  tone = 'academic (Pre-2016 Scholar)',
  stream = false,
  apiKey = null,
  wordLimit = null,
  options = {}
) => {
  const key = apiKey || localStorage.getItem(`articleaid_key_${provider}`) || '';
  return client.post('/drafting/section', {
    project_id: projectId,
    section_id: sectionId,
    provider,
    model,
    tone,
    stream,
    api_key: key || null,
    word_limit: wordLimit ? Number(wordLimit) : null,
    article_title: options.articleTitle || options.article_title || null,
    focus_directives: options.focusDirectives || options.focus || options.focus_directives || null,
    remove_directives: options.removeDirectives || options.remove || options.remove_directives || null,
    replace_directives: options.replaceDirectives || options.replace || options.replace_directives || null,
    verify_human: options.verifyHuman !== undefined ? options.verifyHuman : true,
    verify_in_background: options.verifyInBackground !== undefined ? options.verifyInBackground : false,
    target_ai_percent: options.targetAiPercent !== undefined ? options.targetAiPercent : 0.0,
  });
};

export const reviseSection = (
  projectId,
  sectionId,
  action,
  currentText,
  provider = 'groq',
  model = 'openai/gpt-oss-120b',
  apiKey = null,
  wordLimit = null,
  options = {}
) => {
  const key = apiKey || localStorage.getItem(`articleaid_key_${provider}`) || '';
  return client.post('/drafting/revise', {
    project_id: projectId,
    section_id: sectionId,
    action,
    current_text: currentText,
    provider,
    model,
    api_key: key || null,
    word_limit: wordLimit ? Number(wordLimit) : null,
    article_title: options.articleTitle || options.article_title || null,
    user_notes: options.userNotes || options.notes || options.user_notes || null,
    focus_directives: options.focusDirectives || options.focus || options.focus_directives || null,
    remove_directives: options.removeDirectives || options.remove || options.remove_directives || null,
    replace_directives: options.replaceDirectives || options.replace || options.replace_directives || null,
    verify_human: options.verifyHuman !== undefined ? options.verifyHuman : true,
    verify_in_background: options.verifyInBackground !== undefined ? options.verifyInBackground : false,
    target_ai_percent: options.targetAiPercent !== undefined ? options.targetAiPercent : 0.0,
  });
};

export const verifySectionBackground = (
  sectionId,
  text = null,
  provider = 'groq',
  model = 'openai/gpt-oss-120b',
  apiKey = null,
  targetAiPercent = 0.0
) => {
  const key = apiKey || localStorage.getItem(`articleaid_key_${provider}`) || '';
  return client.post(`/drafting/section/${sectionId}/verify-background`, {
    text,
    provider,
    model,
    api_key: key || null,
    target_ai_percent: targetAiPercent,
  });
};

export const getSectionCheckStatus = (sectionId) =>
  client.get(`/drafting/section/${sectionId}/check-status`);

export const getStyleGuide = () => client.get('/drafting/style-guide');
