import client from './client';

export const getReferences = (projectId) =>
  client.get(`/projects/${projectId}/references`);

export const addReference = (projectId, data) =>
  client.post(`/projects/${projectId}/references`, data);

export const updateReference = (projectId, refId, data) =>
  client.put(`/projects/${projectId}/references/${refId}`, data);

export const deleteReference = (projectId, refId) =>
  client.delete(`/projects/${projectId}/references/${refId}`);

export const syncInternalReferences = (projectId, text) =>
  client.post(`/projects/${projectId}/references/sync-internal`, { text });
