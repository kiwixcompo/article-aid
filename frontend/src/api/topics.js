import client from './client';

export const getSavedTopics = (status = null) =>
  client.get('/topics/', { params: status ? { status } : {} });

export const saveTopic = (payload) => client.post('/topics/', payload);

export const updateSavedTopic = (topicId, payload) =>
  client.patch(`/topics/${topicId}`, payload);

export const deleteSavedTopic = (topicId) => client.delete(`/topics/${topicId}`);
