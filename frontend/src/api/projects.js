import client from './client';
import { runTrackedHumanizeJob } from './humanize';

export const getProjects = () => client.get('/projects');

export const getProject = (id) => client.get(`/projects/${id}`);

export const createProject = (data) => client.post('/projects', data);

export const updateProject = (id, data) => client.put(`/projects/${id}`, data);

export const deleteProject = (id) => client.delete(`/projects/${id}`);

export const getPlainSummary = (id) => client.get(`/projects/${id}/plain-summary`);

export const generatePlainSummary = (id, data = {}) =>
  client.post(`/projects/${id}/plain-summary`, data);

export const cleanProjectArticle = (projectId, payload = {}, onProgress = null, signal = null) =>
  runTrackedHumanizeJob({
    startUrl: `/projects/${projectId}/clean/jobs`,
    fallbackUrl: null,
    payload: {
      ...payload,
      undetectable_api_key:
        payload?.undetectable_api_key ||
        localStorage.getItem('articleaid_key_undetectable') ||
        null,
    },
    onProgress,
    signal,
  });

export const applyCleanedArticle = (projectId, { sections = [], newlyAddedReferences = [] }) =>
  client.post(`/projects/${projectId}/apply-cleaned`, {
    sections,
    newly_added_references: newlyAddedReferences,
  });
