import React, { useState, useEffect } from 'react';
import {
  X,
  Copy,
  Check,
  Download,
  BookOpen,
  ExternalLink,
  Layers,
  Columns2,
  AlignLeft,
  FileText,
  FileCode,
  ShieldCheck,
  Sparkles,
  Loader2,
  CheckCircle2,
  AlertTriangle,
  ArrowRight,
  Sliders,
  RefreshCw,
  Eye,
  Bot,
  Users,
  BookCheck,
  Edit2,
  CheckCheck,
} from 'lucide-react';
import { exportDocx, exportMarkdown, exportResourcesZip } from '../api/export';
import { humanizeText, checkZeroGPT, cancelHumanizeJob } from '../api/humanize';
import { checkGrammar } from '../api/quality';
import { updateProject } from '../api/projects';
import AuthorsModal from './AuthorsModal';
import ExportModal from './ExportModal';
import GrammarCheckModal from './GrammarCheckModal';
import HumanizedPreviewModal from './HumanizedPreviewModal';
import HumanizeProgressBar from './HumanizeProgressBar';
import ErrorBoundary from './ErrorBoundary';
import {
  HUMANIZER_PROVIDERS,
  LLM_PROVIDERS,
  CLOUD_BACKBONE_OPTIONS,
  STEALTH_TIERS,
  STEALTH_READABILITY_OPTIONS,
  STEALTH_PURPOSE_OPTIONS,
  getHumanizerProviderMeta,
} from '../data/providers';
import BackboneModelSelect from './BackboneModelSelect';

function stripHtml(html) {
  if (!html) return '';
  // Preserve paragraph and break boundaries as double newlines so the humanizer
  // receives individual paragraphs rather than one merged block without linebreaks
  const formatted = html
    .replace(/<\/p>\s*<p>/gi, '\n\n')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/p>/gi, '\n\n')
    .replace(/<p>/gi, '');
  const tmp = document.createElement('div');
  tmp.innerHTML = formatted;
  return (tmp.textContent || tmp.innerText || '').trim();
}

function countWords(str) {
  if (!str) return 0;
  const clean = str.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
  return clean ? clean.split(/\s+/).length : 0;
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

export default function FullContentModal({
  isOpen,
  onClose,
  project,
  sections = [],
  references = [],
  provider = 'zerogpt_loop',
  model = 'zerogpt-feedback-loop',
  onSectionUpdate,
  onProjectUpdate,
}) {
  const [copied, setCopied] = useState(false);
  const [fontFamily, setFontFamily] = useState('serif'); // 'serif' | 'sans'
  const [layoutMode, setLayoutMode] = useState('single'); // 'single' | 'two-column'
  const [exportOpen, setExportOpen] = useState(false);
  const [exportModalOpen, setExportModalOpen] = useState(false);
  const [authorsModalOpen, setAuthorsModalOpen] = useState(false);
  const authorsList = getProjectAuthors(project);

  // Editable Project Title State
  const [isEditingTitle, setIsEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState(project?.title || '');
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
      if (project?.id) {
        await updateProject(project.id, { title: trimmed });
      }
      if (project) {
        project.title = trimmed;
      }
      onProjectUpdate?.({ title: trimmed });
      setIsEditingTitle(false);
    } catch {
      alert('Failed to save updated title.');
    } finally {
      setSavingTitle(false);
    }
  };

  // Humanize Full Manuscript State
  const [showHumanizeModal, setShowHumanizeModal] = useState(false);
  const [selectedSectionIds, setSelectedSectionIds] = useState([]);
  const [activeProvider, setActiveProvider] = useState(HUMANIZER_PROVIDERS[0].id);
  const [activeModel, setActiveModel] = useState(HUMANIZER_PROVIDERS[0].models[0]);
  const [activeLlmBackbone, setActiveLlmBackbone] = useState('auto');
  const [stealthTier, setStealthTier] = useState('stealth');
  const [stealthReadability, setStealthReadability] = useState('university');
  const [stealthPurpose, setStealthPurpose] = useState('academic paper');
  const [protectedKeywords, setProtectedKeywords] = useState('');
  const [authorVoiceSample, setAuthorVoiceSample] = useState('');
  const [showAuthorVoice, setShowAuthorVoice] = useState(false);
  const [untilZero, setUntilZero] = useState(false);
  const [isHumanizing, setIsHumanizing] = useState(false);
  const [humanizingSectionId, setHumanizingSectionId] = useState(null);
  const [progress, setProgress] = useState({ current: 0, total: 0, currentName: '' });
  const [innerProgress, setInnerProgress] = useState(null);
  const [humanizedResults, setHumanizedResults] = useState({});
  const [humanizeError, setHumanizeError] = useState('');
  const [activePreviewSecId, setActivePreviewSecId] = useState(null);
  const [appliedSuccess, setAppliedSuccess] = useState(false);

  // ZeroGPT checking on full humanized text
  const [zgLoading, setZgLoading] = useState(false);
  const [zgReport, setZgReport] = useState(null);

  // Full Text Grammar Check State
  const [showGrammarModal, setShowGrammarModal] = useState(false);
  const [checkingGrammar, setCheckingGrammar] = useState(false);
  const [grammarReport, setGrammarReport] = useState(null);

  // Humanized Preview Modal State
  const [showHumanizedPreviewModal, setShowHumanizedPreviewModal] = useState(false);
  const [previewModalData, setPreviewModalData] = useState({
    title: '',
    originalText: '',
    humanizedText: '',
    initialZeroGptReport: null,
    iterationLog: null,
    onApply: null,
  });

  // Pre-select all non-empty sections when modal opens or sections change
  useEffect(() => {
    if (sections && sections.length > 0) {
      const idsWithContent = sections.filter((s) => s.content && s.content.trim()).map((s) => s.id);
      setSelectedSectionIds(idsWithContent.length > 0 ? idsWithContent : sections.map((s) => s.id));
      if (sections[0]) {
        setActivePreviewSecId(sections[0].id);
      }
    }
  }, [sections, isOpen]);

  // Sync provider and model from parent props
  useEffect(() => {
    if (provider) setActiveProvider(provider);
    if (model) setActiveModel(model);
  }, [provider, model]);

  if (!isOpen) return null;

  const totalWords = sections.reduce(
    (acc, s) => acc + countWords(s.content),
    0
  );

  const committedSections = sections.filter((s) => s.is_committed);

  // Extract clean plain text for clipboard copy or grammar check
  const getFullPlainText = () => {
    let fullText = `${project?.title || 'Academic Manuscript'}\n\n`;
    if (project?.journal_name) {
      fullText += `Target Journal: ${project.journal_name}\n\n`;
    }

    sections.forEach((sec, idx) => {
      fullText += `\n\n--- ${idx + 1}. ${sec.name.toUpperCase()} ---\n\n`;
      fullText += stripHtml(sec.content || '(Section empty)');
    });

    if (references.length > 0) {
      fullText += `\n\n--- REFERENCES ---\n\n`;
      references.forEach((ref, idx) => {
        const text = ref.formatted_apa || ref.raw_text || ref.doi;
        fullText += `[${idx + 1}] ${text}\n`;
      });
    }
    return fullText;
  };

  const handleCopyFullText = (textToCopy = null) => {
    const fullText = textToCopy || getFullPlainText();
    navigator.clipboard.writeText(fullText);
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  const handleRunFullGrammarCheck = async () => {
    const fullText = getFullPlainText();
    if (!fullText.trim()) return;

    setCheckingGrammar(true);
    try {
      const res = await checkGrammar({
        text: fullText,
        provider: 'groq',
        model: 'openai/gpt-oss-120b',
      });
      setGrammarReport(res.data);
      setShowGrammarModal(true);
    } catch (err) {
      alert('Grammar check failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setCheckingGrammar(false);
    }
  };

  const handleApplyFullGrammarCorrection = (correctedText) => {
    navigator.clipboard.writeText(correctedText);
    alert('Corrected full manuscript copied to clipboard!');
    setShowGrammarModal(false);
    setGrammarReport(null);
  };

  const handleDownloadDocx = async () => {
    try {
      const res = await exportDocx(project.id);
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `${(project?.title || 'article').replace(/\s+/g, '_')}.docx`);
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch {
      alert('Failed to generate Word document.');
    }
  };

  const handleDownloadMarkdown = async () => {
    try {
      const res = await exportMarkdown(project.id);
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `${(project?.title || 'article').replace(/\s+/g, '_')}.md`);
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch {
      alert('Failed to generate Markdown export.');
    }
  };

  const getRefUrl = (ref) => {
    if (ref.metadata_json) {
      try {
        const meta = JSON.parse(ref.metadata_json);
        if (meta.url) return meta.url;
      } catch {}
    }
    if (ref.doi) return `https://doi.org/${ref.doi}`;
    return null;
  };

  const toggleSectionSelection = (secId) => {
    setSelectedSectionIds((prev) =>
      prev.includes(secId) ? prev.filter((id) => id !== secId) : [...prev, secId]
    );
  };

  const selectAllSections = () => {
    setSelectedSectionIds(sections.map((s) => s.id));
  };

  const selectCommittedSectionsOnly = () => {
    setSelectedSectionIds(committedSections.map((s) => s.id));
  };

  // Humanize a single section directly
  const handleHumanizeSingleSection = async (sec) => {
    const plainText = stripHtml(sec.content || '');
    if (!plainText.trim()) return;

    setHumanizingSectionId(sec.id);
    setInnerProgress(null);
    setHumanizeError('');

    try {
      const kwList = protectedKeywords
        ? protectedKeywords
            .split(',')
            .map((k) => k.trim())
            .filter(Boolean)
        : [];

      const activeMeta = getHumanizerProviderMeta(activeProvider);
      const effectiveModel = activeMeta.supportsBackbone
        ? (activeLlmBackbone !== 'auto' ? activeModel : null)
        : activeModel;
      const keyLookupProv =
        activeMeta.supportsBackbone && activeLlmBackbone !== 'auto'
          ? activeLlmBackbone
          : activeProvider;
      const key = localStorage.getItem(`articleaid_key_${keyLookupProv}`) || null;

      const res = await humanizeText({
        text: plainText,
        provider: activeProvider,
        llmProvider: activeMeta.supportsBackbone ? activeLlmBackbone : null,
        model: effectiveModel,
        apiKey: key,
        customKeywords: kwList,
        authorSample: authorVoiceSample || null,
        sectionType: sec.name,
        verifyZeroGpt: true,
        maxIterations: untilZero ? 15 : 10,
        targetAiPercent: 0,
        untilZero: Boolean(untilZero),
        stealthTier: activeMeta.supportsStealthControls ? stealthTier : null,
        readability: activeMeta.supportsStealthControls ? stealthReadability : null,
        purpose: activeMeta.supportsStealthControls ? stealthPurpose : null,
        onProgress: setInnerProgress,
      });

      // Use || (not ??) so empty strings also fall through to the next candidate.
      const candidateRaw =
        (typeof res.data?.humanized === 'string' && res.data.humanized) ||
        (typeof res.data?.humanizedText === 'string' && res.data.humanizedText) ||
        (typeof res.data?.rewritten === 'string' && res.data.rewritten) ||
        (typeof res.data?.text === 'string' && res.data.text) ||
        plainText;
      const humanizedRaw = typeof candidateRaw === 'string'
        ? candidateRaw
        : (typeof candidateRaw?.text === 'string' ? candidateRaw.text : String(candidateRaw || plainText));
      const html = `<p>${humanizedRaw.split('\n\n').join('</p><p>').replace(/\n/g, '<br/>')}</p>`;

      setHumanizedResults((prev) => ({
        ...prev,
        [sec.id]: {
          raw: humanizedRaw,
          html: html,
          words: countWords(humanizedRaw),
          originalWords: countWords(plainText),
          breakdown: res.data?.structuralBreakdown,
          detectorMetrics: res.data?.detectorMetrics,
          surrogateMetrics: res.data?.surrogateMetrics || null,
          diagnostic: res.data?.diagnostic,
        },
      }));

      // Open the preview & verification modal for this humanized section
      setPreviewModalData({
        title: `Humanized Preview: ${sec.name}`,
        originalText: plainText,
        humanizedText: humanizedRaw,
        initialZeroGptReport: res.data?.zerogpt || null,
        versions: Array.isArray(res.data?.versions) ? res.data.versions : [],
        recommendedVersionIndex: typeof res.data?.recommended_version_index === 'number' ? res.data.recommended_version_index : 0,
        onApply: async (updatedText) => {
          const updatedHtml = `<p>${updatedText.split('\n\n').join('</p><p>').replace(/\n/g, '<br/>')}</p>`;
          setHumanizedResults((prev) => ({
            ...prev,
            [sec.id]: {
              ...prev[sec.id],
              raw: updatedText,
              html: updatedHtml,
              words: countWords(updatedText),
            },
          }));
          await onSectionUpdate?.(sec.id, { content: updatedHtml });
        },
      });
      setShowHumanizedPreviewModal(true);
    } catch (err) {
      alert('Section humanization error: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setHumanizingSectionId(null);
    }
  };

  // Run Batch Manuscript Humanization
  const handleStartHumanize = async () => {
    const targetSections = sections.filter((s) => selectedSectionIds.includes(s.id));
    if (targetSections.length === 0) {
      setHumanizeError('Please select at least one section to humanize.');
      return;
    }

    setIsHumanizing(true);
    setHumanizeError('');
    setAppliedSuccess(false);
    setZgReport(null);
    setInnerProgress(null);
    setProgress({ current: 0, total: targetSections.length, currentName: '' });

    const activeMeta = getHumanizerProviderMeta(activeProvider);
    const effectiveModel = activeMeta.supportsBackbone
      ? (activeLlmBackbone !== 'auto' ? activeModel : null)
      : activeModel;
    const keyLookupProv =
      activeMeta.supportsBackbone && activeLlmBackbone !== 'auto'
        ? activeLlmBackbone
        : activeProvider;
    const key = localStorage.getItem(`articleaid_key_${keyLookupProv}`) || null;
    const newResults = { ...humanizedResults };

    try {
      for (let i = 0; i < targetSections.length; i++) {
        const sec = targetSections[i];
        setProgress({
          current: i + 1,
          total: targetSections.length,
          currentName: sec.name,
        });
        setInnerProgress(null);

        const plainText = stripHtml(sec.content || '');
        if (!plainText.trim()) {
          continue;
        }

        const kwList = protectedKeywords
          ? protectedKeywords
              .split(',')
              .map((k) => k.trim())
              .filter(Boolean)
          : [];

        const res = await humanizeText({
          text: plainText,
          provider: activeProvider,
          llmProvider: activeMeta.supportsBackbone ? activeLlmBackbone : null,
          model: effectiveModel,
          apiKey: key,
          customKeywords: kwList,
          authorSample: authorVoiceSample || null,
          sectionType: sec.name,
          verifyZeroGpt: untilZero ? true : false,
          untilZero: Boolean(untilZero),
          stealthTier: activeMeta.supportsStealthControls ? stealthTier : null,
          readability: activeMeta.supportsStealthControls ? stealthReadability : null,
          purpose: activeMeta.supportsStealthControls ? stealthPurpose : null,
          onProgress: setInnerProgress,
        });

        const candidateRaw =
          (typeof res.data?.humanized === 'string' && res.data.humanized) ||
          (typeof res.data?.humanizedText === 'string' && res.data.humanizedText) ||
          (typeof res.data?.rewritten === 'string' && res.data.rewritten) ||
          (typeof res.data?.text === 'string' && res.data.text) ||
          plainText;
        const humanizedRaw = typeof candidateRaw === 'string'
          ? candidateRaw
          : (typeof candidateRaw?.text === 'string' ? candidateRaw.text : String(candidateRaw || plainText));
        const html = `<p>${humanizedRaw.split('\n\n').join('</p><p>').replace(/\n/g, '<br/>')}</p>`;

        newResults[sec.id] = {
          raw: humanizedRaw,
          html: html,
          words: countWords(humanizedRaw),
          originalWords: countWords(plainText),
          breakdown: res.data?.structuralBreakdown,
          detectorMetrics: res.data?.detectorMetrics,
          surrogateMetrics: res.data?.surrogateMetrics || null,
          diagnostic: res.data?.diagnostic,
        };

        setHumanizedResults({ ...newResults });
      }

      // Open preview modal for the full humanized text
      const fullOrig = targetSections.map((s) => stripHtml(s.content || '')).join('\n\n');
      const fullHum = targetSections.map((s) => newResults[s.id]?.raw || stripHtml(s.content || '')).join('\n\n');

      setPreviewModalData({
        title: `Humanized Full Manuscript (${targetSections.length} Sections)`,
        originalText: fullOrig,
        humanizedText: fullHum,
        initialZeroGptReport: null,
        onApply: async () => {
          await handleApplyAllChanges();
        },
      });
      setShowHumanizedPreviewModal(true);
    } catch (err) {
      setHumanizeError('Humanization error: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setIsHumanizing(false);
    }
  };

  // Apply All Humanized Sections to Manuscript and Database
  const handleApplyAllChanges = async () => {
    if (Object.keys(humanizedResults).length === 0) return;
    try {
      for (const [secIdStr, data] of Object.entries(humanizedResults)) {
        const secId = parseInt(secIdStr, 10);
        await onSectionUpdate?.(secId, { content: data.html });
      }
      setAppliedSuccess(true);
      setTimeout(() => setAppliedSuccess(false), 4000);
    } catch {
      alert('Failed to save some humanized sections to the manuscript.');
    }
  };

  // Check ZeroGPT score on entire humanized manuscript
  const handleCheckZeroGPT = async () => {
    const fullHumanized = sections
      .map((sec) => {
        if (humanizedResults[sec.id]) {
          return humanizedResults[sec.id].raw;
        }
        return stripHtml(sec.content || '');
      })
      .filter(Boolean)
      .join('\n\n');

    if (!fullHumanized.trim()) return;

    setZgLoading(true);
    setZgReport(null);
    try {
      const res = await checkZeroGPT(fullHumanized);
      setZgReport(res.data);
    } catch {
      alert('ZeroGPT analysis failed. Please try again.');
    } finally {
      setZgLoading(false);
    }
  };

  const activePreviewSec = sections.find((s) => s.id === activePreviewSecId) || sections[0];
  const activeHumanized = activePreviewSec ? humanizedResults[activePreviewSec.id] : null;

  return (
    <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-3 md:p-6 animate-in fade-in duration-200">
      <div className="bg-white w-full max-w-6xl h-[94vh] rounded-2xl shadow-2xl flex flex-col overflow-hidden border border-gray-200">
        {/* Top Control Bar */}
        <div className="px-3.5 sm:px-5 py-3 border-b border-gray-200 bg-gray-50 flex flex-wrap items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center shrink-0">
              <BookOpen size={17} />
            </div>
            <div className="min-w-0">
              <h2 className="font-editorial text-sm sm:text-base font-bold text-[#1C1B18] flex flex-wrap items-center gap-2 leading-snug">
                <span>Full Manuscript Preview</span>
                <span className="text-[11px] font-sans font-semibold bg-indigo-100 text-indigo-800 px-2 py-0.5 rounded-full">
                  {committedSections.length}/{sections.length} Sections Committed
                </span>
              </h2>
              <p className="text-xs text-gray-500">
                Total Length: <strong>{totalWords.toLocaleString()} words</strong> across {sections.length} sections
              </p>
            </div>
          </div>

          {/* Action & Viewer Controls */}
          <div className="flex items-center gap-2 flex-wrap">
            {/* HUMANIZATION BUTTON */}
            <button
              onClick={() => setShowHumanizeModal(!showHumanizeModal)}
              className={`flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg font-semibold shadow-xs transition ${
                showHumanizeModal
                  ? 'bg-purple-700 text-white shadow-inner'
                  : 'bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-500 hover:to-purple-500 text-white'
              }`}
              title="Open the Manuscript Humanizer Engine to transform text into authentic academic scholar prose"
            >
              <Sparkles size={13} className="text-amber-300" />
              <span>{showHumanizeModal ? 'Close Humanizer' : 'Humanize Full Manuscript'}</span>
            </button>

            {/* Font selector */}
            <div className="flex bg-gray-200 p-0.5 rounded-lg text-xs">
              <button
                onClick={() => setFontFamily('serif')}
                className={`px-2.5 py-1 rounded font-serif text-xs transition ${
                  fontFamily === 'serif' ? 'bg-white font-bold text-gray-900 shadow-xs' : 'text-gray-600 hover:text-gray-900'
                }`}
                title="Serif Academic Font"
              >
                Serif
              </button>
              <button
                onClick={() => setFontFamily('sans')}
                className={`px-2.5 py-1 rounded font-sans text-xs transition ${
                  fontFamily === 'sans' ? 'bg-white font-bold text-gray-900 shadow-xs' : 'text-gray-600 hover:text-gray-900'
                }`}
                title="Sans-Serif Modern Font"
              >
                Sans
              </button>
            </div>

            {/* Layout mode */}
            <div className="flex bg-gray-200 p-0.5 rounded-lg text-xs">
              <button
                onClick={() => setLayoutMode('single')}
                className={`p-1.5 rounded transition ${
                  layoutMode === 'single' ? 'bg-white text-gray-900 shadow-xs' : 'text-gray-600 hover:text-gray-900'
                }`}
                title="Single Column View"
              >
                <AlignLeft size={14} />
              </button>
              <button
                onClick={() => setLayoutMode('two-column')}
                className={`p-1.5 rounded transition ${
                  layoutMode === 'two-column' ? 'bg-white text-gray-900 shadow-xs' : 'text-gray-600 hover:text-gray-900'
                }`}
                title="Academic Two-Column View"
              >
                <Columns2 size={14} />
              </button>
            </div>

            {/* Grammar Check Button */}
            <button
              onClick={handleRunFullGrammarCheck}
              disabled={checkingGrammar || totalWords === 0}
              className="flex items-center gap-1.5 bg-white hover:bg-gray-100 text-gray-700 border border-gray-300 text-xs px-3 py-1.5 rounded-lg font-medium transition shadow-2xs disabled:opacity-50"
              title="Check entire manuscript for grammatical errors, typos, spelling, and academic clarity"
            >
              {checkingGrammar ? <Loader2 size={13} className="animate-spin text-indigo-600" /> : <BookCheck size={13} className="text-indigo-600" />}
              <span>{checkingGrammar ? 'Checking Grammar...' : 'Check Grammar'}</span>
            </button>

            {/* Copy button */}
            <button
              onClick={() => handleCopyFullText()}
              className="flex items-center gap-1.5 bg-white hover:bg-gray-100 text-gray-700 border border-gray-300 text-xs px-3 py-1.5 rounded-lg font-medium transition shadow-2xs"
            >
              {copied ? <Check size={13} className="text-emerald-600" /> : <Copy size={13} />}
              <span>{copied ? 'Copied Full Article!' : 'Copy Article'}</span>
            </button>

            {/* Export dropdown */}
            <div className="relative">
              <button
                onClick={() => setExportOpen(!exportOpen)}
                className="flex items-center gap-1 bg-indigo-600 hover:bg-indigo-500 text-white text-xs px-3 py-1.5 rounded-lg font-semibold shadow-xs transition"
              >
                <Download size={13} />
                Export
              </button>

              {exportOpen && (
                <div className="absolute right-0 top-full mt-1 bg-white border border-gray-200 rounded-lg shadow-lg z-30 w-52 py-1 text-xs overflow-hidden">
                  <button
                    onClick={() => {
                      setExportModalOpen(true);
                      setExportOpen(false);
                    }}
                    className="w-full text-left px-3.5 py-2 hover:bg-indigo-50 flex items-center gap-2 text-indigo-700 font-bold bg-indigo-50/70 border-b border-indigo-100"
                  >
                    <Layers size={14} className="text-indigo-600" />
                    Select Sections…
                  </button>
                  <button
                    onClick={() => {
                      handleDownloadDocx();
                      setExportOpen(false);
                    }}
                    className="w-full text-left px-3.5 py-2 hover:bg-gray-50 flex items-center gap-2 text-gray-700"
                  >
                    <FileText size={14} className="text-blue-600" />
                    Word Full (.docx)
                  </button>
                  <button
                    onClick={() => {
                      handleDownloadMarkdown();
                      setExportOpen(false);
                    }}
                    className="w-full text-left px-3.5 py-2 hover:bg-gray-50 flex items-center gap-2 text-gray-700"
                  >
                    <FileCode size={14} className="text-purple-600" />
                    Markdown Full (.md)
                  </button>
                  <button
                    onClick={async () => {
                      setExportOpen(false);
                      try {
                        const res = await exportResourcesZip(project.id);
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
                    className="w-full text-left px-3.5 py-2 hover:bg-emerald-50 flex items-center gap-2 text-emerald-700 font-semibold border-t border-gray-100"
                  >
                    <Download size={14} className="text-emerald-600" />
                    Reference PDFs Folder (.zip)
                  </button>
                </div>
              )}
            </div>

            {/* Close */}
            <button
              onClick={onClose}
              className="text-gray-400 hover:text-gray-600 p-1.5 rounded-lg hover:bg-gray-200 transition"
              title="Close Preview"
            >
              <X size={18} />
            </button>
          </div>
        </div>

        {/* HUMANIZER EXPANDED CONTROL PANEL */}
        {showHumanizeModal && (
          <div className="bg-slate-900 text-white border-b border-slate-800 p-4 md:p-5 text-xs transition-all animate-in slide-in-from-top-2 duration-200 max-h-[45vh] overflow-y-auto">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3 mb-3">
              <div className="flex items-center gap-2">
                <div className="p-1.5 rounded-lg bg-gradient-to-br from-indigo-500 to-purple-600 text-white">
                  <Sparkles size={16} />
                </div>
                <div>
                  <h3 className="font-bold text-sm text-white flex items-center gap-2">
                    Academic Manuscript Humanizer & AI Pattern Stripper
                  </h3>
                  <p className="text-slate-400 text-[11px]">
                    Transforms repetitive syntax, AI cliches, and robotic flow into natural, senior scholar writing across your full manuscript.
                  </p>
                </div>
              </div>

              {/* Status / Success Notice */}
              {appliedSuccess && (
                <div className="bg-emerald-950/80 border border-emerald-500/80 text-emerald-300 px-3 py-1.5 rounded-lg flex items-center gap-2 text-xs font-semibold">
                  <CheckCircle2 size={14} className="text-emerald-400" />
                  <span>All humanized sections applied & saved to database!</span>
                </div>
              )}
            </div>

            {/* Controls Row: Engine Selection & Protected Keywords */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-3">
              {/* Engine Selection */}
              <div className="bg-slate-800/90 border border-slate-700/80 rounded-xl p-3 space-y-1.5">
                <label className="block text-[11px] font-bold text-slate-300">
                  AI Humanizer Engine
                </label>
                <select
                  value={activeProvider}
                  onChange={(e) => {
                    const p = getHumanizerProviderMeta(e.target.value);
                    setActiveProvider(e.target.value);
                    if (p && p.models?.[0]) setActiveModel(p.models[0]);
                  }}
                  className="w-full bg-slate-900 border border-slate-700 text-white rounded-lg p-2 text-xs font-semibold focus:ring-1 focus:ring-indigo-500"
                >
                  {HUMANIZER_PROVIDERS.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.label}
                    </option>
                  ))}
                </select>
                <p className="text-[10.5px] text-slate-400">
                  {getHumanizerProviderMeta(activeProvider).description}
                </p>

                {getHumanizerProviderMeta(activeProvider).supportsBackbone ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                    <div>
                      <label className="block text-[10px] font-semibold text-slate-400 mb-0.5">
                        Cloud LLM Backbone
                      </label>
                      <select
                        value={activeLlmBackbone}
                        onChange={(e) => {
                          const bb = e.target.value;
                          setActiveLlmBackbone(bb);
                          if (bb !== 'auto') {
                            const bbMeta = LLM_PROVIDERS.find((p) => p.id === bb);
                            setActiveModel(bbMeta?.models?.[0] || '');
                          } else {
                            setActiveModel(getHumanizerProviderMeta(activeProvider).models?.[0] || '');
                          }
                        }}
                        className="w-full bg-slate-900 border border-slate-700 text-white rounded-lg p-1.5 text-[11px]"
                      >
                        {CLOUD_BACKBONE_OPTIONS.map((opt) => (
                          <option key={opt.id} value={opt.id}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    <BackboneModelSelect
                      backbone={activeLlmBackbone}
                      model={activeModel}
                      onChange={setActiveModel}
                      dark
                      label="Backbone Model"
                    />
                  </div>
                ) : (
                  (getHumanizerProviderMeta(activeProvider).models?.length || 0) > 1 && (
                    <div className="pt-1">
                      <label className="block text-[10px] font-semibold text-slate-400 mb-0.5">
                        Model
                      </label>
                      <select
                        value={activeModel}
                        onChange={(e) => setActiveModel(e.target.value)}
                        className="w-full bg-slate-900 border border-slate-700 text-white rounded-lg p-1.5 text-[11px] font-mono"
                      >
                        {(getHumanizerProviderMeta(activeProvider).models || []).map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                      </select>
                    </div>
                  )
                )}
                {(activeProvider === 'stealth' || getHumanizerProviderMeta(activeProvider).supportsStealthControls) && (
                  <div className="grid grid-cols-3 gap-1.5 pt-1.5 border-t border-slate-700/70">
                    <div>
                      <label className="block text-[10px] font-semibold text-slate-400 mb-0.5">
                        Stealth Tier
                      </label>
                      <select
                        value={stealthTier}
                        onChange={(e) => setStealthTier(e.target.value)}
                        className="w-full bg-slate-900 border border-slate-700 text-white rounded-lg p-1.5 text-[10.5px]"
                      >
                        {STEALTH_TIERS.map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-[10px] font-semibold text-slate-400 mb-0.5">
                        Readability
                      </label>
                      <select
                        value={stealthReadability}
                        onChange={(e) => setStealthReadability(e.target.value)}
                        className="w-full bg-slate-900 border border-slate-700 text-white rounded-lg p-1.5 text-[10.5px]"
                      >
                        {STEALTH_READABILITY_OPTIONS.map((r) => (
                          <option key={r} value={r.toLowerCase()}>
                            {r}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-[10px] font-semibold text-slate-400 mb-0.5">
                        Purpose
                      </label>
                      <select
                        value={stealthPurpose}
                        onChange={(e) => setStealthPurpose(e.target.value)}
                        className="w-full bg-slate-900 border border-slate-700 text-white rounded-lg p-1.5 text-[10.5px]"
                      >
                        {STEALTH_PURPOSE_OPTIONS.map((p) => (
                          <option key={p} value={p.toLowerCase()}>
                            {p}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                )}
              </div>

              {/* Protected Keywords */}
              <div className="bg-slate-800/90 border border-slate-700/80 rounded-xl p-3 space-y-1">
                <div className="flex items-center justify-between">
                  <label className="block text-[11px] font-bold text-slate-300">
                    Keywords to Protect
                  </label>
                  <span className="text-[10px] text-emerald-400 font-semibold">
                    Citations Locked Automatically
                  </span>
                </div>
                <input
                  type="text"
                  value={protectedKeywords}
                  onChange={(e) => setProtectedKeywords(e.target.value)}
                  placeholder="Enter keywords to keep exact: e.g. neural network, ANOVA, p < 0.05"
                  className="w-full bg-slate-900 border border-slate-700 text-white rounded-lg p-2 text-xs focus:ring-1 focus:ring-indigo-500 placeholder-slate-500"
                />
                <p className="text-[10.5px] text-slate-400">
                  In-text citations (Smith et al., 2021) and specific keywords are shielded across all sections.
                </p>
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs text-emerald-200 bg-emerald-950/50 border border-emerald-800/70 rounded-xl px-3 py-2 mb-3 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={untilZero}
                onChange={(e) => setUntilZero(e.target.checked)}
                className="w-4 h-4 rounded text-emerald-500 focus:ring-emerald-400 border-slate-600"
              />
              <div>
                <span className="font-bold text-white block">Do not stop until 0% AI is achieved</span>
                <span className="text-[10.5px] text-emerald-300 block">
                  Reiterates ZeroGPT sentence surgery up to 50 passes per section until 0% AI or manual Stop &amp; Keep Best
                </span>
              </div>
            </label>

            {/* Author Voice Anchor (Phase 2 Adaptive Prompting) */}
            <div className="bg-slate-800/80 border border-slate-700/80 rounded-xl p-3 mb-3 space-y-2">
              <div
                className="flex items-center justify-between cursor-pointer select-none"
                onClick={() => setShowAuthorVoice(!showAuthorVoice)}
              >
                <div className="flex items-center gap-2">
                  <label className="text-[11px] font-bold text-slate-300 cursor-pointer">
                    Author Voice Anchor (Optional)
                  </label>
                  <span className="text-[10px] bg-indigo-900/60 text-indigo-300 border border-indigo-700/60 px-2 py-0.5 rounded-full font-medium">
                    Phase 2 Cadence Calibration
                  </span>
                </div>
                <span className="text-[11px] text-indigo-400 hover:text-indigo-300 font-medium">
                  {showAuthorVoice ? 'Hide Writing Sample' : '+ Add Writing Sample to Anchor Cadence'}
                </span>
              </div>
              {showAuthorVoice && (
                <div className="space-y-1.5 pt-1">
                  <textarea
                    rows={3}
                    value={authorVoiceSample}
                    onChange={(e) => setAuthorVoiceSample(e.target.value)}
                    placeholder="Paste 1–3 paragraphs of your own natural academic writing here. The engine calculates your empirical sentence length distribution, standard deviation (burstiness target), and epistemic hedging frequency to steer the output into your personal scholarly rhythm."
                    className="w-full bg-slate-900 border border-slate-700 text-white rounded-lg p-2.5 text-xs focus:ring-1 focus:ring-indigo-500 placeholder-slate-500 font-sans leading-relaxed"
                  />
                  <p className="text-[10.5px] text-slate-400">
                    Provides an empirical human author baseline vector to calibrate burstiness and sentence variance, eliminating AI machine symmetry.
                  </p>
                </div>
              )}
            </div>

            {/* Scope selection */}
            <div className="bg-slate-800/80 border border-slate-700/80 rounded-xl p-3 mb-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-300 text-[11px]">
                  Sections to Humanize ({selectedSectionIds.length} of {sections.length} selected):
                </span>
                <div className="flex gap-2 text-[10px]">
                  <button
                    onClick={selectAllSections}
                    className="text-indigo-400 hover:text-indigo-300 underline"
                  >
                    Select All
                  </button>
                  <span className="text-slate-600">•</span>
                  <button
                    onClick={selectCommittedSectionsOnly}
                    className="text-indigo-400 hover:text-indigo-300 underline"
                  >
                    Committed Only ({committedSections.length})
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {sections.map((sec) => {
                  const isSelected = selectedSectionIds.includes(sec.id);
                  const isDone = Boolean(humanizedResults[sec.id]);
                  return (
                    <button
                      key={sec.id}
                      onClick={() => toggleSectionSelection(sec.id)}
                      className={`px-2.5 py-1 rounded-lg text-[11px] font-medium border transition flex items-center gap-1.5 ${
                        isSelected
                          ? 'bg-indigo-600 text-white border-indigo-500 shadow-2xs'
                          : 'bg-slate-900 text-slate-400 border-slate-700 hover:border-slate-600'
                      }`}
                    >
                      <span>{sec.name}</span>
                      {isDone && <Check size={11} className="text-emerald-300" />}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Execution / Real-Time Progress Bar */}
            {isHumanizing && (
              <div className="mb-3">
                <HumanizeProgressBar
                  active={isHumanizing}
                  progress={innerProgress}
                  variant="dark"
                  verifyZeroGpt={false}
                  batchProgress={progress}
                  onCancel={(jid) => cancelHumanizeJob(jid).catch(() => {})}
                />
              </div>
            )}

            {humanizeError && (
              <p className="text-red-400 text-xs mb-3 font-medium bg-red-950/40 p-2 rounded-lg border border-red-800/60">
                {humanizeError}
              </p>
            )}

            {/* Action Buttons & ZeroGPT Integration */}
            <div className="flex flex-wrap items-center justify-between gap-3 pt-1 border-t border-slate-800">
              <div className="flex items-center gap-2">
                <button
                  onClick={handleStartHumanize}
                  disabled={isHumanizing || selectedSectionIds.length === 0}
                  className="flex items-center gap-2 bg-gradient-to-r from-indigo-500 to-purple-600 hover:from-indigo-400 hover:to-purple-500 disabled:opacity-50 text-white px-4 py-2 rounded-xl text-xs font-bold shadow-md transition"
                >
                  {isHumanizing ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />}
                  <span>{isHumanizing ? 'Humanizing Manuscript…' : 'Start Manuscript Humanization'}</span>
                </button>

                {Object.keys(humanizedResults).length > 0 && (
                  <button
                    onClick={handleApplyAllChanges}
                    disabled={isHumanizing}
                    className="flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white px-4 py-2 rounded-xl text-xs font-bold shadow-md transition"
                    title="Overwrite section contents with humanized text in editor and database"
                  >
                    <CheckCircle2 size={14} />
                    <span>Apply Changes to Manuscript</span>
                  </button>
                )}
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={handleCheckZeroGPT}
                  disabled={zgLoading}
                  className="flex items-center gap-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 px-3 py-2 rounded-xl text-xs font-semibold transition"
                  title="Verify manuscript with ZeroGPT AI detector"
                >
                  {zgLoading ? <Loader2 size={13} className="animate-spin" /> : <ShieldCheck size={13} className="text-emerald-400" />}
                  <span>{zgReport ? 'Re-check ZeroGPT Score' : 'Check ZeroGPT Score'}</span>
                </button>

                {zgReport && (() => {
                  const zgScore =
                    typeof zgReport.ai_percentage === 'number'
                      ? zgReport.ai_percentage
                      : typeof zgReport.fake_percentage === 'number'
                      ? zgReport.fake_percentage
                      : (parseFloat(zgReport.ai_percentage || zgReport.fake_percentage) || 0);
                  return (
                    <span
                      className={`px-3 py-1.5 rounded-lg text-xs font-bold border flex items-center gap-1.5 ${
                        zgScore <= 15
                          ? 'bg-emerald-950 text-emerald-300 border-emerald-600'
                          : zgScore <= 35
                          ? 'bg-amber-950 text-amber-300 border-amber-600'
                          : 'bg-red-950 text-red-300 border-red-600'
                      }`}
                    >
                      <ShieldCheck size={13} className={zgScore <= 15 ? 'text-emerald-400' : 'text-amber-400'} />
                      <span>ZeroGPT: {zgScore}% AI</span>
                      <span className="text-[10px] font-normal opacity-80">
                        ({zgReport.feedback || (zgScore <= 15 ? 'Human Written' : 'AI Flagged')})
                      </span>
                    </span>
                  );
                })()}
              </div>
            </div>
          </div>
        )}

        {/* Article Document Viewer Body */}
        <div className="flex-1 overflow-y-auto p-6 md:p-12 bg-gray-100/50 flex justify-center">
          <div
            className={`w-full max-w-4xl bg-white border border-gray-200/90 shadow-sm rounded-xl p-8 md:p-16 transition-all ${
              fontFamily === 'serif' ? 'font-serif' : 'font-sans'
            }`}
          >
            {/* Academic Header Banner */}
            <div className="border-b-2 border-gray-900 pb-6 mb-8 text-center">
              {project?.journal_name && (
                <div className="text-xs uppercase font-sans tracking-widest text-gray-500 font-bold mb-2">
                  Target Journal: {project.journal_name}
                </div>
              )}

              {isEditingTitle ? (
                <div className="max-w-2xl mx-auto my-2 space-y-2 font-sans">
                  <textarea
                    value={titleDraft}
                    onChange={(e) => setTitleDraft(e.target.value)}
                    rows={2}
                    className="w-full text-center text-xl md:text-2xl font-bold text-gray-900 border-2 border-indigo-400 rounded-xl p-2.5 focus:outline-none focus:ring-2 focus:ring-indigo-500 shadow-inner"
                    placeholder="Enter manuscript title..."
                    autoFocus
                  />
                  <div className="flex items-center justify-center gap-2">
                    <button
                      onClick={handleSaveTitle}
                      disabled={savingTitle || !titleDraft.trim()}
                      className="inline-flex items-center gap-1.5 px-3 py-1 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold rounded-lg shadow-xs transition disabled:opacity-50"
                    >
                      {savingTitle ? <Loader2 size={12} className="animate-spin" /> : <CheckCheck size={13} />}
                      <span>{savingTitle ? 'Saving...' : 'Save Title'}</span>
                    </button>
                    <button
                      onClick={() => {
                        setTitleDraft(project?.title || '');
                        setIsEditingTitle(false);
                      }}
                      className="px-3 py-1 bg-gray-100 hover:bg-gray-200 text-gray-700 text-xs font-medium rounded-lg transition"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div className="group relative inline-block">
                  <h1 className="text-2xl md:text-3xl font-extrabold text-gray-900 leading-tight inline">
                    {project?.title || 'Academic Manuscript'}
                  </h1>
                  <button
                    onClick={() => {
                      setTitleDraft(project?.title || '');
                      setIsEditingTitle(true);
                    }}
                    className="opacity-0 group-hover:opacity-100 ml-2.5 p-1 text-gray-400 hover:text-indigo-600 transition inline-flex items-center gap-1 rounded hover:bg-gray-100 text-xs font-sans align-middle"
                    title="Click to edit manuscript title"
                  >
                    <Edit2 size={13} />
                    <span className="text-[11px] font-medium">Edit Title</span>
                  </button>
                </div>
              )}

              <div className="mt-4 text-xs font-sans text-gray-700 space-y-1 relative group">
                {authorsList.length > 0 ? (
                  <>
                    <p className="font-bold text-gray-900 text-sm">
                      {authorsList.map((a) => a.name).filter(Boolean).join(', ')}
                    </p>
                    <p className="text-gray-600 italic text-[11px]">
                      {authorsList
                        .map((a) => [a.department, a.institution].filter(Boolean).join(' • '))
                        .filter(Boolean)
                        .join(' | ')}
                    </p>
                  </>
                ) : (
                  <>
                    <p className="font-semibold text-gray-800">
                      Primary Investigator & Research Co-Authors
                    </p>
                    <p className="italic text-gray-500">
                      Department of Scholarly Investigation · Peer-Reviewed Research Preprint
                    </p>
                  </>
                )}
                <div className="flex items-center justify-center gap-2 pt-1 text-[11px] text-gray-400">
                  <span>Manuscript Generated & Grounded with ArticleAid · {new Date().toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' })}</span>
                  <button
                    onClick={() => setAuthorsModalOpen(true)}
                    className="text-indigo-600 hover:text-indigo-800 font-semibold underline text-[10.5px] ml-1"
                  >
                    Edit Authors & Department
                  </button>
                </div>
              </div>
            </div>

            {/* Assembled Sections */}
            <div
              className={`transition-all ${layoutMode === 'two-column' ? 'mb-6' : 'space-y-8'}`}
              style={
                layoutMode === 'two-column'
                  ? {
                      columnCount: 2,
                      columnGap: '2.5rem',
                      columnRule: '1px solid #e5e7eb',
                      widows: 2,
                      orphans: 2,
                    }
                  : {
                      columnCount: 1,
                    }
              }
            >
              {sections.map((sec, idx) => {
                const words = countWords(sec.content);
                const humanized = humanizedResults[sec.id];

                return (
                  <section
                    key={sec.id || idx}
                    className="mb-8 group relative"
                  >
                    {/* Section title & badge */}
                    <div
                      className="flex items-center justify-between border-b border-gray-200 pb-1.5 mb-3"
                      style={{ breakAfter: 'avoid', breakInside: 'avoid' }}
                    >
                      <h2 className="text-lg font-bold text-gray-900 tracking-tight flex items-center gap-2">
                        <span>{idx + 1}. {sec.name}</span>
                        {humanized && (
                          <span className="text-[10px] bg-purple-50 text-purple-700 border border-purple-200 font-semibold px-2 py-0.5 rounded-full font-sans">
                            Humanized ({humanized.words}w)
                          </span>
                        )}
                        {humanized?.surrogateMetrics?.after && (
                          <span className="text-[10px] bg-emerald-50 text-emerald-700 border border-emerald-200 font-semibold px-2 py-0.5 rounded-full font-sans">
                            Surrogate Risk: {humanized.surrogateMetrics.after.stealth_risk_percent}%
                          </span>
                        )}
                      </h2>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => handleHumanizeSingleSection(sec)}
                          disabled={isHumanizing || humanizingSectionId === sec.id || !sec.content}
                          className="inline-flex items-center gap-1 text-[11px] text-indigo-600 hover:text-indigo-800 bg-indigo-50 hover:bg-indigo-100 border border-indigo-200/60 px-2 py-0.5 rounded font-medium transition"
                          title="Humanize only this section and preview diff"
                        >
                          {humanizingSectionId === sec.id ? (
                            <Loader2 size={10} className="animate-spin text-indigo-600" />
                          ) : (
                            <Sparkles size={10} className="text-indigo-600" />
                          )}
                          <span>{humanizingSectionId === sec.id ? 'Humanizing…' : 'Humanize Section'}</span>
                        </button>
                        <span className="text-[11px] font-sans text-gray-400">
                          {words} words {sec.is_committed && '• ✓ Committed'}
                        </span>
                      </div>
                    </div>

                    {/* Section body */}
                    {humanizingSectionId === sec.id && (
                      <div className="mb-3 font-sans">
                        <HumanizeProgressBar
                          active={true}
                          progress={innerProgress}
                          variant="light"
                          verifyZeroGpt={true}
                          compact={true}
                          onCancel={(jid) => cancelHumanizeJob(jid).catch(() => {})}
                        />
                      </div>
                    )}
                    {humanized ? (
                      <div className="space-y-2">
                        <div
                          className="text-gray-900 text-[14px] leading-relaxed space-y-4 academic-body prose prose-sm max-w-none bg-purple-50/20 p-3 rounded-lg border border-purple-100"
                          dangerouslySetInnerHTML={{ __html: humanized.html }}
                        />
                        {humanized.breakdown && (
                          <div className="flex flex-wrap gap-1.5 pt-1 text-[10px] font-sans">
                            {Number(humanized.breakdown?.nominalizations_unpacked || 0) > 0 && (
                              <span className="bg-emerald-50 text-emerald-700 border border-emerald-200 px-2 py-0.5 rounded-full font-medium">
                                ✓ {humanized.breakdown.nominalizations_unpacked} Nominalizations Unpacked
                              </span>
                            )}
                            {Number(humanized.breakdown?.clause_inversions || 0) > 0 && (
                              <span className="bg-indigo-50 text-indigo-700 border border-indigo-200 px-2 py-0.5 rounded-full font-medium">
                                ✓ {humanized.breakdown.clause_inversions} Clause Inversions
                              </span>
                            )}
                            {Number(humanized.breakdown?.mini_conclusions_pruned || 0) > 0 && (
                              <span className="bg-purple-50 text-purple-700 border border-purple-200 px-2 py-0.5 rounded-full font-medium">
                                ✓ {humanized.breakdown.mini_conclusions_pruned} Mini-Conclusions Pruned
                              </span>
                            )}
                            {Number(humanized.breakdown?.triplets_dismantled || 0) > 0 && (
                              <span className="bg-amber-50 text-amber-700 border border-amber-200 px-2 py-0.5 rounded-full font-medium">
                                ✓ {humanized.breakdown.triplets_dismantled} Triplets Broken
                              </span>
                            )}
                          </div>
                        )}
                        <div className="flex items-center justify-between text-[11px] font-sans text-purple-700 pt-1">
                          <span>Humanized with {activeProvider} ({activeModel})</span>
                          <button
                            onClick={() => onSectionUpdate?.(sec.id, { content: humanized.html })}
                            className="text-indigo-600 hover:text-indigo-800 font-bold underline"
                          >
                            Save this section
                          </button>
                        </div>
                      </div>
                    ) : sec.content ? (
                      <div
                        className="text-gray-800 text-[14px] leading-relaxed space-y-4 academic-body prose prose-sm max-w-none"
                        dangerouslySetInnerHTML={{ __html: sec.content }}
                      />
                    ) : (
                      <p className="text-xs italic text-gray-400 font-sans py-2">
                        [Section not yet drafted. Open this section in the editor to draft with the Senior Scholar persona.]
                      </p>
                    )}
                  </section>
                );
              })}

              {/* Full Verified References Appendix if references exist */}
              {references.length > 0 && (
                <section className="pt-4 border-t-2 border-gray-900 mt-8">
                  <div
                    className="flex items-center justify-between border-b border-gray-200 pb-1.5 mb-3"
                    style={{ breakAfter: 'avoid', breakInside: 'avoid' }}
                  >
                    <h2 className="text-lg font-bold text-gray-900 tracking-tight">
                      Verified Scholarly References Ledger
                    </h2>
                    <span className="text-[11px] font-sans bg-indigo-50 text-indigo-700 px-2 py-0.5 rounded-full font-semibold">
                      {references.length} Sources Grounded
                    </span>
                  </div>

                  <div className="space-y-3 font-sans text-xs">
                    {references.map((ref, idx) => {
                      const url = getRefUrl(ref);
                      return (
                        <div
                          key={ref.id || idx}
                          className="pl-6 -indent-6 leading-relaxed text-gray-800"
                          style={{ breakInside: 'avoid' }}
                        >
                          <span className="font-semibold mr-1">[{idx + 1}]</span>
                          <span>{ref.formatted_apa || ref.raw_text || ref.doi}</span>
                          {url && (
                            <a
                              href={url}
                              target="_blank"
                              rel="noreferrer"
                              className="ml-2 inline-flex items-center gap-0.5 text-indigo-600 hover:text-indigo-800 hover:underline text-[11px]"
                            >
                              [Direct Access Link]
                              <ExternalLink size={9} />
                            </a>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Authors & Affiliations Modal */}
      <AuthorsModal
        isOpen={authorsModalOpen}
        onClose={() => setAuthorsModalOpen(false)}
        project={project}
        onProjectUpdated={(updated) => {
          if (project) Object.assign(project, updated);
        }}
      />

      {/* Select Sections & Custom Export Modal */}
      <ExportModal
        isOpen={exportModalOpen}
        onClose={() => setExportModalOpen(false)}
        project={project}
        sections={sections}
        references={references}
      />

      {/* Grammar Check Modal */}
      <GrammarCheckModal
        isOpen={showGrammarModal}
        onClose={() => setShowGrammarModal(false)}
        originalText={getFullPlainText()}
        grammarReport={grammarReport}
        onApplyCorrection={handleApplyFullGrammarCorrection}
      />

      {/* Humanized Text Preview, ZeroGPT & Grammar Verification Modal */}
      <ErrorBoundary title="Humanized Preview Modal Error" onReset={() => setShowHumanizedPreviewModal(false)}>
        <HumanizedPreviewModal
          isOpen={showHumanizedPreviewModal}
          onClose={() => setShowHumanizedPreviewModal(false)}
          title={previewModalData.title}
          originalText={previewModalData.originalText}
          humanizedText={previewModalData.humanizedText}
          initialZeroGptReport={previewModalData.initialZeroGptReport}
          versions={previewModalData.versions || []}
          recommendedVersionIndex={previewModalData.recommendedVersionIndex || 0}
          onApply={previewModalData.onApply}
        />
      </ErrorBoundary>
    </div>
  );
}
