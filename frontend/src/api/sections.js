import client from './client';

export const getSections = (projectId) =>
  client.get(`/projects/${projectId}/sections`);

export const getSection = (projectId, sectionId) =>
  client.get(`/projects/${projectId}/sections/${sectionId}`);

export const createSection = (projectId, data) =>
  client.post(`/projects/${projectId}/sections`, data);

export const updateSection = (projectId, sectionId, data) =>
  client.put(`/projects/${projectId}/sections/${sectionId}`, data);

export const deleteSection = (projectId, sectionId) =>
  client.delete(`/projects/${projectId}/sections/${sectionId}`);
