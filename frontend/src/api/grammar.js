import client from './client';

export const getGrammarTones = () => client.get('/grammar/tones');

/**
 * mode: 'fast' (rules, instant, safe to call while typing) | 'full' (adds the AI pass; counts toward usage)
 */
export const checkGrammar = ({
  text,
  tone = 'neutral',
  mode = 'fast',
  keywords = [],
  language = 'en-US',
  useLanguageTool = true,
  provider = 'groq',
  model = null,
  signal,
}) =>
  client.post(
    '/grammar/check',
    {
      text,
      tone,
      mode,
      keywords,
      language,
      use_languagetool: useLanguageTool,
      provider,
      model,
    },
    { signal }
  );

// Server-side apply (stateless). The UI normally applies fixes locally for instant feedback.
export const applyGrammarFixes = (text, issues) => client.post('/grammar/apply', { text, issues });
