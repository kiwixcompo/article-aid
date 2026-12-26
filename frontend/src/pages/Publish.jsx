import React, { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { Loader2, UploadCloud, FileArchive, FileText, BookMarked, ArrowLeft, Globe, GraduationCap, ExternalLink } from 'lucide-react';
import client from '../api/client';
import { getProject } from '../api/projects';
import { isResearchGateTarget } from '../data/researchGateFormat';

export default function Publish() {
  const { id } = useParams();
  const projectId = Number(id);

  const [zenodoToken, setZenodoToken] = useState('');
  const [sandbox, setSandbox] = useState(true);
  const [publishNow, setPublishNow] = useState(false);
  const [baseUrl, setBaseUrl] = useState('');
  const [busy, setBusy] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [project, setProject] = useState(null);

  useEffect(() => {
    getProject(projectId)
      .then((res) => setProject(res.data))
      .catch(() => {});
  }, [projectId]);

  const researchGateTarget = isResearchGateTarget(project?.journal_name);

  const saveBlob = (res, fallbackName) => {
    const dispo = res.headers?.['content-disposition'] || '';
    const match = dispo.match(/filename="?([^";]+)"?/);
    const name = match ? match[1] : fallbackName;
    const url = URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const depositToZenodo = async () => {
    setBusy('zenodo'); setError(''); setResult(null);
    try {
      const { data } = await client.post('/publish', {
        project_id: projectId,
        api_token: zenodoToken || undefined,
        sandbox,
        publish_now: publishNow,
        base_url: baseUrl,
      });
      setResult(data);
    } catch (e) {
      setError(e?.response?.data?.detail || 'Zenodo deposit failed.');
    } finally { setBusy(null); }
  };

  const downloadBundle = async () => {
    setBusy('bundle'); setError('');
    try {
      const res = await client.post('/publish/scholar-bundle', { project_id: projectId, base_url: baseUrl }, { responseType: 'blob' });
      saveBlob(res, 'scholar_bundle.zip');
    } catch (e) {
      setError(e?.response?.data?.detail || 'Bundle generation failed.');
    } finally { setBusy(null); }
  };

  const downloadBibtex = async () => {
    setBusy('bib'); setError('');
    try {
      const res = await client.post('/publish/bibtex', { project_id: projectId }, { responseType: 'blob' });
      saveBlob(res, 'citation.bib');
    } catch (e) {
      setError(e?.response?.data?.detail || 'BibTeX generation failed.');
    } finally { setBusy(null); }
  };

  const downloadRis = async () => {
    setBusy('ris'); setError('');
    try {
      const res = await client.post('/publish/ris', { project_id: projectId }, { responseType: 'blob' });
      saveBlob(res, 'citation.ris');
    } catch (e) {
      setError(e?.response?.data?.detail || 'RIS generation failed.');
    } finally { setBusy(null); }
  };

  const zenodo = result?.zenodo;

  return (
    <div className="p-4 sm:p-8 md:p-10 max-w-4xl mx-auto space-y-6">
      <div className="flex items-center gap-3 pb-5 border-b border-[#E6E2D8]">
        <Link to={`/projects/${projectId}/editor`} className="text-[#6B6860] hover:text-[#7A1F2B]">
          <ArrowLeft size={18} />
        </Link>
        <div>
          <p className="text-[11px] uppercase tracking-[0.14em] text-[#6B6860] font-semibold">
            Free Publication & Indexing
          </p>
          <h1 className="text-2xl font-editorial font-semibold text-[#1C1B18] tracking-tight">
            Publish to Google Scholar & ResearchGate
          </h1>
          {project?.journal_name && (
            <p className="text-xs text-[#6B6860] mt-1">
              Target: {project.journal_name}
              {researchGateTarget ? ' — ResearchGate upload format is active for this manuscript.' : ''}
            </p>
          )}
        </div>
      </div>

      {error && (
        <div className="paper-sheet rounded-lg p-4 border-l-4 border-[#7A1F2B] text-sm text-[#7A1F2B]">
          {error}
        </div>
      )}

      <div className="paper-sheet rounded-lg p-5 space-y-4">
        <div className="flex items-center gap-2">
          <UploadCloud size={18} className="text-[#7A1F2B]" />
          <h2 className="font-editorial font-semibold text-[#1C1B18]">1. Deposit to Zenodo (free DOI)</h2>
        </div>
        <p className="text-xs text-[#6B6860] leading-relaxed">
          Zenodo is a free, Google-Scholar-crawled repository. Depositing here mints a permanent DataCite DOI
          and your article is automatically indexed by Google Scholar. Sandbox mode is anonymous and free for
          testing; production needs a free personal token from zenodo.org → Settings → Applications.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <input
            value={zenodoToken}
            onChange={(e) => setZenodoToken(e.target.value)}
            placeholder="Zenodo token (optional in sandbox)"
            className="border border-[#D8D3C8] rounded-md px-3 py-2 text-xs"
          />
          <input
            value={baseUrl}
            onChange={(e) => setBaseUrl(e.target.value)}
            placeholder="Public base URL (for self-hosted landing page)"
            className="border border-[#D8D3C8] rounded-md px-3 py-2 text-xs"
          />
        </div>
        <div className="flex flex-wrap items-center gap-4 text-xs text-[#6B6860]">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={sandbox} onChange={(e) => setSandbox(e.target.checked)} />
            Sandbox (anonymous test)
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={publishNow} onChange={(e) => setPublishNow(e.target.checked)} />
            Publish immediately (mint DOI)
          </label>
        </div>
        <button
          onClick={depositToZenodo}
          disabled={busy === 'zenodo'}
          className="flex items-center gap-1.5 bg-[#7A1F2B] hover:bg-[#611722] text-white rounded-md px-4 py-2 text-xs font-medium disabled:opacity-60"
        >
          {busy === 'zenodo' ? <Loader2 size={14} className="animate-spin" /> : <UploadCloud size={14} />}
          Deposit manuscript
        </button>

        {zenodo && (
          <div className="bg-[#F3F0EA] rounded-md p-4 text-xs space-y-1.5">
            <p><strong>Deposit #{zenodo.deposition_id}</strong> — state: {zenodo.state}</p>
            {zenodo.doi && (
              <p>
                <strong>DOI:</strong>{' '}
                <a className="text-[#7A1F2B] underline" href={zenodo.doi_url} target="_blank" rel="noopener">
                  {zenodo.doi} <ExternalLink size={10} className="inline" />
                </a>
              </p>
            )}
            <p>
              <strong>Record:</strong>{' '}
              <a className="text-[#7A1F2B] underline" href={zenodo.record_url} target="_blank" rel="noopener">
                {zenodo.record_url}
              </a>
            </p>
            <p className="text-[#6B6860]">
              PDF uploaded: {zenodo.pdf_filename} ({Math.round((zenodo.pdf_size_bytes || 0) / 1024)} KB)
            </p>
          </div>
        )}
      </div>

      <div className="paper-sheet rounded-lg p-5 space-y-3">
        <div className="flex items-center gap-2">
          <Globe size={18} className="text-[#7A1F2B]" />
          <h2 className="font-editorial font-semibold text-[#1C1B18]">2. Google Scholar self-hosting bundle</h2>
        </div>
        <p className="text-xs text-[#6B6860] leading-relaxed">
          Downloads a ZIP with a Scholar-compliant index.html (Highwire Press citation_* tags), the PDF,
          sitemap.xml, robots.txt, and a deployment guide. Host it free on GitHub Pages or Cloudflare Pages and
          Google Scholar will crawl it.
        </p>
        <button
          onClick={downloadBundle}
          disabled={busy === 'bundle'}
          className="flex items-center gap-1.5 border border-[#D8D3C8] bg-white hover:bg-[#F3F0EA] text-[#1C1B18] rounded-md px-4 py-2 text-xs font-medium disabled:opacity-60"
        >
          {busy === 'bundle' ? <Loader2 size={14} className="animate-spin" /> : <FileArchive size={14} />}
          Download Scholar bundle (.zip)
        </button>
      </div>

      <div className="paper-sheet rounded-lg p-5 space-y-3">
        <div className="flex items-center gap-2">
          <GraduationCap size={18} className="text-[#7A1F2B]" />
          <h2 className="font-editorial font-semibold text-[#1C1B18]">3. ResearchGate zero-retyping files</h2>
        </div>
        <p className="text-xs text-[#6B6860] leading-relaxed">
          ResearchGate has no public upload API. Paste your Zenodo DOI into its "Add research" dialog to
          auto-import metadata, then attach the PDF. These BibTeX/RIS files give exact bibliographic data for
          ResearchGate, Zotero, Mendeley, and EndNote.
        </p>
        <div className="flex flex-wrap gap-2.5">
          <button
            onClick={downloadBibtex}
            disabled={busy === 'bib'}
            className="flex items-center gap-1.5 border border-[#D8D3C8] bg-white hover:bg-[#F3F0EA] text-[#1C1B18] rounded-md px-4 py-2 text-xs font-medium disabled:opacity-60"
          >
            {busy === 'bib' ? <Loader2 size={14} className="animate-spin" /> : <BookMarked size={14} />}
            Download BibTeX (.bib)
          </button>
          <button
            onClick={downloadRis}
            disabled={busy === 'ris'}
            className="flex items-center gap-1.5 border border-[#D8D3C8] bg-white hover:bg-[#F3F0EA] text-[#1C1B18] rounded-md px-4 py-2 text-xs font-medium disabled:opacity-60"
          >
            {busy === 'ris' ? <Loader2 size={14} className="animate-spin" /> : <FileText size={14} />}
            Download RIS (.ris)
          </button>
        </div>
      </div>
    </div>
  );
}
