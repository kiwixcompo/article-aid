import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Upload,
  FileText,
  Sparkles,
  Loader2,
  BookOpen,
  ExternalLink,
  PlusCircle,
  Target,
  AlertCircle,
  Compass,
} from 'lucide-react';
import { extractThesisArticles } from '../api/research';
import { createProject } from '../api/projects';
import { addReference } from '../api/references';

export default function ThesisExtractor() {
  const navigate = useNavigate();
  const [file, setFile] = useState(null);
  const [focusMode, setFocusMode] = useState('auto'); // 'objectives' | 'gaps' | 'auto'
  const [numArticles, setNumArticles] = useState(5);
  const [loading, setLoading] = useState(false);
  const [creatingIdx, setCreatingIdx] = useState(null);
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);

  const handleExtract = async (e) => {
    e.preventDefault();
    if (!file) {
      setError('Please upload a thesis file (.pdf, .docx, or .txt).');
      return;
    }
    setError('');
    setLoading(true);
    setResult(null);

    try {
      let savedLlm = {};
      try {
        savedLlm = JSON.parse(localStorage.getItem('articleaid_llm') || '{}');
      } catch {
        savedLlm = {};
      }
      const provider = savedLlm.provider || 'groq';
      const model = savedLlm.model || 'openai/gpt-oss-120b';

      const formData = new FormData();
      formData.append('file', file);
      formData.append('focus_mode', focusMode);
      formData.append('num_articles', String(numArticles));
      formData.append('provider', provider);
      formData.append('model', model);

      const res = await extractThesisArticles(formData);
      setResult(res.data);
    } catch (err) {
      setError(err?.response?.data?.detail || err.message || 'Thesis extraction failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleCreateProjectFromArticle = async (article, idx) => {
    setCreatingIdx(idx);
    try {
      const projRes = await createProject({
        title: article.title,
        journal_name: '',
      });
      const projectId = projRes.data.id;

      for (const ref of article.references || []) {
        await addReference(projectId, {
          doi: ref.doi || null,
          raw_text: ref.title || '',
          formatted_apa: ref.formatted_apa || '',
          formatted_mla: ref.formatted_mla || '',
          formatted_vancouver: ref.formatted_vancouver || '',
          metadata_json: JSON.stringify(ref),
        }).catch(() => {});
      }

      navigate(`/journals?projectId=${projectId}&title=${encodeURIComponent(article.title)}`);
    } catch (err) {
      alert('Failed to create project: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setCreatingIdx(null);
    }
  };

  return (
    <div className="max-w-5xl mx-auto p-4 sm:p-6 md:p-8 space-y-6">
      <div>
        <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#7A1F2B] block mb-1">
          Thesis Decomposer
        </span>
        <h1 className="font-editorial text-xl sm:text-2xl lg:text-[28px] font-bold text-[#1C1B18] flex items-center gap-2.5 leading-snug">
          <BookOpen className="text-indigo-600 shrink-0" size={24} />
          <span>Extract Articles from Thesis</span>
        </h1>
        <p className="text-xs sm:text-sm text-gray-600 mt-1">
          Upload an existing thesis (.pdf, .docx, .txt) to generate publishable article titles from its objectives,
          its research gaps, or a smart full-thesis scan — complete with relevant verified references.
        </p>
      </div>

      <form onSubmit={handleExtract} className="bg-white border border-gray-200 rounded-2xl p-4 sm:p-6 shadow-xs space-y-5">
        {/* File Upload */}
        <div>
          <label className="block text-xs font-bold text-gray-700 uppercase tracking-wide mb-2">
            1. Upload Thesis Document
          </label>
          <label className="flex flex-col items-center justify-center text-center border-2 border-dashed border-gray-300 hover:border-indigo-400 rounded-xl p-4 sm:p-6 cursor-pointer bg-slate-50/70 transition">
            <Upload size={24} className="text-indigo-600 mb-2" />
            <span className="text-sm font-semibold text-gray-800 break-all">
              {file ? file.name : 'Click to select thesis (.pdf, .docx, .txt)'}
            </span>
            <span className="text-xs text-gray-500 mt-1">
              {file ? `${(file.size / 1024).toFixed(1)} KB` : 'Supports PDF, Word, and plain text'}
            </span>
            <input
              type="file"
              accept=".pdf,.docx,.txt,.md"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              className="hidden"
            />
          </label>
        </div>

        {/* Focus Mode Selection */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <button
            type="button"
            onClick={() => setFocusMode('objectives')}
            className={`p-3.5 rounded-xl border text-left transition ${
              focusMode === 'objectives'
                ? 'border-indigo-500 bg-indigo-50/70 ring-1 ring-indigo-500'
                : 'border-gray-200 hover:border-gray-300 bg-white'
            }`}
          >
            <div className="flex items-center gap-2 font-bold text-xs text-gray-900">
              <Target size={15} className="text-indigo-600" />
              <span>Check Objectives</span>
            </div>
            <p className="text-[11px] text-gray-600 mt-1">
              Generate article titles directly from thesis aims and research objectives.
            </p>
          </button>

          <button
            type="button"
            onClick={() => setFocusMode('gaps')}
            className={`p-3.5 rounded-xl border text-left transition ${
              focusMode === 'gaps'
                ? 'border-indigo-500 bg-indigo-50/70 ring-1 ring-indigo-500'
                : 'border-gray-200 hover:border-gray-300 bg-white'
            }`}
          >
            <div className="flex items-center gap-2 font-bold text-xs text-gray-900">
              <AlertCircle size={15} className="text-amber-600" />
              <span>Check Research Gaps</span>
            </div>
            <p className="text-[11px] text-gray-600 mt-1">
              Generate article titles addressing limitations, gaps, and future work.
            </p>
          </button>

          <button
            type="button"
            onClick={() => setFocusMode('auto')}
            className={`p-3.5 rounded-xl border text-left transition ${
              focusMode === 'auto'
                ? 'border-indigo-500 bg-indigo-50/70 ring-1 ring-indigo-500'
                : 'border-gray-200 hover:border-gray-300 bg-white'
            }`}
          >
            <div className="flex items-center gap-2 font-bold text-xs text-gray-900">
              <Compass size={15} className="text-emerald-600" />
              <span>Smart Full-Thesis Scan</span>
            </div>
            <p className="text-[11px] text-gray-600 mt-1">
              Automatically scan the entire thesis for objectives, gaps, and key findings.
            </p>
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 pt-2 border-t border-gray-100">
          <div className="flex items-center gap-2 text-xs text-gray-700">
            <span className="font-semibold">Articles to Extract:</span>
            <select
              value={numArticles}
              onChange={(e) => setNumArticles(Number(e.target.value))}
              className="border border-gray-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
            >
              {[3, 4, 5, 6, 8].map((n) => (
                <option key={n} value={n}>
                  {n} Articles
                </option>
              ))}
            </select>
          </div>

          <button
            type="submit"
            disabled={loading || !file}
            className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold px-5 py-2.5 rounded-xl shadow-xs disabled:opacity-50 transition"
          >
            {loading ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={15} />}
            <span>{loading ? 'Analyzing Thesis & Fetching References...' : 'Extract Article Titles & References'}</span>
          </button>
        </div>

        {error && (
          <div className="p-3 bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl">
            {error}
          </div>
        )}
      </form>

      {/* Extracted Articles */}
      {result && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-gray-900">
              Extracted Article Ideas ({result.extracted_count})
            </h2>
            <span className="text-xs text-gray-500">
              Source: {result.filename} · Mode: {result.focus_mode}
            </span>
          </div>

          {(result.articles || []).map((art, idx) => (
            <div key={idx} className="bg-white border border-gray-200 rounded-2xl p-5 shadow-xs space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200">
                      {art.focus_source || result.focus_mode}
                    </span>
                  </div>
                  <h3 className="text-sm font-bold text-gray-900">{art.title}</h3>
                  <p className="text-xs text-gray-600">{art.rationale}</p>
                </div>

                <button
                  onClick={() => handleCreateProjectFromArticle(art, idx)}
                  disabled={creatingIdx === idx}
                  className="shrink-0 flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold px-3.5 py-2 rounded-xl shadow-xs disabled:opacity-50 transition"
                >
                  {creatingIdx === idx ? <Loader2 size={14} className="animate-spin" /> : <PlusCircle size={14} />}
                  <span>Choose Journal &amp; Headings →</span>
                </button>
              </div>

              {/* Relevant References */}
              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 space-y-1.5">
                <div className="text-[11px] font-bold text-slate-700 flex items-center gap-1.5">
                  <FileText size={12} className="text-indigo-600" />
                  <span>Relevant References Fetched ({(art.references || []).length})</span>
                </div>
                {(art.references || []).length === 0 ? (
                  <p className="text-[11px] text-slate-500 italic">No external references matched automatically.</p>
                ) : (
                  <ul className="space-y-1">
                    {art.references.map((ref, rIdx) => (
                      <li key={rIdx} className="text-[11px] text-slate-700 flex items-start justify-between gap-2">
                        <span>
                          • {ref.title} {ref.year ? `(${ref.year})` : ''}
                        </span>
                        {ref.url && (
                          <a
                            href={ref.url}
                            target="_blank"
                            rel="noreferrer"
                            className="shrink-0 text-indigo-600 hover:underline flex items-center gap-0.5"
                          >
                            <span>Link</span>
                            <ExternalLink size={10} />
                          </a>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
