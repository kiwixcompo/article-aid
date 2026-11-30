import client from './client';

export const lookupJournal = (data) => client.post('/journal/lookup', data);
// data: { url?: string, name?: string }

export const recommendJournals = ({ title, project_id = null }) =>
  client.post('/journal/recommend', { title, project_id });

export const assessJournalFit = ({ project_id, journal }) =>
  client.post('/journal/assess-fit', { project_id, journal });

export const syncJournalSections = (projectId, sections, defaultWordLimit = 800) =>
  client.post(`/projects/${projectId}/sections/sync-journal`, {
    sections,
    default_word_limit: defaultWordLimit,
  });
