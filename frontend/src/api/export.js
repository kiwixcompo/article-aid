import client from './client';

export const exportDocx = (
  projectId,
  template = 'apa',
  sectionIds = null,
  includeReferences = true
) =>
  client.post(
    '/export/docx',
    {
      project_id: projectId,
      template,
      section_ids: sectionIds,
      include_references: includeReferences,
    },
    { responseType: 'blob' }
  );

export const getExportTemplates = () => client.get('/export/templates');

export const exportMarkdown = (
  projectId,
  template = 'apa',
  sectionIds = null,
  includeReferences = true
) =>
  client.post(
    '/export/markdown',
    {
      project_id: projectId,
      template,
      section_ids: sectionIds,
      include_references: includeReferences,
    },
    { responseType: 'blob' }
  );

export const exportPdf = (
  projectId,
  template = 'apa',
  sectionIds = null,
  includeReferences = true
) =>
  client.post(
    '/export/pdf',
    {
      project_id: projectId,
      template,
      section_ids: sectionIds,
      include_references: includeReferences,
    },
    { responseType: 'blob' }
  );

export const exportResourcesZip = (projectId) =>
  client.post(
    '/export/resources-zip',
    { project_id: projectId },
    { responseType: 'blob' }
  );
