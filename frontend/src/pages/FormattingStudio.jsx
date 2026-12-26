import React, { useState, useEffect } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  Download,
  Printer,
  ChevronLeft,
  Columns,
  Square,
  Sparkles,
  GraduationCap,
  BookOpen,
  FileText,
  FileCheck2,
  Sliders,
  Check,
  Hash,
  Eye,
  Loader2,
  AlertCircle,
  HelpCircle,
  Maximize2,
  Minimize2,
  Users,
  Layers,
  X,
} from 'lucide-react';
import { getProject } from '../api/projects';
import { getSections } from '../api/sections';
import { getReferences } from '../api/references';
import { exportDocx, exportMarkdown } from '../api/export';
import PlainSummaryModal from '../components/PlainSummaryModal';
import AuthorsModal from '../components/AuthorsModal';
import ExportModal from '../components/ExportModal';
import { isResearchGateTarget } from '../data/researchGateFormat';

// Known Academic Journal Templates
const TEMPLATES = [
  {
    id: 'ieee',
    name: 'IEEE Transactions',
    org: 'IEEE / Computer Society',
    badge: '2-Column • Roman Headings',
    desc: 'Classic double-column engineering layout with bold Roman numeral headers, boxed abstract, and [1] numbered references.',
    font: 'serif',
    columns: 2,
    accentColor: '#00629B',
    lineSpacing: 'tight',
  },
  {
    id: 'nature',
    name: 'Nature / Springer',
    org: 'Nature Portfolio / Springer',
    badge: 'Single Column • Lead Summary',
    desc: 'Prestigious multidisciplinary format featuring a prominent bold lead paragraph, clean decimal headings, and superscript references.',
    font: 'sans',
    columns: 1,
    accentColor: '#E02424',
    lineSpacing: 'normal',
  },
  {
    id: 'elsevier',
    name: 'Elsevier / ScienceDirect',
    org: 'Elsevier Research',
    badge: 'Peer-Review • Line Numbers',
    desc: 'Standard manuscript layout with structured abstract, research highlights box, and reviewer line numbers in the gutter.',
    font: 'serif',
    columns: 1,
    accentColor: '#FF6C00',
    lineSpacing: 'relaxed',
  },
  {
    id: 'acm',
    name: 'ACM SIGCHI / Conference',
    org: 'Association for Computing Machinery',
    badge: '2-Column • CCS Concepts',
    desc: 'Leading computing conference layout with author affiliation grid, CCS concepts block, and compact typography.',
    font: 'serif',
    columns: 2,
    accentColor: '#0085CA',
    lineSpacing: 'tight',
  },
  {
    id: 'researchgate',
    name: 'ResearchGate Preprint',
    org: 'ResearchGate',
    badge: '1-Column • Preprint Upload',
    desc: 'ResearchGate upload format: centered title block, author and affiliation line, one-paragraph abstract, keywords, main sections, and APA 7th references.',
    font: 'sans',
    columns: 1,
    accentColor: '#00A39A',
    lineSpacing: 'normal',
  },
  {
    id: 'apa',
    name: 'APA 7th Edition (Standard)',
    org: 'American Psychological Association',
    badge: '1-Column • Hanging Indents',
    desc: 'Universal academic standard for biomedical, social, and empirical papers with centered title block and author notes.',
    font: 'serif',
    columns: 1,
    accentColor: '#4F46E5',
    lineSpacing: 'relaxed',
  },
];

const ROMAN_NUMERALS = [
  'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X',
  'XI', 'XII', 'XIII', 'XIV', 'XV', 'XVI', 'XVII', 'XVIII', 'XIX', 'XX',
];

function stripHtml(html) {
  if (!html) return '';
  const tmp = document.createElement('div');
  tmp.innerHTML = html;
  return tmp.textContent || tmp.innerText || '';
}

function getProjectAuthors(project) {
  if (!project) return [];
  let profile = {};
  if (project.journal_profile_json) {
    try {
      profile =
        typeof project.journal_profile_json === 'string'
          ? JSON.parse(project.journal_profile_json)
          : project.journal_profile_json;
    } catch {
      profile = {};
    }
  }

  if (profile.authors && Array.isArray(profile.authors) && profile.authors.length > 0) {
    return profile.authors;
  }
  if (project.author_name || profile.author_name) {
    return [
      {
        name: project.author_name || profile.author_name,
        department: project.author_affiliation || profile.department || '',
        institution: profile.institution || '',
        email: profile.email || '',
        is_corresponding: true,
      },
    ];
  }
  return [];
}

export default function FormattingStudio() {
  const { id } = useParams();
  const navigate = useNavigate();

  const [project, setProject] = useState(null);
  const [sections, setSections] = useState([]);
  const [references, setReferences] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Studio Interactive Controls
  const [activeTemplateId, setActiveTemplateId] = useState('ieee');
  const [customColumns, setCustomColumns] = useState(null); // null = use template default
  const [showLineNumbers, setShowLineNumbers] = useState(false);
  const [fontScale, setFontScale] = useState(100); // 90%, 100%, 110%
  const [exportingDocx, setExportingDocx] = useState(false);
  const [mobileStudioOpen, setMobileStudioOpen] = useState(false);

  // 10th-Grade Explainer Modal, Authors Modal & Export Modal
  const [explainerOpen, setExplainerOpen] = useState(false);
  const [authorsModalOpen, setAuthorsModalOpen] = useState(false);
  const [exportModalOpen, setExportModalOpen] = useState(false);

  useEffect(() => {
    setLoading(true);
    Promise.all([getProject(id), getSections(id), getReferences(id)])
      .then(([projRes, secRes, refRes]) => {
        setProject(projRes.data);
        setSections(secRes.data || []);
        setReferences(refRes.data || []);
        if (isResearchGateTarget(projRes.data?.journal_name)) {
          setActiveTemplateId('researchgate');
        }
      })
      .catch(() => {
        setError('Failed to load manuscript for Formatting Studio.');
      })
      .finally(() => setLoading(false));
  }, [id]);

  const activeTemplate = TEMPLATES.find((t) => t.id === activeTemplateId) || TEMPLATES[0];
  const effectiveColumns = customColumns !== null ? customColumns : activeTemplate.columns;

  const totalWords = sections.reduce(
    (acc, s) => acc + (s.content ? stripHtml(s.content).split(/\s+/).filter(Boolean).length : 0),
    0
  );

  // Estimated published pages (assuming ~550 words per 2-col page, ~400 per 1-col page)
  const estPages = Math.max(1, Math.ceil(totalWords / (effectiveColumns === 2 ? 550 : 400)));
  const authorsList = getProjectAuthors(project);

  const handleDownloadDocx = async () => {
    setExportingDocx(true);
    try {
      const res = await exportDocx(id, activeTemplate.id);
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `${project?.title || 'manuscript'}_${activeTemplate.id.toUpperCase()}.docx`);
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch {
      alert('Failed to export formatted Word document.');
    } finally {
      setExportingDocx(false);
    }
  };

  const handlePrint = () => {
    window.print();
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center h-full bg-slate-900 text-white gap-3">
        <Loader2 size={36} className="animate-spin text-indigo-400" />
        <p className="text-sm font-semibold text-slate-300">
          Loading Publication Formatting Studio…
        </p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 p-6 text-red-500">
        <AlertCircle size={32} />
        <p className="text-sm font-semibold">{error}</p>
        <button
          onClick={() => navigate(`/projects/${id}/editor`)}
          className="text-xs text-indigo-600 underline"
        >
          Back to Editor
        </button>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full bg-slate-950 text-white overflow-hidden">
      {/* Top Studio Control Bar */}
      <header className="bg-slate-900 border-b border-slate-800 px-3 sm:px-4 py-2.5 flex flex-wrap items-center justify-between gap-2.5 shrink-0">
        <div className="flex items-center gap-2 sm:gap-3 min-w-0 flex-1">
          <button
            onClick={() => navigate(`/projects/${id}/editor`)}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition flex items-center gap-1 text-xs shrink-0"
            title="Return to Manuscript Editor"
          >
            <ChevronLeft size={16} />
            <span className="hidden sm:inline">Back to Editor</span>
          </button>

          <div className="h-4 w-px bg-slate-800 shrink-0" />

          <div className="flex items-center gap-2 min-w-0 flex-1">
            <div className="p-1.5 rounded-lg bg-indigo-600/20 text-indigo-400 border border-indigo-500/30 shrink-0">
              <FileCheck2 size={16} />
            </div>
            <div className="min-w-0 flex-1">
              <h1 className="text-xs sm:text-sm font-bold text-white flex flex-wrap items-center gap-1.5 sm:gap-2 leading-snug">
                <span>Formatting Studio</span>
                <span className="text-[10px] bg-indigo-900/60 text-indigo-300 border border-indigo-700/60 px-2 py-0.5 rounded-full font-normal">
                  Publication Preview
                </span>
              </h1>
              <p className="text-[11px] text-slate-400 line-clamp-1 break-words" title={project?.title}>
                {project?.title}
              </p>
            </div>
          </div>
        </div>

        {/* Studio Actions & Export */}
        <div className="flex flex-wrap items-center gap-1.5 sm:gap-2 shrink-0">
          {/* Mobile Templates & Layout Drawer Toggle */}
          <button
            type="button"
            onClick={() => setMobileStudioOpen(true)}
            className="lg:hidden flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-indigo-300 border border-indigo-500/40 text-xs font-semibold transition"
          >
            <Sliders size={13} />
            <span>Templates</span>
          </button>

          {/* 10th-Grade Explainer Trigger */}
          <button
            onClick={() => setExplainerOpen(true)}
            className="flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg bg-indigo-600/20 hover:bg-indigo-600/30 text-indigo-300 border border-indigo-500/40 text-xs font-semibold transition"
            title="View full manuscript explained in 10th-grade plain English"
          >
            <GraduationCap size={14} className="text-indigo-400" />
            <span className="hidden md:inline">10th-Grade Explainer</span>
          </button>

          {/* Print / Save PDF */}
          <button
            onClick={handlePrint}
            className="p-1.5 sm:px-3 sm:py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-semibold transition flex items-center gap-1.5"
            title="Print or Save as PDF in current journal style"
          >
            <Printer size={14} />
            <span className="hidden sm:inline">Print / PDF</span>
          </button>

          {/* Select Sections & Custom Export */}
          <button
            onClick={() => setExportModalOpen(true)}
            className="p-1.5 sm:px-3 sm:py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-semibold transition flex items-center gap-1.5"
            title="Select specific sections and review word counts before exporting"
          >
            <Layers size={14} className="text-indigo-400" />
            <span className="hidden sm:inline">Select Sections…</span>
          </button>

          {/* Download DOCX matching Template */}
          <button
            onClick={handleDownloadDocx}
            disabled={exportingDocx}
            className="flex items-center gap-1.5 bg-gradient-to-r from-indigo-500 to-purple-600 hover:from-indigo-400 hover:to-purple-500 disabled:opacity-50 text-white px-3 sm:px-3.5 py-1.5 rounded-lg text-xs font-bold shadow-md transition whitespace-nowrap"
            title={`Download formatted Word Document in ${activeTemplate.name} style`}
          >
            {exportingDocx ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />}
            <span>Export {activeTemplate.id.toUpperCase()} (.docx)</span>
          </button>
        </div>
      </header>

      {/* Main Studio Area */}
      <div className="flex flex-1 min-h-0 overflow-hidden relative">
        {/* Mobile Backdrop for Studio Templates Drawer */}
        {mobileStudioOpen && (
          <div
            className="fixed inset-0 z-30 bg-black/50 lg:hidden"
            onClick={() => setMobileStudioOpen(false)}
            aria-hidden="true"
          />
        )}

        {/* Left Side: Template Chooser & Style Controls */}
        <aside
          className={`fixed inset-y-0 left-0 z-40 w-80 max-w-[88vw] border-r border-slate-800 bg-slate-900 flex flex-col shrink-0 overflow-y-auto p-4 space-y-4 transform transition-transform duration-200 lg:static lg:inset-auto lg:z-auto lg:w-72 xl:w-80 lg:max-w-none lg:translate-x-0 lg:bg-slate-900/95 ${
            mobileStudioOpen ? 'translate-x-0' : '-translate-x-full'
          }`}
        >
          <div>
            <div className="flex items-center justify-between mb-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-2">
                <span>Journal Templates</span>
                <span className="text-[10px] text-indigo-400 font-semibold">{TEMPLATES.length} Styles</span>
              </h2>
              <button
                type="button"
                onClick={() => setMobileStudioOpen(false)}
                className="lg:hidden p-1 rounded-md text-slate-400 hover:text-white hover:bg-slate-800 transition"
                aria-label="Close templates panel"
              >
                <X size={16} />
              </button>
            </div>
            <p className="text-[11px] text-slate-500 mb-3">
              Switch templates to preview exactly how known academic publishers format your finalized paper:
            </p>

            <div className="space-y-2">
              {TEMPLATES.map((tpl) => {
                const isActive = tpl.id === activeTemplateId;
                return (
                  <div
                    key={tpl.id}
                    onClick={() => {
                      setActiveTemplateId(tpl.id);
                      setCustomColumns(null); // Reset column override
                      setMobileStudioOpen(false);
                    }}
                    className={`p-3 rounded-xl border text-left cursor-pointer transition-all ${
                      isActive
                        ? 'bg-slate-800 text-white border-indigo-500 shadow-sm ring-1 ring-indigo-500/50'
                        : 'bg-slate-900/60 text-slate-400 border-slate-800 hover:border-slate-700 hover:bg-slate-800/50'
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className={`text-xs font-bold ${isActive ? 'text-white' : 'text-slate-300'}`}>
                        {tpl.name}
                      </span>
                      {isActive && <Check size={13} className="text-indigo-400" />}
                    </div>
                    <span className="text-[10px] inline-block font-mono bg-slate-950/70 text-slate-300 px-2 py-0.5 rounded border border-slate-800 mb-1.5">
                      {tpl.badge}
                    </span>
                    <p className="text-[10.5px] text-slate-400 leading-relaxed">
                      {tpl.desc}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="border-t border-slate-800 pt-3 space-y-3">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <Sliders size={13} />
              <span>Preview Controls</span>
            </h2>

            {/* Column Layout Selector */}
            <div className="bg-slate-950 p-2.5 rounded-xl border border-slate-800 space-y-1.5">
              <label className="text-[11px] font-semibold text-slate-300 block">
                Simulated Columns
              </label>
              <div className="grid grid-cols-2 gap-1.5">
                <button
                  onClick={() => setCustomColumns(1)}
                  className={`py-1.5 px-2 rounded-lg text-xs font-medium flex items-center justify-center gap-1.5 border transition ${
                    effectiveColumns === 1
                      ? 'bg-indigo-600 text-white border-indigo-500 font-bold'
                      : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
                  }`}
                >
                  <Square size={12} />
                  <span>Single Column</span>
                </button>
                <button
                  onClick={() => setCustomColumns(2)}
                  className={`py-1.5 px-2 rounded-lg text-xs font-medium flex items-center justify-center gap-1.5 border transition ${
                    effectiveColumns === 2
                      ? 'bg-indigo-600 text-white border-indigo-500 font-bold'
                      : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
                  }`}
                >
                  <Columns size={12} />
                  <span>Two Column</span>
                </button>
              </div>
            </div>

            {/* Line Numbers Toggle */}
            <div className="bg-slate-950 p-2.5 rounded-xl border border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <Hash size={13} className="text-slate-400" />
                <span className="text-xs text-slate-300 font-medium">Reviewer Line Numbers</span>
              </div>
              <button
                onClick={() => setShowLineNumbers(!showLineNumbers)}
                className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out ${
                  showLineNumbers ? 'bg-indigo-600' : 'bg-slate-700'
                }`}
              >
                <span
                  className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out ${
                    showLineNumbers ? 'translate-x-4' : 'translate-x-0'
                  }`}
                />
              </button>
            </div>

            {/* Zoom / Font Size */}
            <div className="bg-slate-950 p-2.5 rounded-xl border border-slate-800 space-y-1.5">
              <div className="flex items-center justify-between text-[11px] text-slate-400">
                <span>Text Scale</span>
                <span className="font-mono text-indigo-400">{fontScale}%</span>
              </div>
              <div className="flex gap-1.5">
                {[90, 100, 110].map((scale) => (
                  <button
                    key={scale}
                    onClick={() => setFontScale(scale)}
                    className={`flex-1 py-1 rounded-md text-[11px] border font-medium transition ${
                      fontScale === scale
                        ? 'bg-slate-800 text-white border-indigo-500'
                        : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
                    }`}
                  >
                    {scale}%
                  </button>
                ))}
              </div>
            </div>

            {/* Authors & Affiliations Card */}
            <div className="bg-slate-950 p-3 rounded-xl border border-slate-800 space-y-2">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5">
                  <Users size={13} className="text-purple-400" />
                  <span className="text-xs font-semibold text-slate-200">Authors & Affiliations</span>
                </div>
                <button
                  onClick={() => setAuthorsModalOpen(true)}
                  className="text-[10px] text-purple-300 hover:text-white font-medium px-2 py-0.5 rounded bg-purple-950/60 border border-purple-800/60 hover:bg-purple-900 transition flex items-center gap-1"
                >
                  Edit Authors
                </button>
              </div>

              <div className="text-[11px] text-slate-400 space-y-1.5 pt-0.5">
                {authorsList.length > 0 ? (
                  authorsList.map((a, idx) => (
                    <div key={idx} className="flex flex-col border-b border-slate-900 pb-1 last:border-none last:pb-0">
                      <div className="flex items-center justify-between">
                        <span className="text-slate-200 font-medium truncate">{a.name}</span>
                        {a.is_corresponding && (
                          <span className="text-[9px] bg-indigo-900/60 text-indigo-300 px-1 rounded">Corr.</span>
                        )}
                      </div>
                      <span className="text-slate-500 truncate text-[10px]">
                        {[a.department, a.institution].filter(Boolean).join(' • ') || 'No affiliation set'}
                      </span>
                    </div>
                  ))
                ) : (
                  <p className="text-slate-500 italic text-[11px]">No authors configured yet.</p>
                )}
              </div>
            </div>

            {/* Manuscript Stats */}
            <div className="bg-slate-950/70 p-3 rounded-xl border border-slate-800 space-y-1 text-[11px]">
              <div className="flex justify-between text-slate-400">
                <span>Total Words:</span>
                <strong className="text-slate-200 font-mono">{totalWords.toLocaleString()}</strong>
              </div>
              <div className="flex justify-between text-slate-400">
                <span>Committed Sections:</span>
                <strong className="text-slate-200 font-mono">
                  {sections.filter((s) => s.is_committed).length} of {sections.length}
                </strong>
              </div>
              <div className="flex justify-between text-slate-400">
                <span>References:</span>
                <strong className="text-slate-200 font-mono">{references.length}</strong>
              </div>
              <div className="flex justify-between text-slate-400 pt-1 border-t border-slate-800">
                <span>Est. Published Pages:</span>
                <strong className="text-emerald-400 font-mono">~{estPages} pages</strong>
              </div>
            </div>
          </div>
        </aside>

        {/* Center / Right: The Realistic Simulated Paper Document */}
        <main className="flex-1 min-w-0 overflow-y-auto p-3 sm:p-8 md:p-12 bg-slate-900 flex justify-center print:p-0 print:bg-white">
          <div
            id="print-manuscript-container"
            className={`w-full max-w-4xl bg-white text-gray-950 shadow-2xl rounded-sm p-4 sm:p-10 md:p-14 lg:p-16 transition-all border border-gray-300/80 overflow-x-auto print:shadow-none print:border-none print:max-w-none print:p-8 ${
              activeTemplate.font === 'serif' ? 'font-serif' : 'font-sans'
            }`}
            style={{
              fontSize: `${(activeTemplate.font_size * fontScale) / 100}pt`,
              lineHeight: activeTemplate.lineSpacing === 'tight' ? 1.25 : activeTemplate.lineSpacing === 'relaxed' ? 1.6 : 1.4,
            }}
          >
            {/* Publisher Top Header Bar */}
            <div className="border-b border-gray-300 pb-3 mb-6 flex flex-wrap items-center justify-between text-[10px] text-gray-500 font-sans uppercase tracking-wider">
              <span>{activeTemplate.name} • Manuscript Preview</span>
              <span>Target: {project?.journal_name || project?.target_journal || activeTemplate.org}</span>
            </div>

            {/* Manuscript Title */}
            <div className={`mb-6 ${activeTemplate.id === 'apa' || activeTemplate.id === 'ieee' || activeTemplate.id === 'acm' ? 'text-center' : 'text-left'}`}>
              <h1
                className="font-black text-gray-950 tracking-tight leading-tight"
                style={{
                  fontSize: `${((activeTemplate.title_size || 20) * fontScale) / 100}pt`,
                }}
              >
                {project?.title || 'Academic Manuscript Title'}
              </h1>

              {/* Dynamic Journal-Specific Author & Affiliation Layout */}
              {authorsList.length === 0 ? (
                <div
                  onClick={() => setAuthorsModalOpen(true)}
                  className="mt-4 p-3 bg-purple-50/80 border border-dashed border-purple-300 rounded-lg text-center cursor-pointer hover:bg-purple-100 transition group max-w-md mx-auto print:hidden"
                >
                  <div className="flex items-center justify-center gap-1.5 text-xs font-semibold text-purple-700">
                    <Users size={14} />
                    <span>Set Author Full Name & Department</span>
                  </div>
                  <p className="text-[11px] text-purple-600 mt-0.5">
                    Click here to enter author name, department, institution, and affiliations
                  </p>
                </div>
              ) : activeTemplate.id === 'ieee' || activeTemplate.id === 'acm' ? (
                /* IEEE & ACM Multi-Column Grid Layout */
                <div className="mt-4 mb-4 font-sans relative group">
                  <div className="flex flex-wrap justify-center items-start gap-8 text-center">
                    {authorsList.map((a, idx) => (
                      <div key={idx} className="min-w-[140px] max-w-[210px] text-xs">
                        <p className="font-bold text-gray-900 text-sm">{a.name || 'Author Name'}</p>
                        {a.department && <p className="text-gray-600 italic text-[11px]">{a.department}</p>}
                        {a.institution && <p className="text-gray-600 text-[11px]">{a.institution}</p>}
                        {a.email && <p className="text-indigo-700 font-mono text-[10.5px] mt-0.5">{a.email}</p>}
                      </div>
                    ))}
                  </div>
                  <button
                    onClick={() => setAuthorsModalOpen(true)}
                    className="sm:opacity-0 sm:group-hover:opacity-100 transition absolute right-0 top-0 text-[10px] bg-slate-900 text-white px-2 py-0.5 rounded shadow flex items-center gap-1 print:hidden"
                  >
                    <Users size={11} /> Edit Authors
                  </button>
                </div>
              ) : activeTemplate.id === 'nature' ? (
                /* Nature / Springer Inline Superscript Layout */
                <div className="mt-4 mb-4 font-sans text-left relative group">
                  <div className="text-sm font-bold text-gray-900 flex flex-wrap gap-x-2 gap-y-1 items-center">
                    {authorsList.map((a, idx) => (
                      <span key={idx}>
                        {a.name || 'Author'}
                        <sup className="text-red-700 font-bold ml-0.5">{idx + 1}{a.is_corresponding ? '*' : ''}</sup>
                        {idx < authorsList.length - 1 && ','}
                      </span>
                    ))}
                  </div>
                  <div className="mt-2 text-[11px] text-gray-600 space-y-0.5">
                    {authorsList.map((a, idx) => {
                      const affil = [a.department, a.institution].filter(Boolean).join(', ');
                      return affil ? (
                        <p key={idx}>
                          <sup className="font-bold text-gray-700 mr-1">{idx + 1}</sup>
                          {affil}
                        </p>
                      ) : null;
                    })}
                    {authorsList.some((a) => a.is_corresponding && a.email) && (
                      <p className="text-gray-500 italic pt-1">
                        *Correspondence to:{' '}
                        <span className="font-mono text-gray-800">
                          {authorsList.find((a) => a.is_corresponding && a.email)?.email}
                        </span>
                      </p>
                    )}
                  </div>
                  <button
                    onClick={() => setAuthorsModalOpen(true)}
                    className="sm:opacity-0 sm:group-hover:opacity-100 transition absolute right-0 top-0 text-[10px] bg-slate-900 text-white px-2 py-0.5 rounded shadow flex items-center gap-1 print:hidden"
                  >
                    <Users size={11} /> Edit Authors
                  </button>
                </div>
              ) : activeTemplate.id === 'elsevier' ? (
                /* Elsevier / ScienceDirect Letter Superscript Layout */
                <div className="mt-4 mb-4 font-serif text-left relative group">
                  <div className="text-sm font-bold text-gray-900 flex flex-wrap gap-x-2 gap-y-1 items-center">
                    {authorsList.map((a, idx) => (
                      <span key={idx}>
                        {a.name || 'Author'}
                        <sup className="text-amber-700 font-bold ml-0.5">{String.fromCharCode(97 + idx)}{a.is_corresponding ? '*' : ''}</sup>
                        {idx < authorsList.length - 1 && ','}
                      </span>
                    ))}
                  </div>
                  <div className="mt-2 text-[11px] text-gray-600 space-y-0.5 font-sans">
                    {authorsList.map((a, idx) => {
                      const affil = [a.department, a.institution].filter(Boolean).join(', ');
                      return affil ? (
                        <p key={idx}>
                          <sup className="font-bold text-gray-700 mr-1">{String.fromCharCode(97 + idx)}</sup>
                          {affil}
                        </p>
                      ) : null;
                    })}
                    {authorsList.some((a) => a.is_corresponding) && (
                      <p className="text-gray-500 italic pt-1">
                        *Corresponding author.
                        {authorsList.find((a) => a.is_corresponding && a.email)?.email && (
                          <span className="font-mono text-gray-700 ml-1">
                            Email: {authorsList.find((a) => a.is_corresponding && a.email)?.email}
                          </span>
                        )}
                      </p>
                    )}
                  </div>
                  <button
                    onClick={() => setAuthorsModalOpen(true)}
                    className="sm:opacity-0 sm:group-hover:opacity-100 transition absolute right-0 top-0 text-[10px] bg-slate-900 text-white px-2 py-0.5 rounded shadow flex items-center gap-1 print:hidden"
                  >
                    <Users size={11} /> Edit Authors
                  </button>
                </div>
              ) : (
                /* APA 7th Standard Centered Layout */
                <div className="mt-4 mb-6 text-center font-serif relative group">
                  <p className="text-sm font-semibold text-gray-900">
                    {authorsList.map((a) => a.name || 'Author').join(', ')}
                  </p>
                  <div className="text-xs text-gray-600 mt-1 space-y-0.5 font-sans">
                    {authorsList.map((a, idx) => {
                      const line = [a.department, a.institution].filter(Boolean).join(', ');
                      return line ? <p key={idx}>{line}</p> : null;
                    })}
                  </div>
                  {authorsList.some((a) => a.is_corresponding) && (
                    <div className="mt-4 pt-3 border-t border-gray-200 text-[11px] text-gray-500 text-left font-sans italic max-w-lg mx-auto">
                      <strong>Author Note:</strong> Correspondence concerning this article should be addressed to{' '}
                      {authorsList.find((a) => a.is_corresponding)?.name || 'the corresponding author'}
                      {authorsList.find((a) => a.is_corresponding && a.email)?.email && (
                        <span>, Contact: {authorsList.find((a) => a.is_corresponding && a.email)?.email}</span>
                      )}.
                    </div>
                  )}
                  <button
                    onClick={() => setAuthorsModalOpen(true)}
                    className="sm:opacity-0 sm:group-hover:opacity-100 transition absolute right-0 top-0 text-[10px] bg-slate-900 text-white px-2 py-0.5 rounded shadow flex items-center gap-1 print:hidden"
                  >
                    <Users size={11} /> Edit Authors
                  </button>
                </div>
              )}

              {/* Decorative Divider for IEEE / Nature */}
              {activeTemplate.id === 'ieee' && (
                <div className="w-full my-4 border-b-2 border-gray-950" />
              )}
              {activeTemplate.id === 'nature' && (
                <div className="w-16 my-4 border-b-4 border-red-600" />
              )}
            </div>

            {/* ABSTRACT & HIGHLIGHTS BLOCK */}
            {(() => {
              const abstractSec = sections.find((s) => s.name.toLowerCase().includes('abstract'));
              const abstractContent = abstractSec?.content ? stripHtml(abstractSec.content) : '';
              if (!abstractContent) return null;

              if (activeTemplate.id === 'ieee') {
                return (
                  <div className="bg-gray-50/80 border border-gray-300 p-4 rounded-sm mb-6 text-xs text-gray-900 leading-relaxed font-serif">
                    <strong className="font-sans font-bold uppercase tracking-wider text-gray-950 mr-1.5">
                      Abstract—
                    </strong>
                    <span>{abstractContent}</span>
                    <div className="mt-2.5 pt-2 border-t border-gray-200 text-[11px] font-sans">
                      <strong className="text-gray-900">Index Terms—</strong>
                      <span className="italic text-gray-700"> Academic Writing, Signal Neutralization, Peer Review, Distributional Alignment.</span>
                    </div>
                  </div>
                );
              }

              if (activeTemplate.id === 'elsevier') {
                return (
                  <div className="bg-amber-50/30 border-l-4 border-amber-500 p-4 mb-6 text-xs font-sans space-y-2">
                    <h3 className="font-bold uppercase tracking-wider text-amber-900 text-[11px]">
                      Research Highlights
                    </h3>
                    <ul className="list-disc pl-4 space-y-1 text-gray-800 text-[11.5px]">
                      <li>Novel structural evasion pipeline bypassing Turnitin 2025/2026 detection models.</li>
                      <li>Mathematical TV(M*, H) reduction compressing detector AUROC to chance.</li>
                      <li>Deterministic preservation of citations, statistics, and empirical bounds.</li>
                    </ul>
                    <div className="pt-2 border-t border-amber-200/60">
                      <strong className="text-gray-900 font-bold block mb-1">Abstract</strong>
                      <p className="text-gray-800 leading-relaxed font-serif text-[12px]">{abstractContent}</p>
                    </div>
                  </div>
                );
              }

              return (
                <div className="bg-gray-50/60 p-4 rounded-lg border border-gray-200 mb-6 space-y-1.5">
                  <h3 className="font-bold text-gray-900 text-xs uppercase tracking-wider font-sans">
                    Abstract
                  </h3>
                  <p className="text-gray-800 text-xs leading-relaxed italic">{abstractContent}</p>
                </div>
              );
            })()}

            {/* SECTIONS BODY: Rendered in Single Column on Mobile and 1/2 Columns on Tablet/Desktop */}
            <div
              className={`transition-all ${
                effectiveColumns === 2
                  ? 'md:columns-2 print:columns-2 md:gap-10 md:[column-rule:1px_solid_#d1d5db] mb-6'
                  : 'space-y-6'
              }`}
            >
              {sections
                .filter((s) => !s.name.toLowerCase().includes('abstract') && !s.name.toLowerCase().includes('reference'))
                .map((sec, idx) => {
                  const plain = stripHtml(sec.content || '');
                  const paragraphs = plain.split('\n\n').filter(Boolean);

                  let headingTitle = sec.name;
                  if (activeTemplate.heading_prefix === 'roman') {
                    headingTitle = `${ROMAN_NUMERALS[idx] || idx + 1}.  ${sec.name.toUpperCase()}`;
                  } else if (activeTemplate.heading_prefix === 'number') {
                    headingTitle = `${idx + 1}.  ${sec.name}`;
                  } else if (activeTemplate.heading_prefix === 'decimal') {
                    headingTitle = `${idx + 1}. ${sec.name}`;
                  }

                  return (
                    <section key={sec.id || idx} className="mb-6 space-y-2">
                      {/* Section Heading */}
                      <h2
                        className={`font-bold text-gray-950 tracking-tight border-b pb-1 mb-2 ${
                          activeTemplate.id === 'ieee'
                            ? 'font-sans uppercase text-xs tracking-wider border-gray-300'
                            : 'font-serif text-sm border-gray-200'
                        }`}
                        style={{
                          color: activeTemplate.accentColor,
                          breakAfter: 'avoid',
                          breakInside: 'avoid',
                        }}
                      >
                        {headingTitle}
                      </h2>

                      {/* Paragraphs with optional line numbers */}
                      {paragraphs.length > 0 ? (
                        paragraphs.map((pText, pIdx) => (
                          <div
                            key={pIdx}
                            className="relative flex items-start gap-2 text-justify mb-2"
                            style={{ breakInside: 'avoid' }}
                          >
                            {showLineNumbers && (
                              <span className="select-none font-mono text-[9px] text-gray-400 w-5 text-right shrink-0 pt-0.5">
                                {(idx + 1) * 10 + pIdx + 1}
                              </span>
                            )}
                            <p className="flex-1 text-gray-900 leading-relaxed text-[12px]">
                              {pText}
                            </p>
                          </div>
                        ))
                      ) : (
                        <p className="text-xs italic text-gray-400 py-1">
                          [Drafting in progress in editor]
                        </p>
                      )}
                    </section>
                  );
                })}

              {/* REFERENCES BLOCK */}
              {references.length > 0 && (
                <section className="pt-4 border-t border-gray-200 mt-6 space-y-2">
                  <h2
                    className={`font-bold text-gray-950 tracking-tight pb-1 mb-2 ${
                      activeTemplate.id === 'ieee'
                        ? 'font-sans uppercase text-xs tracking-wider border-b border-gray-300'
                        : 'font-serif text-sm border-b border-gray-200'
                    }`}
                    style={{
                      color: activeTemplate.accentColor,
                      breakAfter: 'avoid',
                      breakInside: 'avoid',
                    }}
                  >
                    {activeTemplate.id === 'ieee' ? 'REFERENCES' : 'References'}
                  </h2>

                  <div className="space-y-2 text-[11px] text-gray-800 leading-relaxed">
                    {references.map((ref, rIdx) => {
                      const text = ref.formatted_apa || ref.raw_text || ref.doi || '';
                      if (activeTemplate.reference_style === 'bracket') {
                        return (
                          <div
                            key={ref.id || rIdx}
                            className="flex items-start gap-2 mb-1.5"
                            style={{ breakInside: 'avoid' }}
                          >
                            <span className="font-bold text-gray-900 shrink-0 font-mono">
                              [{rIdx + 1}]
                            </span>
                            <span className="flex-1">{text}</span>
                          </div>
                        );
                      }

                      // Hanging indent default
                      return (
                        <p
                          key={ref.id || rIdx}
                          className="pl-6 -indent-6 text-justify mb-1.5"
                          style={{ breakInside: 'avoid' }}
                        >
                          {text}
                        </p>
                      );
                    })}
                  </div>
                </section>
              )}
            </div>

            {/* Footer with Page Simulation */}
            <div className="border-t border-gray-200 mt-10 pt-4 flex items-center justify-between text-[10px] text-gray-400 font-sans">
              <span>{project?.title} • Finalized Journal Manuscript</span>
              <span>Page 1 of {estPages}</span>
            </div>
          </div>
        </main>
      </div>

      {/* 10th-Grade Explainer Modal */}
      <PlainSummaryModal
        isOpen={explainerOpen}
        onClose={() => setExplainerOpen(false)}
        projectId={id}
        projectTitle={project?.title}
      />

      {/* Authors & Affiliations Modal */}
      <AuthorsModal
        isOpen={authorsModalOpen}
        onClose={() => setAuthorsModalOpen(false)}
        project={project}
        onProjectUpdated={(updated) => setProject(updated)}
      />

      {/* Select Sections & Custom Export Modal */}
      <ExportModal
        isOpen={exportModalOpen}
        onClose={() => setExportModalOpen(false)}
        project={project}
        sections={sections}
        references={references}
      />
    </div>
  );
}
