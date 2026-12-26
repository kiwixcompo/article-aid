/**
 * ResearchGate publication target profile.
 *
 * ResearchGate is a preprint repository, not a peer-reviewed journal.
 * This profile holds the exact fields and format ResearchGate asks for
 * when a full-text preprint is uploaded:
 *   title, authors + affiliations, one-paragraph abstract, keywords,
 *   main sections, and an APA 7th reference list.
 */

export const RESEARCHGATE_NAME = 'ResearchGate';
export const RESEARCHGATE_URL = 'https://www.researchgate.net';

export const RESEARCHGATE_SECTIONS = [
  { name: 'Abstract', word_limit: 300 },
  { name: 'Introduction', word_limit: 900 },
  { name: 'Literature Review', word_limit: 1200 },
  { name: 'Methodology', word_limit: 1100 },
  { name: 'Results', word_limit: 1200 },
  { name: 'Discussion', word_limit: 1200 },
  { name: 'Conclusion', word_limit: 500 },
  { name: 'References', word_limit: 0 },
];

export const RESEARCHGATE_PROFILE = {
  journal_name: RESEARCHGATE_NAME,
  journal_url: RESEARCHGATE_URL,
  target_type: 'researchgate',
  citation_style: 'APA 7th',
  abstract_type: 'Unstructured (single paragraph, 300 words max)',
  sections: RESEARCHGATE_SECTIONS,
  word_limits: {
    Abstract: 300,
    Introduction: 900,
    'Literature Review': 1200,
    Methodology: 1100,
    Results: 1200,
    Discussion: 1200,
    Conclusion: 500,
    References: 0,
    default: 1200,
    total: 9500,
  },
  export_template: 'researchgate',
  keywords_required: '3 to 6 keywords',
  notes:
    'ResearchGate preprint format: upload one PDF with the title, author names and affiliations, a one-paragraph abstract (max 300 words), 3-6 keywords, the main text with its sections, figures and tables, and an APA 7th reference list. Add the DOI or Zenodo link when you publish.',
};

export function isResearchGateTarget(journalName) {
  return /^(researchgate|research gate|researchgate preprint|researchgate\.net)$/i.test(
    String(journalName || '').trim()
  );
}
