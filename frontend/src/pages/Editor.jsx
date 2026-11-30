import React, { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Download,
  Plus,
  FileText,
  FileCode,
  Loader2,
  AlertCircle,
  Eye,
  ChevronRight,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  BookMarked,
  GraduationCap,
  FileCheck2,
  Users,
  Layers,
  Edit2,
  Check,
  X,
  Trash2,
  Sparkles,
} from 'lucide-react';
import SectionEditor from '../components/SectionEditor';
import ReferencePanel from '../components/ReferencePanel';
import ProviderSelector from '../components/ProviderSelector';
import FullContentModal from '../components/FullContentModal';
import PlainSummaryModal from '../components/PlainSummaryModal';
import AuthorsModal from '../components/AuthorsModal';
import ExportModal from '../components/ExportModal';
import ArticleCleanerModal from '../components/ArticleCleanerModal';
import JournalProfileCard from '../components/JournalProfileCard';
import { getProject, updateProject } from '../api/projects';
import { getSections, updateSection, createSection, deleteSection } from '../api/sections';
import { getReferences } from '../api/references';
import { exportDocx, exportMarkdown, exportResourcesZip } from '../api/export';

function countWordsFromHtml(html) {
  if (!html) return 0;
  const text = html.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
  return text ? text.split(' ').length : 0;
}

export default function Editor() {
  const { id } = useParams();
  const navigate = useNavigate();

  const [project, setProject] = useState(null);
  const [sections, setSections] = useState([]);
  const [references, setReferences] = useState([]);
  const [journalProfile, setJournalProfile] = useState(null);
  const [activeSection, setActiveSection] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [savingMap, setSavingMap] = useState({});
  const [addingSection, setAddingSection] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [fullContentOpen, setFullContentOpen] = useState(false);
  const [cleanerOpen, setCleanerOpen] = useState(false);
  const [cleanerRefreshKey, setCleanerRefreshKey] = useState(0);
  const [plainSummaryOpen, setPlainSummaryOpen] = useState(false);
  const [authorsModalOpen, setAuthorsModalOpen] = useState(false);
  const [exportModalOpen, setExportModalOpen] = useState(false);
  const [exportModalInitialSection, setExportModalInitialSection] = useState(null);

  // Editable Project Title State
  const [isEditingTitle, setIsEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState('');
  const [savingTitle, setSavingTitle] = useState(false);

  useEffect(() => {
    setTitleDraft(project?.title || '');
  }, [project?.title]);

  const handleSaveTitle = async () => {
    const trimmed = titleDraft.trim();
    if (!trimmed || trimmed === project?.title) {
      setIsEditingTitle(false);
      return;
    }
    setSavingTitle(true);
    try {
      await updateProject(id, { title: trimmed });
      setProject((prev) => (prev ? { ...prev, title: trimmed } : prev));
      setIsEditingTitle(false);
    } catch {
      alert('Failed to update project title.');
    } finally {
      setSavingTitle(false);
    }
  };

  // Sidebars minimizable state
  const [leftPanelOpen, setLeftPanelOpen] = useState(() => {
    return localStorage.getItem('articleaid_editor_left_open') !== 'false';
  });
  const [rightPanelOpen, setRightPanelOpen] = useState(() => {
    return localStorage.getItem('articleaid_editor_right_open') !== 'false';
  });

  const toggleLeftPanel = () => {
    setLeftPanelOpen((prev) => {
      const next = !prev;
      localStorage.setItem('articleaid_editor_left_open', String(next));
      return next;
    });
  };

  const toggleRightPanel = () => {
    setRightPanelOpen((prev) => {
      const next = !prev;
      localStorage.setItem('articleaid_editor_right_open', String(next));
      return next;
    });
  };

  const [llm, setLlm] = useState(() => {
    const saved = localStorage.getItem('articleaid_llm');
    return saved
      ? JSON.parse(saved)
      : { provider: 'groq', model: 'openai/gpt-oss-120b' };
  });

  useEffect(() => {
    localStorage.setItem('articleaid_llm', JSON.stringify(llm));
  }, [llm]);

  useEffect(() => {
    const fetchData = async () => {
      setLoading(true);
      setError('');
      try {
        const [projRes, secRes, refRes] = await Promise.all([
          getProject(id),
          getSections(id),
          getReferences(id),
        ]);
        setProject(projRes.data);
        setSections(secRes.data || []);
        setReferences(refRes.data || []);

        if (projRes.data?.target_journal) {
          setJournalProfile({
            title: projRes.data.target_journal,
            citation_style: projRes.data.citation_style || 'APA 7th',
            description: 'Target publication standards and formatting guidelines applied.',
          });
        }
      } catch {
        setError('Failed to load project details. Please try again.');
      } finally {
        setLoading(false);
      }
    };

    fetchData();
  }, [id]);

  const handleContentChange = (sectionId, content) => {
    setSections((prev) =>
      prev.map((s) => (s.id === sectionId ? { ...s, content } : s))
    );
  };

  const handleSectionUpdate = async (sectionOrId, data) => {
    let targetId;
    let patch;

    if (typeof sectionOrId === 'object' && sectionOrId !== null) {
      targetId = sectionOrId.id;
      patch = sectionOrId;
    } else {
      targetId = sectionOrId;
      patch = data || {};
    }

    if (!targetId) return;

    // Update state immediately
    setSections((prev) =>
      prev.map((s) => (s.id === targetId ? { ...s, ...patch } : s))
    );

    // Save to backend database
    try {
      await updateSection(id, targetId, patch);
    } catch (err) {
      console.error('Failed to persist section update:', err);
    }
  };

  const handleInsertCitation = (marker) => {
    const cur = sections[activeSection] || sections[0];
    if (!cur) return;
    const oldContent = cur.content || '';
    let newContent = oldContent;
    if (newContent.endsWith('</p>')) {
      newContent = newContent.slice(0, -4) + ` ${marker}</p>`;
    } else {
      newContent = newContent + ` <p>${marker}</p>`;
    }
    handleContentChange(cur.id, newContent);
  };

  const handleAddSection = async (title = 'Custom Section', wordLimit = 500) => {
    setAddingSection(true);
    try {
      const res = await createSection(id, {
        name: title,
        order_index: sections.length,
        word_limit: wordLimit,
        content: '',
      });
      setSections((prev) => [...prev, res.data]);
      setActiveSection(sections.length);
    } catch {
      alert('Failed to add custom section.');
    } finally {
      setAddingSection(false);
    }
  };

  const [editingSecId, setEditingSecId] = useState(null);
  const [editingSecName, setEditingSecName] = useState('');
  const [editingSecLimit, setEditingSecLimit] = useState(600);
  const [showAddSecForm, setShowAddSecForm] = useState(false);
  const [newSecName, setNewSecName] = useState('');
  const [newSecLimit, setNewSecLimit] = useState(600);

  const handleRenameOrUpdateHeading = async (sec) => {
    const trimmed = editingSecName.trim();
    if (!trimmed) {
      setEditingSecId(null);
      return;
    }
    const nextLimit = Math.max(0, Number(editingSecLimit) || 0);
    await handleSectionUpdate(sec.id, { name: trimmed, word_limit: nextLimit });
    setEditingSecId(null);
  };

  const handleDeleteHeading = async (sec, idx) => {
    if (sections.length <= 1) {
      alert('At least one heading is required in the manuscript.');
      return;
    }
    if (!window.confirm(`Remove heading "${sec.name}"?`)) return;
    try {
      await deleteSection(id, sec.id);
      setSections((prev) => prev.filter((s) => s.id !== sec.id));
      if (activeSection >= idx && activeSection > 0) {
        setActiveSection(activeSection - 1);
      }
    } catch {
      alert('Failed to remove heading.');
    }
  };

  const handleInitDefaultSections = async () => {
    const defaults = [
      { name: 'Abstract', word_limit: 250 },
      { name: 'Introduction', word_limit: 800 },
      { name: 'Literature Review', word_limit: 1200 },
      { name: 'Methodology', word_limit: 1000 },
      { name: 'Results', word_limit: 1000 },
      { name: 'Discussion', word_limit: 1200 },
      { name: 'Conclusion', word_limit: 500 },
      { name: 'References', word_limit: 400 },
    ];
    setAddingSection(true);
    try {
      const created = [];
      for (let i = 0; i < defaults.length; i++) {
        const d = defaults[i];
        const res = await createSection(id, {
          name: d.name,
          order_index: i,
          word_limit: d.word_limit,
          content: '',
        });
        created.push(res.data);
      }
      setSections(created);
      setActiveSection(0);
    } catch {
      alert('Failed to initialize default sections.');
    } finally {
      setAddingSection(false);
    }
  };

  const handleDownloadDocx = async (template = 'apa') => {
    try {
      const res = await exportDocx(id, template);
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `${project?.title || 'manuscript'}_${template.toUpperCase()}.docx`);
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch {
      alert('Export to Word failed.');
    }
  };

  const handleDownloadMarkdown = async () => {
    try {
      const res = await exportMarkdown(id);
      const blob = new Blob([res.data], { type: 'text/markdown' });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `${project?.title || 'manuscript'}.md`);
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch {
      alert('Export to Markdown failed.');
    }
  };

  const currentSection = sections[activeSection] || (sections.length > 0 ? sections[0] : null);

  const totalManuscriptWords = sections.reduce(
    (acc, s) => acc + countWordsFromHtml(s.content),
    0
  );

  if (loading) {
    return (
      <div className="flex justify-center items-center h-full">
        <Loader2 size={32} className="animate-spin text-indigo-400" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 text-red-500">
        <AlertCircle size={28} />
        <p>{error}</p>
        <button onClick={() => navigate('/')} className="text-sm text-indigo-600 underline">
          Back to Dashboard
        </button>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col bg-[#FAF8F4] min-w-0 overflow-x-hidden">
      {/* Top Header Bar: Editorial Press, No Clipping on Export Dropdown */}
      <header className="border-b border-[#E6E2D8] bg-[#FAF8F4] px-3 sm:px-4 py-2 flex flex-wrap items-center justify-between gap-2 shrink-0 min-w-0 overflow-visible relative z-30">
        {/* Left Zone: Outline Toggle, Breadcrumb, Title */}
        <div className="flex items-center gap-2 min-w-0 shrink">
          <button
            onClick={toggleLeftPanel}
            className="p-1.5 rounded-md border border-[#D8D3C8] bg-white text-[#545149] hover:text-[#1C1B18] hover:bg-[#F3F0EA] transition shrink-0"
            title={leftPanelOpen ? 'Minimize Sections Outline' : 'Expand Sections Outline'}
          >
            {leftPanelOpen ? <PanelLeftClose size={14} /> : <PanelLeftOpen size={14} />}
          </button>

          <div className="flex items-center gap-1.5 text-xs text-[#6B6860] min-w-0 shrink">
            <button
              onClick={() => navigate('/')}
              className="hover:text-[#7A1F2B] shrink-0 font-medium transition hidden sm:inline"
            >
              Desk
            </button>
            <ChevronRight size={12} className="shrink-0 text-[#9E998E] hidden sm:inline" />
            <span
              onClick={() => {
                setTitleDraft(project?.title || '');
                setIsEditingTitle(true);
              }}
              className="font-editorial font-semibold text-base text-[#1C1B18] truncate max-w-[160px] sm:max-w-[240px] md:max-w-[320px] cursor-pointer hover:text-[#7A1F2B] transition inline-flex items-center gap-1 group shrink min-w-0"
              title={`Manuscript: ${project?.title || ''} (Click to edit)`}
            >
              <span className="truncate">{project?.title || 'Untitled Manuscript'}</span>
              <Edit2 size={11} className="opacity-0 group-hover:opacity-100 text-[#8B867D] shrink-0" />
            </span>
          </div>

          <span className="hidden xl:inline-block text-[11px] text-[#6B6860] border-l border-[#D8D3C8] pl-2.5">
            {totalManuscriptWords.toLocaleString()} words
          </span>
        </div>

        {/* Single-row Action Toolbar: Editorial Press Segmented Controls */}
        <div className="w-full flex flex-nowrap items-center justify-between gap-1.5 min-w-0">
          <div className="flex flex-nowrap items-center gap-1.5 min-w-0">
            <div className="inline-flex items-center rounded-md border border-[#D8D3C8] bg-white divide-x divide-[#E6E2D8] overflow-hidden shrink-0">
              <button
                onClick={() => setPlainSummaryOpen(true)}
                className="flex items-center gap-1 hover:bg-[#F3F0EA] text-[#1C1B18] px-2 py-1 text-[11px] font-medium transition whitespace-nowrap"
                title="Plain English Explainer"
              >
                <GraduationCap size={12} className="text-[#6B6860]" />
                <span>Explainer</span>
              </button>

              <button
                onClick={() => setAuthorsModalOpen(true)}
                className="flex items-center gap-1 hover:bg-[#F3F0EA] text-[#1C1B18] px-2 py-1 text-[11px] font-medium transition whitespace-nowrap"
                title="Authors & Affiliations"
              >
                <Users size={12} className="text-[#6B6860]" />
                <span>Authors</span>
              </button>

              <button
                onClick={() => navigate(`/projects/${id}/studio`)}
                className="flex items-center gap-1 hover:bg-[#F3F0EA] text-[#1C1B18] px-2 py-1 text-[11px] font-medium transition whitespace-nowrap"
                title="Publication Formatting Studio"
              >
                <FileCheck2 size={12} className="text-[#6B6860]" />
                <span>Studio</span>
              </button>
            </div>

            <button
              onClick={() => setFullContentOpen(true)}
              className="flex items-center gap-1 bg-white hover:bg-[#F3F0EA] text-[#1C1B18] border border-[#D8D3C8] rounded-md px-2 py-1 text-[11px] font-medium transition shrink-0 whitespace-nowrap"
              title="Preview Full Manuscript"
            >
              <Eye size={12} className="text-[#6B6860]" />
              <span>Manuscript</span>
              <span className="text-[10px] text-[#7A1F2B] font-semibold">
                {sections.filter((s) => s.is_committed).length}/{sections.length}
              </span>
            </button>

            <button
              onClick={() => setCleanerOpen(true)}
              className="flex items-center gap-1 bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 rounded-md px-2.5 py-1 text-[11px] font-semibold transition shrink-0 whitespace-nowrap"
              title="Run 4-stage Article Cleaner: check & fix references, formatting/tables/figures, drive ZeroGPT to 0% AI, and polish grammar"
            >
              <Sparkles size={12} className="text-indigo-600" />
              <span>Clean Article</span>
            </button>
          </div>

          <div className="flex flex-nowrap items-center gap-1.5 min-w-0">
            <ProviderSelector value={llm} onChange={setLlm} />

            {/* Export Dropdown — z-50 & unclipped header guarantees options are immediately visible */}
            <div className="relative shrink-0">
              <button
                onClick={() => setExportOpen(!exportOpen)}
                className="flex items-center gap-1 bg-[#7A1F2B] hover:bg-[#611722] text-white rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors whitespace-nowrap"
              >
                <Download size={12} />
                <span>Export</span>
              </button>
            {exportOpen && (
              <div className="absolute right-0 top-full mt-1.5 bg-white border border-[#D8D3C8] rounded-lg shadow-lg z-50 w-60 py-1">
                <button
                  onClick={() => {
                    setExportModalInitialSection(null);
                    setExportModalOpen(true);
                    setExportOpen(false);
                  }}
                  className="w-full text-left px-3.5 py-2 text-xs font-semibold hover:bg-[#FAF8F4] transition-colors flex items-center gap-2 text-[#7A1F2B] border-b border-[#EFECE4]"
                >
                  <Layers size={14} />
                  <span>Select Sections to Export…</span>
                </button>
                <button
                  onClick={() => {
                    handleDownloadDocx('apa');
                    setExportOpen(false);
                  }}
                  className="w-full text-left px-3.5 py-2 text-xs hover:bg-[#FAF8F4] transition-colors flex items-center gap-2 text-[#1C1B18]"
                >
                  <FileText size={14} className="text-[#6B6860]" />
                  <span>APA 7th Full (.docx)</span>
                </button>
                <button
                  onClick={() => {
                    handleDownloadDocx('ieee');
                    setExportOpen(false);
                  }}
                  className="w-full text-left px-3.5 py-2 text-xs hover:bg-[#FAF8F4] transition-colors flex items-center gap-2 text-[#1C1B18]"
                >
                  <FileText size={14} className="text-[#6B6860]" />
                  <span>IEEE Transactions Full (.docx)</span>
                </button>
                <button
                  onClick={() => {
                    handleDownloadDocx('nature');
                    setExportOpen(false);
                  }}
                  className="w-full text-left px-3.5 py-2 text-xs hover:bg-[#FAF8F4] transition-colors flex items-center gap-2 text-[#1C1B18]"
                >
                  <FileText size={14} className="text-[#6B6860]" />
                  <span>Nature / Springer Full (.docx)</span>
                </button>
                <button
                  onClick={() => {
                    handleDownloadMarkdown();
                    setExportOpen(false);
                  }}
                  className="w-full text-left px-3.5 py-2 text-xs hover:bg-[#FAF8F4] transition-colors flex items-center gap-2 text-[#1C1B18] border-t border-[#EFECE4]"
                >
                  <FileCode size={14} className="text-[#6B6860]" />
                  <span>Plain Markdown (.md)</span>
                </button>
                <button
                  onClick={async () => {
                    setExportOpen(false);
                    try {
                      const res = await exportResourcesZip(id);
                      const blob = new Blob([res.data], { type: 'application/zip' });
                      const url = URL.createObjectURL(blob);
                      const a = document.createElement('a');
                      a.href = url;
                      a.download = `${(project?.title || 'Article').replace(/[^\w\-]/g, '_').slice(0, 35)}_Resources.zip`;
                      a.click();
                      URL.revokeObjectURL(url);
                    } catch (err) {
                      alert('Failed to export reference PDFs: ' + (err?.response?.data?.detail || err.message));
                    }
                  }}
                  className="w-full text-left px-3.5 py-2 text-xs font-medium hover:bg-[#FAF8F4] transition-colors flex items-center gap-2 text-[#7A1F2B] border-t border-[#EFECE4]"
                >
                  <Download size={14} />
                  <span>Reference PDFs Folder (.zip)</span>
                </button>
              </div>
            )}
          </div>

            <button
              onClick={toggleRightPanel}
              className={`flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-medium border transition shrink-0 whitespace-nowrap ${
                rightPanelOpen
                  ? 'bg-[#7A1F2B]/10 text-[#7A1F2B] border-[#7A1F2B]/30 font-semibold'
                  : 'bg-white text-[#1C1B18] border-[#D8D3C8] hover:bg-[#F3F0EA]'
              }`}
              title={rightPanelOpen ? 'Minimize References Panel' : 'Expand References Panel'}
            >
              <BookMarked size={12} />
              <span>Refs</span>
              <span className="text-[10px] font-bold">({references.length})</span>
            </button>
          </div>
        </div>
      </header>

      {/* Workflow Progress Strip: 1. Topic & Journal -> 2. Collect References -> 3. Compose Under Headings -> 4. Export */}
      <div className="border-b border-[#E6E2D8] bg-[#F3F0EA]/70 px-4 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#545149] shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            onClick={() => navigate(`/journals?projectId=${id}&title=${encodeURIComponent(project?.title || '')}`)}
            className="hover:text-[#7A1F2B] font-medium flex items-center gap-1"
            title="Change or inspect target journal & headings"
          >
            <span>1. Target Journal:</span>
            <strong className="text-[#1C1B18]">{project?.journal_name || 'Choose Journal →'}</strong>
          </button>
          <span className="text-[#C8C2B6]">/</span>
          <button
            type="button"
            onClick={() => {
              if (!rightPanelOpen) toggleRightPanel();
            }}
            className={`flex items-center gap-1 font-medium ${references.length === 0 ? 'text-[#7A1F2B] font-semibold' : 'text-[#545149]'}`}
          >
            <span>2. Collect References:</span>
            <strong className={references.length > 0 ? 'text-emerald-800' : 'text-[#7A1F2B]'}>
              {references.length > 0 ? `${references.length} verified` : 'Search first before writing'}
            </strong>
          </button>
          <span className="text-[#C8C2B6]">/</span>
          <span className={references.length > 0 ? 'font-medium text-[#1C1B18]' : 'text-[#9E998E]'}>
            3. Compose under {sections.length} Headings
          </span>
        </div>
        <span className="text-[10px] text-[#6B6860] hidden sm:inline">
          Citation Style: {journalProfile?.citation_style || 'APA'}
        </span>
      </div>

      {/* Main 3-column body */}
      <div className="flex flex-1 overflow-hidden">
        {/* Left column: Manuscript Headings Outline */}
        {leftPanelOpen && (
          <aside className="w-64 border-r border-[#E6E2D8] bg-[#F3F0EA]/60 flex flex-col shrink-0 overflow-y-auto transition-all duration-200">
            <div className="p-3.5 border-b border-[#E6E2D8] bg-[#FAF8F4]">
              <div className="flex items-center justify-between text-[10px] font-semibold text-[#6B6860] uppercase tracking-[0.12em] mb-1">
                <span>Manuscript Title</span>
                <button
                  onClick={() => {
                    setTitleDraft(project?.title || '');
                    setIsEditingTitle(true);
                  }}
                  className="text-[#7A1F2B] hover:underline text-[11px] font-medium flex items-center gap-0.5 normal-case tracking-normal"
                  title="Edit title"
                >
                  <Edit2 size={11} />
                  <span>Edit</span>
                </button>
              </div>
              <p
                onClick={() => {
                  setTitleDraft(project?.title || '');
                  setIsEditingTitle(true);
                }}
                className="text-xs font-editorial font-semibold text-[#1C1B18] leading-snug line-clamp-2 cursor-pointer hover:text-[#7A1F2B] transition"
                title={project?.title || 'Click to edit title'}
              >
                {project?.title || 'Untitled Manuscript'}
              </p>
            </div>

            <div className="p-3 border-b border-gray-200 flex items-center justify-between">
              <h2 className="text-xs font-bold text-gray-600 uppercase tracking-wider">
                Headings ({sections.length})
              </h2>
              <div className="flex items-center gap-1">
                <button
                  onClick={() => setShowAddSecForm((v) => !v)}
                  disabled={addingSection}
                  className="text-xs text-[#7A1F2B] hover:underline font-semibold flex items-center gap-0.5 p-0.5"
                  title="Add a custom heading"
                >
                  <Plus size={13} /> Add
                </button>
                <button
                  onClick={toggleLeftPanel}
                  className="p-1 rounded text-gray-400 hover:text-gray-600 hover:bg-gray-200/60 transition"
                  title="Minimize Sections Outline"
                >
                  <PanelLeftClose size={13} />
                </button>
              </div>
            </div>

            {showAddSecForm && (
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  const name = newSecName.trim();
                  if (!name) return;
                  await handleAddSection(name, Math.max(0, Number(newSecLimit) || 600));
                  setNewSecName('');
                  setNewSecLimit(600);
                  setShowAddSecForm(false);
                }}
                className="p-2.5 border-b border-[#E6E2D8] bg-[#FAF8F4] space-y-1.5"
              >
                <input
                  type="text"
                  value={newSecName}
                  onChange={(e) => setNewSecName(e.target.value)}
                  placeholder="New heading title..."
                  className="w-full border border-[#D8D3C8] rounded px-2 py-1 text-xs bg-white focus:outline-none focus:ring-1 focus:ring-[#7A1F2B]"
                  autoFocus
                />
                <div className="flex items-center gap-1.5">
                  <input
                    type="number"
                    min="0"
                    step="50"
                    value={newSecLimit}
                    onChange={(e) => setNewSecLimit(e.target.value)}
                    className="w-20 border border-[#D8D3C8] rounded px-2 py-1 text-xs bg-white"
                    title="Target word limit"
                  />
                  <button
                    type="submit"
                    disabled={addingSection || !newSecName.trim()}
                    className="flex-1 bg-[#7A1F2B] hover:bg-[#611722] disabled:opacity-50 text-white text-[11px] font-semibold py-1 rounded"
                  >
                    Add Heading
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowAddSecForm(false)}
                    className="p-1 text-gray-500 hover:text-gray-800"
                  >
                    <X size={13} />
                  </button>
                </div>
              </form>
            )}

            <nav className="flex-1 p-2 space-y-1">
              {sections.map((sec, i) => {
                const isActive = i === activeSection;
                const isSaving = savingMap[sec.id];
                const isEditing = editingSecId === sec.id;
                if (isEditing) {
                  return (
                    <div
                      key={sec.id || i}
                      className="p-2 rounded-lg border border-[#7A1F2B]/40 bg-white space-y-1.5"
                    >
                      <input
                        type="text"
                        value={editingSecName}
                        onChange={(e) => setEditingSecName(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') handleRenameOrUpdateHeading(sec);
                          if (e.key === 'Escape') setEditingSecId(null);
                        }}
                        className="w-full border border-[#D8D3C8] rounded px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-[#7A1F2B]"
                        autoFocus
                      />
                      <div className="flex items-center gap-1">
                        <input
                          type="number"
                          min="0"
                          step="50"
                          value={editingSecLimit}
                          onChange={(e) => setEditingSecLimit(e.target.value)}
                          className="w-16 border border-[#D8D3C8] rounded px-1.5 py-0.5 text-[11px]"
                        />
                        <button
                          type="button"
                          onClick={() => handleRenameOrUpdateHeading(sec)}
                          className="p-1 text-emerald-700 hover:bg-emerald-50 rounded"
                          title="Save heading"
                        >
                          <Check size={12} />
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingSecId(null)}
                          className="p-1 text-gray-500 hover:bg-gray-100 rounded"
                          title="Cancel"
                        >
                          <X size={12} />
                        </button>
                      </div>
                    </div>
                  );
                }
                return (
                  <div
                    key={sec.id || i}
                    className={`group w-full px-2.5 py-2 rounded-lg text-xs flex items-center justify-between transition-colors ${
                      isActive
                        ? 'bg-[#7A1F2B] text-white font-medium shadow-sm'
                        : 'text-gray-700 hover:bg-gray-200/70'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setActiveSection(i)}
                      className="flex-1 min-w-0 text-left flex items-center truncate"
                    >
                      <span className="opacity-70 mr-1.5">{i + 1}.</span>
                      <span className="truncate">{sec.name}</span>
                      {sec.is_committed && (
                        <span
                          title="Committed to Full Manuscript"
                          className={`ml-1.5 text-[10px] ${
                            isActive ? 'text-emerald-200' : 'text-emerald-600'
                          }`}
                        >
                          ✓
                        </span>
                      )}
                    </button>
                    <div className="flex items-center gap-0.5 shrink-0 ml-1">
                      <span className="text-[11px] opacity-80 mr-1">
                        {isSaving ? '…' : sec.word_limit ? `${sec.word_limit}w` : ''}
                      </span>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setEditingSecId(sec.id);
                          setEditingSecName(sec.name);
                          setEditingSecLimit(sec.word_limit || 0);
                        }}
                        className={`opacity-0 group-hover:opacity-100 p-0.5 rounded transition ${
                          isActive ? 'hover:bg-white/20 text-white' : 'hover:bg-gray-300/60 text-gray-600'
                        }`}
                        title="Edit heading"
                      >
                        <Edit2 size={11} />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDeleteHeading(sec, i);
                        }}
                        className={`opacity-0 group-hover:opacity-100 p-0.5 rounded transition ${
                          isActive ? 'hover:bg-white/20 text-white' : 'hover:bg-red-100 text-red-600'
                        }`}
                        title="Remove heading"
                      >
                        <Trash2 size={11} />
                      </button>
                    </div>
                  </div>
                );
              })}

              {sections.length > 0 && (
                <>
                  <button
                    onClick={() => setShowAddSecForm(true)}
                    disabled={addingSection}
                    className="w-full text-center py-2 text-xs font-medium text-[#7A1F2B] hover:bg-[#7A1F2B]/5 rounded-lg border border-dashed border-[#7A1F2B]/30 transition-colors mt-2"
                  >
                    + Add Custom Heading
                  </button>
                  <button
                    onClick={() => {
                      setExportModalInitialSection(null);
                      setExportModalOpen(true);
                    }}
                    className="w-full text-center py-2 text-xs font-semibold text-indigo-700 bg-indigo-50/80 hover:bg-indigo-100 rounded-lg border border-indigo-200/80 transition-colors flex items-center justify-center gap-1.5 mt-2"
                    title="Choose specific sections and export them together"
                  >
                    <Download size={13} />
                    <span>Select & Export Sections…</span>
                  </button>
                </>
              )}
            </nav>

            {journalProfile && (
              <div className="p-3 border-t border-gray-200">
                <JournalProfileCard profile={journalProfile} />
              </div>
            )}
          </aside>
        )}

        {/* Center column: Editorial Paper Sheet */}
        <main className="flex-1 overflow-y-auto p-6 md:p-8 bg-[#FAF8F4]">
          <div className="max-w-3xl mx-auto paper-sheet rounded-lg p-6 md:p-8 min-h-full">
          {currentSection ? (
            <SectionEditor
              key={`${currentSection.id}-${cleanerRefreshKey}`}
              projectId={id}
              projectTitle={project?.title}
              onEditProjectTitle={() => {
                setTitleDraft(project?.title || '');
                setIsEditingTitle(true);
              }}
              section={currentSection}
              provider={llm.provider}
              model={llm.model}
              totalManuscriptWords={totalManuscriptWords}
              referencesCount={references.length}
              onOpenReferencesPanel={() => {
                if (!rightPanelOpen) setRightPanelOpen(true);
              }}
              onContentChange={(html) => handleContentChange(currentSection.id, html)}
              onSectionUpdate={handleSectionUpdate}
              onOpenFullContentModal={() => setFullContentOpen(true)}
              onOpenExportModal={(secId) => {
                setExportModalInitialSection(secId);
                setExportModalOpen(true);
              }}
            />
          ) : (
            <div className="flex flex-col items-center justify-center h-full gap-4 text-center max-w-md mx-auto p-6">
              <div className="w-12 h-12 rounded-2xl bg-indigo-50 text-indigo-600 flex items-center justify-center">
                <FileText size={24} />
              </div>
              <div>
                <h3 className="text-base font-bold text-gray-900">No Manuscript Sections Yet</h3>
                <p className="text-xs text-gray-500 mt-1">
                  Initialize the standard 8-section academic structure (Abstract, Introduction, Literature Review, Methodology, Results, Discussion, Conclusion, References) to begin writing.
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  onClick={handleInitDefaultSections}
                  disabled={addingSection}
                  className="flex items-center gap-1.5 bg-indigo-600 hover:bg-indigo-500 text-white text-xs px-4 py-2.5 rounded-xl font-medium shadow-sm transition"
                >
                  <Plus size={14} /> Initialize Standard Sections
                </button>
                <button
                  onClick={() => handleAddSection('Custom Section', 500)}
                  disabled={addingSection}
                  className="bg-gray-100 hover:bg-gray-200 text-gray-700 text-xs px-3.5 py-2.5 rounded-xl font-medium transition"
                >
                  + Add Custom Section
                </button>
              </div>
            </div>
          )}
          </div>
        </main>

        {/* Right column: References Panel (Minimizable) */}
        {rightPanelOpen && (
          <aside className="w-80 lg:w-96 border-l border-[#E6E2D8] bg-[#FAF8F4] p-4 shrink-0 overflow-y-auto transition-all duration-200">
            <ReferencePanel
              projectId={id}
              projectTitle={project?.title}
              currentEditorText={currentSection?.content || ''}
              onClose={toggleRightPanel}
              onInsertCitation={handleInsertCitation}
              onReferencesChange={(updated) => setReferences(updated)}
            />
          </aside>
        )}
      </div>

      {/* Full Content Modal Preview */}
      <FullContentModal
        isOpen={fullContentOpen}
        onClose={() => setFullContentOpen(false)}
        project={project}
        sections={sections}
        references={references}
        provider={llm.provider}
        model={llm.model}
        onSectionUpdate={handleSectionUpdate}
        onProjectUpdate={(updated) => {
          setProject((prev) => (prev ? { ...prev, ...updated } : prev));
        }}
      />

      {/* 10th-Grade Plain English Explainer Modal */}
      <PlainSummaryModal
        isOpen={plainSummaryOpen}
        onClose={() => setPlainSummaryOpen(false)}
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

      {/* Edit Manuscript Title Modal */}
      {isEditingTitle && (
        <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-gray-100 space-y-4">
            <div className="flex items-center justify-between border-b border-gray-100 pb-3">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-xl bg-indigo-50 text-indigo-600">
                  <Edit2 size={18} />
                </div>
                <div>
                  <h3 className="font-bold text-gray-900 text-sm">Edit Manuscript Title</h3>
                  <p className="text-xs text-gray-500">Update the formal title of your research paper</p>
                </div>
              </div>
              <button
                onClick={() => {
                  setTitleDraft(project?.title || '');
                  setIsEditingTitle(false);
                }}
                className="text-gray-400 hover:text-gray-600 p-1 rounded-lg hover:bg-gray-100"
              >
                <X size={16} />
              </button>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-gray-700">Project / Article Title:</label>
              <textarea
                value={titleDraft}
                onChange={(e) => setTitleDraft(e.target.value)}
                rows={3}
                className="w-full text-sm font-semibold text-gray-900 border border-gray-300 rounded-xl p-3 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                placeholder="Enter formal academic manuscript title..."
                autoFocus
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-gray-100">
              <button
                type="button"
                onClick={() => {
                  setTitleDraft(project?.title || '');
                  setIsEditingTitle(false);
                }}
                className="px-4 py-2 text-xs font-medium text-gray-600 hover:bg-gray-100 rounded-xl transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSaveTitle}
                disabled={savingTitle || !titleDraft.trim()}
                className="flex items-center gap-1.5 px-4 py-2 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold rounded-xl transition shadow-xs"
              >
                {savingTitle ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />}
                <span>{savingTitle ? 'Saving Title...' : 'Save Title'}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Select Sections & Custom Export Modal */}
      <ExportModal
        isOpen={exportModalOpen}
        onClose={() => setExportModalOpen(false)}
        project={project}
        sections={sections}
        references={references}
        initialSelectedSectionId={exportModalInitialSection}
      />

      {/* Post-Generation Full Article Cleaner Modal */}
      <ArticleCleanerModal
        isOpen={cleanerOpen}
        onClose={() => setCleanerOpen(false)}
        project={project}
        sections={sections}
        references={references}
        onApplied={async () => {
          const [secRes, refRes] = await Promise.all([getSections(id), getReferences(id)]);
          setSections(secRes.data || []);
          setReferences(refRes.data || []);
          setCleanerRefreshKey((k) => k + 1);
        }}
      />
    </div>
  );
}
