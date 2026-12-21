import React, { useState, useCallback, useEffect } from 'react';
import { useEditor, EditorContent } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import { TableKit } from '@tiptap/extension-table';
import CharacterCount from '@tiptap/extension-character-count';
import Placeholder from '@tiptap/extension-placeholder';
import {
  Loader2,
  Scissors,
  Wand2,
  ChevronDown,
  ChevronUp,
  Sparkles,
  CheckCircle2,
  Sliders,
  X,
  FileText,
  BookmarkCheck,
  Eye,
  RefreshCw,
  ShieldCheck,
  ArrowRight,
  Sparkle,
  Type,
  Layers,
  BookCheck,
  Search,
  ScanEye,
  Download,
  Compass,
  Target,
  Trash2,
  Edit2,
} from 'lucide-react';
import WordCountBadge from './WordCountBadge';
import GrammarCheckModal from './GrammarCheckModal';
import HumanizedPreviewModal from './HumanizedPreviewModal';
import HumanizeProgressBar from './HumanizeProgressBar';
import VersionSelectorPanel from './VersionSelectorPanel';
import UndetectableWidget from './UndetectableWidget';
import ErrorBoundary from './ErrorBoundary';
import {
  draftSection,
  reviseSection,
  getSectionCheckStatus,
} from '../api/drafting';
import { humanizeText, rewriteTone, checkZeroGPT, cancelHumanizeJob } from '../api/humanize';
import { checkGrammar } from '../api/quality';
import { syncInternalReferences } from '../api/references';
import {
  HUMANIZER_PROVIDERS,
  LLM_PROVIDERS,
  CLOUD_BACKBONE_OPTIONS,
  CLEVER_WRITING_STYLES,
  STEALTH_TIERS,
  STEALTH_READABILITY_OPTIONS,
  STEALTH_PURPOSE_OPTIONS,
  getHumanizerProviderMeta,
} from '../data/providers';
import BackboneModelSelect from './BackboneModelSelect';
import CleverHumanizeModal from './CleverHumanizeModal';
import {
  editorToMarkdownText,
  restoreAndRepairTables,
  textToEditorHtml,
  fixUnrenderedTablesFiguresAndMarkdownInHtml,
} from '../utils/tableFormat';

function countWords(text) {
  if (!text || text.trim() === '') return 0;
  return text.trim().split(/\s+/).length;
}

const PRESET_LIMITS = [250, 500, 800, 1000, 1200, 1500, 2000];

export default function SectionEditor({
  projectId,
  projectTitle,
  onEditProjectTitle,
  section,
  provider,
  model,
  totalManuscriptWords = 0,
  referencesCount = 0,
  onOpenReferencesPanel,
  onContentChange,
  onSectionUpdate,
  onOpenFullContentModal,
  onOpenExportModal,
}) {
  const [loading, setLoading] = useState(false);
  const [loadingAction, setLoadingAction] = useState('');
  const [showNotes, setShowNotes] = useState(false);
  const [notes, setNotes] = useState(section?.notes || '');
  const [error, setError] = useState('');

  // Author Directives & Section Alteration State
  const [showDirectives, setShowDirectives] = useState(false);
  const [focusDirectives, setFocusDirectives] = useState('');
  const [removeDirectives, setRemoveDirectives] = useState('');
  const [replaceDirectives, setReplaceDirectives] = useState('');
  const [alteringSection, setAlteringSection] = useState(false);

  // Target word count state (dynamic & adjustable)
  const [targetLimit, setTargetLimit] = useState(section?.word_limit || 800);
  const [isEditingLimit, setIsEditingLimit] = useState(false);

  // Generation statistics for latest run
  const [generationStats, setGenerationStats] = useState(null);

  // Commitment / Full Content state
  const isCommitted = Boolean(section?.is_committed);

  // Grammar Checker State
  const [showGrammarModal, setShowGrammarModal] = useState(false);
  const [checkingGrammar, setCheckingGrammar] = useState(false);
  const [grammarReport, setGrammarReport] = useState(null);

  // Tone Rewrite Modal State
  const [showRewriteModal, setShowRewriteModal] = useState(false);
  const [rewriteToneKey, setRewriteToneKey] = useState('simple_english');
  const [customToneDesc, setCustomToneDesc] = useState('');
  const [rewriteKeywords, setRewriteKeywords] = useState('');
  const [rewriting, setRewriting] = useState(false);
  const [rewriteResult, setRewriteResult] = useState('');

  // Humanize Modal State
  const [showHumanizeModal, setShowHumanizeModal] = useState(false);
  const [humanizeProvider, setHumanizeProvider] = useState(HUMANIZER_PROVIDERS[0].id);
  const [humanizeModel, setHumanizeModel] = useState(HUMANIZER_PROVIDERS[0].models[0]);
  const [humanizeLlmBackbone, setHumanizeLlmBackbone] = useState('auto');
  const [stealthTier, setStealthTier] = useState('stealth');
  const [stealthReadability, setStealthReadability] = useState('University');
  const [stealthPurpose, setStealthPurpose] = useState('Academic Paper');
  const [humanizeKeywords, setHumanizeKeywords] = useState('');
  const [verifyZeroGpt, setVerifyZeroGpt] = useState(true);
  const [untilZero, setUntilZero] = useState(false);
  const [humanizing, setHumanizing] = useState(false);
  const [humanizeProgress, setHumanizeProgress] = useState(null);
  const [humanizeResult, setHumanizeResult] = useState(null);
  const [humanizeVersions, setHumanizeVersions] = useState([]);
  const [selectedHumanizeVerIdx, setSelectedHumanizeVerIdx] = useState(0);
  const [recommendedHumanizeVerIdx, setRecommendedHumanizeVerIdx] = useState(0);
  const [showHumanizedPreviewModal, setShowHumanizedPreviewModal] = useState(false);
  const [previewModalData, setPreviewModalData] = useState({
    title: '',
    originalText: '',
    humanizedText: '',
    initialZeroGptReport: null,
    versions: [],
    recommendedVersionIndex: 0,
    onApply: null,
  });

  // Live ZeroGPT Detector & Background Pre-AI Verification State
  const [zgChecking, setZgChecking] = useState(false);
  const [zgReport, setZgReport] = useState(null);
  const [bgVerifyState, setBgVerifyState] = useState(null);
  const [bgBaselineText, setBgBaselineText] = useState('');
  const [showCleverModal, setShowCleverModal] = useState(false);
  const [cleverWritingStyle, setCleverWritingStyle] = useState('normal');
  const [preHumanizeSnapshot, setPreHumanizeSnapshot] = useState('');
  const [fixingTablesFigures, setFixingTablesFigures] = useState(false);

  const editor = useEditor({
    extensions: [
      StarterKit,
      TableKit,
      CharacterCount,
      Placeholder.configure({
        placeholder: `Draft the ${section?.name || 'section'} here, or click "Draft with Pre-AI Scholar" below to generate using verified literature...`,
      }),
    ],
    content: section?.content || '',
    onUpdate: ({ editor }) => {
      const html = editor.getHTML();
      onContentChange?.(html);
    },
  });

  useEffect(() => {
    if (editor && section?.content && editor.getHTML() !== section.content) {
      editor.commands.setContent(section.content);
    }
    setTargetLimit(section?.word_limit || 800);
    setNotes(section?.notes || '');
    setZgReport(null);
    setBgVerifyState(null);
    setBgBaselineText('');
    setShowCleverModal(false);
    setPreHumanizeSnapshot('');
  }, [section?.id]);

  // Background polling while ZeroGPT verification & Pre-AI surgical refinement runs after drafting
  useEffect(() => {
    if (
      !section?.id ||
      !bgVerifyState ||
      (bgVerifyState.status !== 'queued' && bgVerifyState.status !== 'checking')
    ) {
      return;
    }

    let cancelled = false;
    const poll = async () => {
      try {
        const res = await getSectionCheckStatus(section.id);
        if (cancelled) return;
        const data = res.data || {};
        if (data.status === 'queued' || data.status === 'checking') {
          setBgVerifyState((prev) => ({ ...(prev || {}), status: data.status }));
          return;
        }
        if (data.status === 'done') {
          if (data.zerogpt) {
            setZgReport(data.zerogpt);
          }
          const currentPlain = (editor?.getText() || '').trim();
          const basePlain = (bgBaselineText || '').trim();
          const untouchedSinceDraft = !currentPlain || !basePlain || currentPlain === basePlain;

          if (data.refined && data.content && editor) {
            if (untouchedSinceDraft) {
              const html = textToEditorHtml(data.content);
              editor.commands.setContent(html);
              onContentChange?.(html);
              if (projectId && (data.content.includes('(') || data.content.includes('['))) {
                syncInternalReferences(projectId, data.content).catch(() => {});
              }
              setBgVerifyState({
                status: 'done',
                aiPercent: data.ai_percent,
                verified: data.verified,
                refined: true,
                pendingText: null,
              });
            } else {
              setBgVerifyState({
                status: 'done',
                aiPercent: data.ai_percent,
                verified: data.verified,
                refined: true,
                pendingText: data.content,
              });
            }
          } else {
            setBgVerifyState({
              status: 'done',
              aiPercent: data.ai_percent,
              verified: data.verified,
              refined: Boolean(data.refined),
              pendingText: null,
            });
          }
          return;
        }
        if (data.status === 'error') {
          setBgVerifyState({ status: 'error', error: data.error || 'Background check failed' });
          return;
        }
        if (data.status === 'idle') {
          setBgVerifyState(null);
        }
      } catch {
        // Transient network hiccup; next interval will retry
      }
    };

    const initialTimer = setTimeout(poll, 450);
    const timer = setInterval(poll, 1000);
    return () => {
      cancelled = true;
      clearTimeout(initialTimer);
      clearInterval(timer);
    };
  }, [bgVerifyState?.status, section?.id, bgBaselineText, editor, projectId, onContentChange]);

  const currentSectionWords = editor ? countWords(editor.getText()) : 0;

  // Handle word limit change and persist to DB/parent
  const handleLimitChange = (newLimit) => {
    const val = Math.max(0, parseInt(newLimit, 10) || 0);
    setTargetLimit(val);
    onSectionUpdate?.(section.id, { word_limit: val });
  };

  // Toggle section commitment to Full Content
  const handleToggleCommit = async () => {
    const nextVal = !isCommitted;
    const currentHtml = editor ? editor.getHTML() : (section?.content || '');
    await onSectionUpdate?.(section.id, { is_committed: nextVal, content: currentHtml });
    if (nextVal) {
      setGenerationStats({
        action: `Moved "${section?.name}" to Full Manuscript`,
        generatedWords: currentSectionWords,
        sectionTotal: currentSectionWords,
        targetLimit: targetLimit,
        timestamp: new Date().toLocaleTimeString(),
      });
    }
  };

  // Shared helper to apply drafted/revised text and update background ZeroGPT tracking
  const applySectionContentAndGuard = useCallback(
    (resData) => {
      const textOut = resData?.content || '';
      const wordsGen = resData?.word_count || countWords(textOut);
      const html = textToEditorHtml(textOut);
      editor.commands.setContent(html);
      onContentChange?.(html);

      if (projectId && (textOut.includes('(') || textOut.includes('['))) {
        syncInternalReferences(projectId, textOut).catch(() => {});
      }

      const newSectionTotal = countWords(editor.getText());
      if (resData?.background_verification === 'queued') {
        setBgBaselineText(editor.getText());
        setBgVerifyState({ status: 'queued', refined: false, pendingText: null });
      } else if (resData?.zerogpt) {
        setZgReport(resData.zerogpt);
        setBgVerifyState({
          status: 'done',
          aiPercent: resData.ai_percent,
          verified: resData.verified,
          refined: Boolean(resData.refined),
          pendingText: null,
        });
      } else {
        setBgVerifyState(null);
      }

      return { wordsGen, newSectionTotal };
    },
    [editor, onContentChange, projectId]
  );

  // Run Pre-AI Scholar drafting (+ background ZeroGPT human verification)
  const runSeniorScholarDraft = useCallback(
    async (action) => {
      if (!editor || !provider || !model) {
        setError('Select an LLM provider and model first.');
        return;
      }
      setError('');
      setLoading(true);
      setLoadingAction(action);

      try {
        if (action === 'draft_grounded') {
          const res = await draftSection(
            projectId,
            section?.id,
            provider,
            model,
            'academic (Pre-2016 Scholar)',
            false,
            null,
            targetLimit,
            {
              articleTitle: projectTitle,
              focus: focusDirectives.trim(),
              remove: removeDirectives.trim(),
              replace: replaceDirectives.trim(),
              verifyHuman: true,
              verifyInBackground: true,
              targetAiPercent: 0.0,
            }
          );
          const { wordsGen, newSectionTotal } = applySectionContentAndGuard(res.data);

          setGenerationStats({
            action: 'Drafted Grounded Content',
            generatedWords: wordsGen,
            sectionTotal: newSectionTotal,
            targetLimit: targetLimit,
            timestamp: new Date().toLocaleTimeString(),
          });
        } else {
          const currentText = editorToMarkdownText(editor);
          const res = await reviseSection(
            projectId,
            section?.id,
            action,
            currentText,
            provider,
            model,
            null,
            targetLimit,
            {
              articleTitle: projectTitle,
              notes: notes.trim(),
              focus: focusDirectives.trim(),
              remove: removeDirectives.trim(),
              replace: replaceDirectives.trim(),
              verifyHuman: true,
              verifyInBackground: true,
              targetAiPercent: 0.0,
            }
          );
          const { wordsGen, newSectionTotal } = applySectionContentAndGuard(res.data);

          setGenerationStats({
            action: action === 'expand' ? 'Expanded Section' : 'Tightened Section',
            generatedWords: wordsGen,
            sectionTotal: newSectionTotal,
            targetLimit: targetLimit,
            timestamp: new Date().toLocaleTimeString(),
          });
        }
      } catch (err) {
        setError('Generation failed: ' + (err?.response?.data?.detail || err.message));
      } finally {
        setLoading(false);
        setLoadingAction('');
      }
    },
    [editor, provider, model, projectId, section, targetLimit, notes, projectTitle, focusDirectives, removeDirectives, replaceDirectives, applySectionContentAndGuard]
  );

  // Apply Section Alterations (Direction, What to Focus On, What to Remove or Replace, Title Realignment)
  const handleApplySectionAlteration = async () => {
    if (!editor || !provider || !model) {
      setError('Select an LLM provider and model first.');
      return;
    }
    const currentText = editorToMarkdownText(editor);
    if (!currentText.trim()) {
      return runSeniorScholarDraft('draft_grounded');
    }

    setAlteringSection(true);
    setError('');
    try {
      const res = await reviseSection(
        projectId,
        section?.id,
        'alter',
        currentText,
        provider,
        model,
        null,
        targetLimit,
        {
          articleTitle: projectTitle,
          notes: notes.trim(),
          focus: focusDirectives.trim(),
          remove: removeDirectives.trim(),
          replace: replaceDirectives.trim(),
          verifyHuman: true,
          verifyInBackground: true,
          targetAiPercent: 0.0,
        }
      );
      const { wordsGen, newSectionTotal } = applySectionContentAndGuard(res.data);

      setGenerationStats({
        action: 'Altered & Realigned Section',
        generatedWords: wordsGen,
        sectionTotal: newSectionTotal,
        targetLimit: targetLimit,
        timestamp: new Date().toLocaleTimeString(),
      });
      setShowDirectives(false);
    } catch (err) {
      setError('Alteration failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setAlteringSection(false);
    }
  };

  // Execute Tone Rewrite (supports Simple English for comprehension)
  const handleExecuteRewrite = async () => {
    if (!editor) return;
    const currentText = editorToMarkdownText(editor);
    if (!currentText.trim()) return;

    setRewriting(true);
    setRewriteResult('');
    try {
      const kwList = rewriteKeywords
        .split(',')
        .map((k) => k.trim())
        .filter(Boolean);

      const key = localStorage.getItem(`articleaid_key_${provider}`) || null;

      const res = await rewriteTone({
        text: currentText,
        toneKey: rewriteToneKey,
        customToneDesc: customToneDesc,
        customKeywords: kwList,
        provider,
        model,
        apiKey: key,
      });

      const rawOut = res.data?.rewritten || res.data?.humanized || res.data?.humanizedText || '';
      setRewriteResult(restoreAndRepairTables(currentText, rawOut));
    } catch (err) {
      alert('Rewrite failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setRewriting(false);
    }
  };

  const handleApplyRewrite = () => {
    if (!rewriteResult || !editor) return;
    const repaired = restoreAndRepairTables(editorToMarkdownText(editor), rewriteResult);
    const html = textToEditorHtml(repaired);
    editor.commands.setContent(html);
    onContentChange?.(html);
    if (projectId && (repaired.includes('(') || repaired.includes('['))) {
      syncInternalReferences(projectId, repaired).catch(() => {});
    }
    setShowRewriteModal(false);
    setRewriteResult('');
  };

  // Execute Humanize with live ZeroGPT check
  const handleExecuteHumanize = async () => {
    if (!editor) return;
    const currentText = editorToMarkdownText(editor);
    if (!currentText.trim()) return;

    setHumanizing(true);
    setHumanizeProgress(null);
    setHumanizeResult(null);
    try {
      const kwList = humanizeKeywords
        .split(',')
        .map((k) => k.trim())
        .filter(Boolean);

      const chosenProv = humanizeProvider === 'auto' ? provider : humanizeProvider;
      const meta = getHumanizerProviderMeta(chosenProv);
      const effectiveModel = meta.supportsBackbone
        ? (humanizeLlmBackbone !== 'auto' ? humanizeModel : null)
        : humanizeModel;
      const keyLookupProv =
        meta.supportsBackbone && humanizeLlmBackbone !== 'auto'
          ? humanizeLlmBackbone
          : chosenProv;
      const key = localStorage.getItem(`articleaid_key_${keyLookupProv}`) || null;

      const isClever = chosenProv === 'clever';
      const chosenStyle = isClever ? cleverWritingStyle : 'balanced';
      const res = await humanizeText({
        text: currentText,
        customKeywords: kwList,
        provider: chosenProv,
        llmProvider: meta.supportsBackbone ? humanizeLlmBackbone : null,
        model: effectiveModel,
        style: chosenStyle,
        tone: isClever ? cleverWritingStyle : 'academic',
        apiKey: key,
        verifyZeroGpt: untilZero ? true : verifyZeroGpt,
        maxIterations: untilZero ? 15 : 10,
        targetAiPercent: 0,
        untilZero: Boolean(untilZero),
        sectionType: section?.name,
        stealthTier: meta.supportsStealthControls ? stealthTier : null,
        readability: meta.supportsStealthControls ? stealthReadability : null,
        purpose: meta.supportsStealthControls ? stealthPurpose : null,
        onProgress: setHumanizeProgress,
      });
      setPreHumanizeSnapshot(currentText);

      setHumanizeResult(res.data);
      const vers = Array.isArray(res.data?.versions) ? res.data.versions : [];
      const recIdx =
        typeof res.data?.recommended_version_index === 'number'
          ? res.data.recommended_version_index
          : 0;
      setHumanizeVersions(vers);
      setSelectedHumanizeVerIdx(recIdx);
      setRecommendedHumanizeVerIdx(recIdx);
      if (res.data?.zerogpt) {
        setZgReport(res.data.zerogpt);
      }

      // Automatically open the side-by-side diff & verification preview modal.
      // Use || (not ??) so empty strings also fall through to the next candidate.
      const rawCandidate =
        (typeof res.data?.humanized === 'string' && res.data.humanized) ||
        (typeof res.data?.humanizedText === 'string' && res.data.humanizedText) ||
        (typeof res.data?.rewritten === 'string' && res.data.rewritten) ||
        (typeof res.data?.text === 'string' && res.data.text) ||
        currentText;
      const rawText = typeof rawCandidate === 'string'
        ? rawCandidate
        : (typeof rawCandidate?.text === 'string' ? rawCandidate.text : String(rawCandidate || currentText));
      const humanizedRaw = restoreAndRepairTables(currentText, rawText);

      setPreviewModalData({
        title: `Humanized Comparison: ${section?.name || 'Section'}`,
        originalText: currentText,
        humanizedText: humanizedRaw,
        initialZeroGptReport: res.data?.zerogpt || null,
        versions: vers,
        recommendedVersionIndex: recIdx,
        onApply: (updatedText) => {
          const fixed = restoreAndRepairTables(currentText, updatedText);
          const html = textToEditorHtml(fixed);
          editor.commands.setContent(html);
          onContentChange?.(html);
          if (projectId && (fixed.includes('(') || fixed.includes('['))) {
            syncInternalReferences(projectId, fixed).catch(() => {});
          }
          setShowHumanizeModal(false);
          setHumanizeResult(null);
        },
      });
      setShowHumanizedPreviewModal(true);
    } catch (err) {
      alert('Humanization failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setHumanizing(false);
    }
  };

  const handleApplyHumanize = () => {
    if (!humanizeResult?.humanized && !humanizeResult?.humanizedText) return;
    const textToApply = restoreAndRepairTables(
      editorToMarkdownText(editor),
      humanizeResult.humanized || humanizeResult.humanizedText
    );
    const html = textToEditorHtml(textToApply);
    editor.commands.setContent(html);
    onContentChange?.(html);
    if (projectId && (textToApply.includes('(') || textToApply.includes('['))) {
      syncInternalReferences(projectId, textToApply).catch(() => {});
    }
    setShowHumanizeModal(false);
    setHumanizeResult(null);
  };

  // Targeted repair: ONLY locate & render unrendered tables, scattered/missing figures, and unrendered Markdown
  const handleFixTablesAndFigures = () => {
    if (!editor) return;
    const currentHtml = editor.getHTML();
    if (!currentHtml || !editor.getText().trim()) return;

    setFixingTablesFigures(true);
    setError('');
    try {
      const { html: fixedHtml, fixedCount } = fixUnrenderedTablesFiguresAndMarkdownInHtml(
        currentHtml,
        preHumanizeSnapshot
      );
      if (fixedCount > 0 && fixedHtml !== currentHtml) {
        editor.commands.setContent(fixedHtml);
        onContentChange?.(fixedHtml);
      }
      const updatedWords = countWords(editor.getText());
      setGenerationStats({
        action:
          fixedCount > 0
            ? `Rendered ${fixedCount} unrendered table/figure/markdown block${fixedCount === 1 ? '' : 's'}`
            : 'All tables, figures & markdown already rendered cleanly',
        generatedWords: updatedWords,
        sectionTotal: updatedWords,
        targetLimit: targetLimit,
        timestamp: new Date().toLocaleTimeString(),
      });
    } finally {
      setFixingTablesFigures(false);
    }
  };

  // Run Live ZeroGPT Check
  const handleRunZeroGptCheck = async (targetText = null) => {
    const textToCheck = targetText || editorToMarkdownText(editor) || '';
    if (!textToCheck.trim()) return;

    setZgChecking(true);
    try {
      const res = await checkZeroGPT(textToCheck);
      setZgReport(res.data);
    } catch (err) {
      alert('ZeroGPT check failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setZgChecking(false);
    }
  };

  // Run Grammar Check
  const handleRunGrammarCheck = async () => {
    if (!editor) return;
    const currentText = editorToMarkdownText(editor);
    if (!currentText.trim()) {
      setError('Section is empty. Write or draft content first.');
      return;
    }

    setCheckingGrammar(true);
    setError('');
    try {
      const key = localStorage.getItem(`articleaid_key_${provider}`) || null;
      const res = await checkGrammar({
        text: currentText,
        provider,
        model,
        apiKey: key,
      });
      setGrammarReport(res.data);
      setShowGrammarModal(true);
    } catch (err) {
      setError('Grammar check failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setCheckingGrammar(false);
    }
  };

  const handleApplyGrammarCorrection = (correctedText) => {
    if (!correctedText || !editor) return;
    const html = textToEditorHtml(correctedText);
    editor.commands.setContent(html);
    onContentChange?.(html);
    setShowGrammarModal(false);
    setGrammarReport(null);
  };

  return (
    <div className="flex flex-col h-full gap-3 w-full min-w-0">
      {/* Header bar: Stacked layout guarantees full-width heading & non-overlapping controls */}
      <div className="flex flex-col gap-3 border-b border-[#EFECE4] pb-3.5 w-full min-w-0">
        <div className="w-full min-w-0">
          {projectTitle && (
            <div className="flex items-start gap-1.5 text-xs text-gray-500 mb-1 min-w-0">
              <span
                className="font-medium text-[#545149] break-words leading-snug line-clamp-2"
                title={`Manuscript: ${projectTitle}`}
              >
                {projectTitle}
              </span>
              {onEditProjectTitle && (
                <button
                  type="button"
                  onClick={onEditProjectTitle}
                  className="p-0.5 text-gray-400 hover:text-indigo-600 transition shrink-0 mt-0.5"
                  title="Edit manuscript title"
                >
                  <Edit2 size={11} />
                </button>
              )}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <h2 className="font-editorial text-xl sm:text-2xl font-bold text-[#1C1B18] leading-snug break-words">
              {section?.name}
            </h2>
            {isCommitted ? (
              <span className="inline-flex items-center gap-1 bg-emerald-50 text-emerald-700 border border-emerald-200 text-[11px] font-semibold px-2.5 py-0.5 rounded-full whitespace-nowrap shrink-0">
                <BookmarkCheck size={11} className="shrink-0" />
                <span>In Full Content</span>
              </span>
            ) : (
              <span className="text-[11px] font-medium text-amber-700 bg-amber-50 border border-amber-200 px-2.5 py-0.5 rounded-full whitespace-nowrap shrink-0">
                Drafting in progress
              </span>
            )}
          </div>
          <p className="text-xs text-gray-500 mt-1 leading-relaxed break-words">
            Pre-2016 human scholarly voice &middot; background ZeroGPT check runs automatically when writing
          </p>
        </div>

        {/* Word count & action controls */}
        <div className="flex flex-wrap items-center gap-2 w-full min-w-0">
          <WordCountBadge count={currentSectionWords} limit={targetLimit} />

          {/* Background Human-Verification Status Pill */}
          {bgVerifyState && (bgVerifyState.status === 'queued' || bgVerifyState.status === 'checking') && (
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium bg-indigo-50 text-indigo-700 border border-indigo-200 px-2.5 py-0.5 rounded-full whitespace-nowrap shrink-0">
              <Loader2 size={11} className="animate-spin text-indigo-600 shrink-0" />
              <span>Verifying Human Style...</span>
            </span>
          )}
          {bgVerifyState?.status === 'done' && (
            bgVerifyState.verified ? (
              <span
                className={`inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-0.5 rounded-full border whitespace-nowrap shrink-0 ${
                  (bgVerifyState.aiPercent ?? 100) <= 5
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : (bgVerifyState.aiPercent ?? 100) <= 25
                    ? 'bg-amber-50 text-amber-700 border-amber-200'
                    : 'bg-red-50 text-red-700 border-red-200'
                }`}
                title="Live background ZeroGPT verification score"
              >
                <ShieldCheck size={11} className="shrink-0" />
                <span>
                  {bgVerifyState.aiPercent ?? 0}% AI
                  {bgVerifyState.refined ? ' (Auto-refined)' : ' (Human Verified)'}
                </span>
              </span>
            ) : (
              <span
                className="inline-flex items-center gap-1 text-[11px] font-medium bg-gray-100 text-gray-600 border border-gray-200 px-2.5 py-0.5 rounded-full whitespace-nowrap shrink-0"
                title="Detector could not be reached for background check"
              >
                <ScanEye size={11} className="shrink-0" />
                <span>ZeroGPT Unverified</span>
              </span>
            )
          )}
          {bgVerifyState?.pendingText && (
            <button
              type="button"
              onClick={() => {
                const updated = bgVerifyState.pendingText;
                const html = textToEditorHtml(updated);
                editor?.commands.setContent(html);
                onContentChange?.(html);
                setBgVerifyState((prev) => ({ ...prev, pendingText: null }));
              }}
              className="text-[11px] font-semibold bg-emerald-600 hover:bg-emerald-500 text-white px-2.5 py-0.5 rounded-full shadow-2xs transition whitespace-nowrap shrink-0"
            >
              Apply Verified {bgVerifyState.aiPercent ?? 0}% AI Text
            </button>
          )}

          {/* Quick Target adjuster button */}
          <button
            onClick={() => setIsEditingLimit(!isEditingLimit)}
            className="flex items-center gap-1 text-xs bg-gray-100 hover:bg-gray-200 text-gray-700 px-2.5 py-1 rounded-lg transition whitespace-nowrap shrink-0"
            title="Adjust target word limit for this section"
          >
            <Sliders size={12} className="shrink-0" />
            <span>Target: <strong>{targetLimit}w</strong></span>
          </button>

          {/* Move to Full Content Button */}
          <button
            onClick={handleToggleCommit}
            className={`flex items-center gap-1.5 text-xs font-semibold px-3 py-1 rounded-lg transition shadow-xs whitespace-nowrap shrink-0 ${
              isCommitted
                ? 'bg-emerald-600 hover:bg-emerald-500 text-white'
                : 'bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200'
            }`}
            title="Approve and move section content into the full assembled manuscript"
          >
            <BookmarkCheck size={13} className="shrink-0" />
            <span>{isCommitted ? '✓ In Full Content' : 'Move to Full Content'}</span>
          </button>

          {/* Preview Full Content Button */}
          <button
            onClick={onOpenFullContentModal}
            className="flex items-center gap-1 text-xs bg-gray-100 hover:bg-gray-200 text-gray-700 px-2.5 py-1 rounded-lg transition whitespace-nowrap shrink-0"
            title="Preview full article assembled in modal"
          >
            <Eye size={12} className="shrink-0" />
            <span>Preview Full</span>
          </button>

          {/* Export This Section Button */}
          <button
            onClick={() => onOpenExportModal?.(section?.id)}
            className="flex items-center gap-1.5 text-xs bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200/80 px-2.5 py-1 rounded-lg font-medium transition shadow-2xs whitespace-nowrap shrink-0"
            title={`Export ${section?.name || 'this section'} (${currentSectionWords} words) as Word or Markdown`}
          >
            <Download size={12} className="text-indigo-600 shrink-0" />
            <span>Export Section</span>
            <span className="bg-indigo-200/70 text-indigo-900 text-[10px] px-1.5 py-0.5 rounded-full font-bold">
              {currentSectionWords}w
            </span>
          </button>
        </div>
      </div>

      {/* Word Limit Adjustment Panel */}
      {isEditingLimit && (
        <div className="bg-indigo-50/60 border border-indigo-100 rounded-xl p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-indigo-900">Adjust Expected Word Count:</span>
            <input
              type="number"
              min="50"
              max="10000"
              step="50"
              value={targetLimit}
              onChange={(e) => handleLimitChange(e.target.value)}
              className="w-24 px-2 py-1 bg-white border border-indigo-200 rounded-md text-gray-800 font-semibold focus:outline-none focus:ring-1 focus:ring-indigo-500"
            />
            <span className="text-gray-500">words</span>
          </div>

          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-gray-400 text-[11px] mr-1">Presets:</span>
            {PRESET_LIMITS.map((preset) => (
              <button
                key={preset}
                onClick={() => handleLimitChange(preset)}
                className={`px-2 py-0.5 rounded text-[11px] font-medium transition ${
                  targetLimit === preset
                    ? 'bg-indigo-600 text-white'
                    : 'bg-white text-gray-600 hover:bg-indigo-100 hover:text-indigo-800 border border-indigo-100'
                }`}
              >
                {preset}w
              </button>
            ))}
            <button
              onClick={() => setIsEditingLimit(false)}
              className="ml-2 text-gray-400 hover:text-gray-600 p-0.5"
            >
              <X size={14} />
            </button>
          </div>
        </div>
      )}

      {/* Generation Results Banner: Word Count Generated + Section Total + Manuscript Total */}
      {generationStats && (
        <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-3 flex items-start justify-between gap-3 text-xs text-emerald-900 shadow-xs animate-in fade-in duration-200">
          <div className="flex items-start gap-2.5">
            <CheckCircle2 size={16} className="text-emerald-600 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <div className="font-semibold flex items-center gap-2">
                <span>{generationStats.action} ({generationStats.timestamp})</span>
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-emerald-800 text-[11.5px]">
                <div>
                  Words generated in this run:{' '}
                  <strong className="text-emerald-950 font-bold bg-emerald-100/80 px-1.5 py-0.5 rounded">
                    +{generationStats.generatedWords} words
                  </strong>
                </div>
                <div>
                  Current section total:{' '}
                  <strong className="text-emerald-950 font-bold">
                    {currentSectionWords} / {generationStats.targetLimit} words
                  </strong>
                  {generationStats.targetLimit > 0 && (
                    <span className="text-emerald-700 ml-1">
                      ({Math.round((currentSectionWords / generationStats.targetLimit) * 100)}%)
                    </span>
                  )}
                </div>
                <div className="text-emerald-900">
                  Total manuscript word count:{' '}
                  <strong className="text-indigo-900 font-bold">
                    {totalManuscriptWords} words
                  </strong>
                </div>
              </div>
            </div>
          </div>
          <button
            onClick={() => setGenerationStats(null)}
            className="text-emerald-600 hover:text-emerald-900 p-1 rounded"
            title="Dismiss"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {/* Section Alteration / Focus Direction / Title Realignment Panel */}
      <div className="bg-indigo-50/40 border border-indigo-100 rounded-xl p-3 space-y-2">
        <div className="flex items-center justify-between">
          <button
            type="button"
            onClick={() => setShowDirectives(!showDirectives)}
            className="flex items-center gap-2 text-xs font-bold text-indigo-900 hover:text-indigo-700 transition"
          >
            <Compass size={14} className="text-indigo-600" />
            <span>Direct & Alter Section (Focus, Remove, Replace, Title Alignment)</span>
            {(focusDirectives || removeDirectives || replaceDirectives) && (
              <span className="w-2 h-2 rounded-full bg-indigo-600 inline-block" title="Active directives set" />
            )}
            {showDirectives ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>

          {showDirectives && (
            <button
              type="button"
              onClick={handleApplySectionAlteration}
              disabled={alteringSection || (!focusDirectives && !removeDirectives && !replaceDirectives && !notes)}
              className="flex items-center gap-1.5 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold px-3 py-1.5 rounded-lg transition shadow-xs"
            >
              {alteringSection ? <Loader2 size={12} className="animate-spin" /> : <Sparkles size={12} />}
              <span>{alteringSection ? 'Applying Changes...' : 'Apply Alterations to Section'}</span>
            </button>
          )}
        </div>

        {showDirectives && (
          <div className="pt-1 grid grid-cols-1 md:grid-cols-3 gap-2.5 text-xs">
            {/* Focus / Direction */}
            <div className="space-y-1">
              <label className="font-semibold text-gray-700 flex items-center gap-1">
                <Target size={12} className="text-emerald-600" />
                <span>What to Focus On / Direction:</span>
              </label>
              <textarea
                value={focusDirectives}
                onChange={(e) => setFocusDirectives(e.target.value)}
                placeholder="e.g. Center on practical solutions for rural clinics, emphasize low compute costs..."
                rows={3}
                className="w-full border border-gray-200 rounded-lg p-2 text-xs text-gray-800 bg-white focus:outline-none focus:ring-1 focus:ring-indigo-500 resize-none shadow-2xs"
              />
            </div>

            {/* Remove / Omit */}
            <div className="space-y-1">
              <label className="font-semibold text-gray-700 flex items-center gap-1">
                <Trash2 size={12} className="text-red-500" />
                <span>What to Remove / Omit:</span>
              </label>
              <textarea
                value={removeDirectives}
                onChange={(e) => setRemoveDirectives(e.target.value)}
                placeholder="e.g. Cut outdated theoretical background, remove mention of quantum hardware..."
                rows={3}
                className="w-full border border-gray-200 rounded-lg p-2 text-xs text-gray-800 bg-white focus:outline-none focus:ring-1 focus:ring-red-400 resize-none shadow-2xs"
              />
            </div>

            {/* Replace / Substitute */}
            <div className="space-y-1">
              <label className="font-semibold text-gray-700 flex items-center gap-1">
                <RefreshCw size={12} className="text-blue-600" />
                <span>What to Replace / Substitute:</span>
              </label>
              <textarea
                value={replaceDirectives}
                onChange={(e) => setReplaceDirectives(e.target.value)}
                placeholder="e.g. Replace 'neural networks' with 'lightweight edge vision models' to match new title..."
                rows={3}
                className="w-full border border-gray-200 rounded-lg p-2 text-xs text-gray-800 bg-white focus:outline-none focus:ring-1 focus:ring-blue-400 resize-none shadow-2xs"
              />
            </div>

            <div className="md:col-span-3 flex items-center justify-between text-[11px] text-gray-500 pt-0.5 border-t border-indigo-100/60">
              <span>
                💡 <strong>Title Alignment:</strong> Will re-align this section to match the current title:{' '}
                <em className="font-semibold text-indigo-900">"{projectTitle || 'Academic Manuscript'}"</em>
              </span>
              <button
                type="button"
                onClick={() => {
                  setFocusDirectives('');
                  setRemoveDirectives('');
                  setReplaceDirectives('');
                }}
                className="text-gray-400 hover:text-gray-600 text-[11px]"
              >
                Clear directives
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Author Intent / Notes toggle */}
      <div>
        <button
          type="button"
          onClick={() => setShowNotes(!showNotes)}
          className="flex items-center gap-1.5 text-xs font-semibold text-gray-600 hover:text-indigo-600 transition"
        >
          {showNotes ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          Author Research Notes & Specific Angles
          {notes && <span className="w-1.5 h-1.5 rounded-full bg-indigo-500 inline-block" />}
        </button>

        {showNotes && (
          <textarea
            value={notes}
            onChange={(e) => {
              setNotes(e.target.value);
              onSectionUpdate?.(section.id, { notes: e.target.value });
            }}
            placeholder="Add specific empirical points, datasets, or arguments for this section..."
            rows={2}
            className="mt-2 w-full border border-gray-200 rounded-lg p-2.5 text-xs text-gray-700 focus:outline-none focus:ring-1 focus:ring-indigo-500 resize-none"
          />
        )}
      </div>

      {/* References-First Gate Before Writing */}
      {referencesCount === 0 && !/reference|bibliography/i.test(section?.name || '') && (
        <div className="bg-[#FAF8F4] border border-[#7A1F2B]/30 rounded-lg p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-0.5">
            <p className="text-xs font-semibold text-[#7A1F2B] uppercase tracking-wider">
              Step 2 Required Before Writing: Search &amp; Collect References
            </p>
            <p className="text-xs text-[#545149]">
              Collect verifiable, relevant references (with optional Year Range) first so every sentence composed under{' '}
              <strong>{section?.name}</strong> is grounded directly in retrieved studies.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onOpenReferencesPanel?.()}
            className="shrink-0 bg-[#7A1F2B] hover:bg-[#611722] text-white text-xs font-medium px-3.5 py-2 rounded-md transition"
          >
            Search References First →
          </button>
        </div>
      )}

      {/* TipTap Rich Text Editor Container */}
      <div className="border border-[#E6E2D8] rounded-lg focus-within:ring-1 focus-within:ring-[#7A1F2B]/40 focus-within:border-[#7A1F2B] transition-all flex flex-col bg-white min-w-0">
        <div className="p-2.5 sm:p-4 min-h-[280px] sm:min-h-[340px] tiptap-editor overflow-x-auto">
          <EditorContent editor={editor} />
        </div>
      </div>

      {error && <p className="text-red-500 text-xs font-medium">{error}</p>}

      {/* Editorial Researcher Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[#EFECE4]">
        <div className="flex flex-wrap items-center gap-2">
          {/* Main Primary Drafting Trigger */}
          <button
            onClick={() => runSeniorScholarDraft('draft_grounded')}
            disabled={loading || (referencesCount === 0 && !/reference|bibliography/i.test(section?.name || ''))}
            title={
              referencesCount === 0 && !/reference|bibliography/i.test(section?.name || '')
                ? 'Search & collect references first before composing this section'
                : `Draft ${section?.name} grounded in ${referencesCount} verified references`
            }
            className="flex items-center gap-1.5 bg-[#7A1F2B] hover:bg-[#611722] disabled:opacity-45 text-white text-xs font-medium px-4 py-2 rounded-md transition-all"
          >
            {loading && loadingAction === 'draft_grounded' ? (
              <Loader2 size={13} className="animate-spin" />
            ) : (
              <Sparkles size={13} />
            )}
            {referencesCount === 0 && !/reference|bibliography/i.test(section?.name || '')
              ? 'Collect References to Draft'
              : `Compose Section (${targetLimit}w)`}
          </button>

          {/* Target limit quick adjuster pill */}
          <div className="flex items-center gap-1 bg-gray-50 border border-gray-200 rounded-lg px-2.5 py-1 text-xs text-gray-600">
            <span className="text-[11px] text-gray-400">Target:</span>
            <input
              type="number"
              min="50"
              max="5000"
              step="50"
              value={targetLimit}
              onChange={(e) => handleLimitChange(e.target.value)}
              className="w-14 bg-transparent font-semibold text-gray-800 text-xs focus:outline-none"
              title="Set expected word count for this generation"
            />
            <span className="text-[11px] text-gray-400">words</span>
          </div>

          {/* Grammar Check & Auto-Correct Button */}
          <button
            onClick={handleRunGrammarCheck}
            disabled={checkingGrammar || !currentSectionWords}
            className="flex items-center gap-1.5 bg-emerald-50 hover:bg-emerald-100 disabled:opacity-50 text-emerald-800 text-xs font-semibold px-3 py-2 rounded-lg transition border border-emerald-200"
            title="Scan for grammar, spelling, and punctuation issues with auto-correction"
          >
            {checkingGrammar ? <Loader2 size={13} className="animate-spin" /> : <BookCheck size={13} />}
            Grammar Check
          </button>

          {/* Fix Unrendered Tables, Figures & Markdown Button */}
          <button
            type="button"
            onClick={handleFixTablesAndFigures}
            disabled={fixingTablesFigures || !currentSectionWords}
            className="flex items-center gap-1.5 bg-[#FAF8F4] hover:bg-[#F3F0EA] disabled:opacity-50 text-[#1C1B18] text-xs font-semibold px-3 py-2 rounded-lg transition border border-[#D8D3C8]"
            title="Locate unrendered tables, scattered figure captions, or markdown syntax in the editor and render them cleanly"
          >
            {fixingTablesFigures ? <Loader2 size={13} className="animate-spin" /> : <Layers size={13} />}
            Fix Tables, Figures &amp; Markdown
          </button>

          {/* On-demand Clever AI Humanizer Modal Button */}
          <button
            type="button"
            onClick={() => setShowCleverModal(true)}
            disabled={loading || !currentSectionWords}
            className="flex items-center gap-1.5 bg-[#0E7B54]/10 hover:bg-[#0E7B54]/15 disabled:opacity-50 text-[#0E7B54] text-xs font-semibold px-3 py-2 rounded-lg transition border border-[#0E7B54]/30"
            title="Open Clever AI Humanizer modal with section prefilled"
          >
            <Wand2 size={13} />
            Humanize with Clever AI
          </button>

          {/* Rewrite Button (Tone Rewriter & Simple English) */}
          <button
            onClick={() => setShowRewriteModal(true)}
            disabled={loading || !currentSectionWords}
            className="flex items-center gap-1.5 bg-blue-50 hover:bg-blue-100 disabled:opacity-50 text-blue-700 text-xs font-semibold px-3 py-2 rounded-lg transition"
            title="Rewrite in Simple English or other academic tones while keeping keywords and citations"
          >
            <RefreshCw size={13} />
            Rewrite Tone
          </button>

          {/* Humanize Button (ZeroGPT Stealth Humanizer) */}
          <button
            onClick={() => setShowHumanizeModal(true)}
            disabled={loading || !currentSectionWords}
            className="flex items-center gap-1.5 bg-purple-50 hover:bg-purple-100 disabled:opacity-50 text-purple-700 text-xs font-semibold px-3 py-2 rounded-lg transition border border-purple-200/60"
            title="Humanize text to beat ZeroGPT with live detection scoring"
          >
            <Wand2 size={13} />
            Humanize AI
          </button>
        </div>

        {/* Refinement actions */}
        <div className="flex items-center gap-1.5">
          <button
            onClick={() => runSeniorScholarDraft('expand')}
            disabled={loading || !currentSectionWords}
            className="flex items-center gap-1 bg-gray-100 hover:bg-gray-200 disabled:opacity-50 text-gray-700 text-xs px-2.5 py-1.5 rounded-lg transition"
            title={`Expand section toward ${targetLimit} words`}
          >
            {loading && loadingAction === 'expand' ? (
              <Loader2 size={12} className="animate-spin" />
            ) : null}
            Expand
          </button>
          <button
            onClick={() => runSeniorScholarDraft('shorten')}
            disabled={loading || !currentSectionWords}
            className="flex items-center gap-1 bg-gray-100 hover:bg-gray-200 disabled:opacity-50 text-gray-700 text-xs px-2.5 py-1.5 rounded-lg transition"
            title="Concise edit to tighten word count"
          >
            {loading && loadingAction === 'shorten' ? (
              <Loader2 size={12} className="animate-spin" />
            ) : (
              <Scissors size={12} />
            )}
            Shorten
          </button>
        </div>
      </div>

      {/* ------------------------------------------------------------- */}
      {/* TONE REWRITE MODAL (WITH SIMPLE ENGLISH OPTION)               */}
      {/* ------------------------------------------------------------- */}
      {showRewriteModal && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl w-full max-w-2xl max-h-[90vh] shadow-2xl border border-gray-200 flex flex-col overflow-hidden">
            <div className="p-4 border-b border-gray-100 flex items-center justify-between bg-blue-50/50">
              <div className="flex items-center gap-2">
                <RefreshCw size={16} className="text-blue-600" />
                <div>
                  <h3 className="font-bold text-gray-900 text-sm">Rewrite Section to Required Tone</h3>
                  <p className="text-[11px] text-gray-500">
                    Use Simple English to increase comprehension or choose formal peer-reviewer registers
                  </p>
                </div>
              </div>
              <button
                onClick={() => setShowRewriteModal(false)}
                className="text-gray-400 hover:text-gray-600 p-1"
              >
                <X size={16} />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-4 text-xs">
              <div>
                <label className="block font-semibold text-gray-700 mb-1.5">
                  Select Required Tone:
                </label>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    {
                      key: 'simple_english',
                      name: 'Simple English (Recommended)',
                      sub: 'High Comprehension',
                      desc: 'Short sentences, active voice, plain words; makes complex arguments crystal clear.',
                    },
                    {
                      key: 'senior_scholar',
                      name: 'Senior Academic Peer Reviewer',
                      sub: 'Authoritative & Mature',
                      desc: 'Deep domain authority, seasoned scholarly nuance, empirical precision.',
                    },
                    {
                      key: 'formal_journal',
                      name: 'Formal Scientific Journal',
                      sub: 'Strict Journal Style',
                      desc: 'Objective, empirical, publication-standard prose adhering to guidelines.',
                    },
                    {
                      key: 'critical_evaluative',
                      name: 'Critical Evaluative',
                      sub: 'Balanced Peer Critique',
                      desc: 'Methodologically probing, balancing strengths against empirical limitations.',
                    },
                    {
                      key: 'concise_scholarly',
                      name: 'Concise High-Impact',
                      sub: 'Dense & Punchy',
                      desc: 'Maximum analytical density per sentence with zero unnecessary fluff.',
                    },
                  ].map((t) => (
                    <button
                      key={t.key}
                      onClick={() => setRewriteToneKey(t.key)}
                      className={`text-left p-3 rounded-xl border transition ${
                        rewriteToneKey === t.key
                          ? 'border-blue-500 bg-blue-50/70 text-blue-900 font-medium ring-1 ring-blue-500/20'
                          : 'border-gray-200 hover:border-blue-200 text-gray-700'
                      }`}
                    >
                      <div className="font-bold text-xs flex items-center justify-between">
                        <span>{t.name}</span>
                        {t.key === 'simple_english' && (
                          <span className="text-[10px] bg-blue-600 text-white px-1.5 py-0.2 rounded font-semibold">
                            Recommended
                          </span>
                        )}
                      </div>
                      <div className="text-[10.5px] font-semibold text-blue-700 mt-0.5">{t.sub}</div>
                      <div className="text-[11px] text-gray-500 mt-1 leading-snug">{t.desc}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block font-semibold text-gray-700 mb-1">
                  Custom Tone Directives (Optional):
                </label>
                <input
                  type="text"
                  value={customToneDesc}
                  onChange={(e) => setCustomToneDesc(e.target.value)}
                  placeholder="e.g. Write in accessible language for interdisciplinary policymakers..."
                  className="w-full border border-gray-300 rounded-lg p-2 text-xs focus:ring-1 focus:ring-blue-500"
                />
              </div>

              <div>
                <label className="block font-semibold text-gray-700 mb-1">
                  Protected Domain Keywords & Variables (Preserved Exactly):
                </label>
                <input
                  type="text"
                  value={rewriteKeywords}
                  onChange={(e) => setRewriteKeywords(e.target.value)}
                  placeholder="Comma-separated: e.g. CNN, p < 0.05, 94.2%, heteroscedasticity"
                  className="w-full border border-gray-300 rounded-lg p-2 text-xs focus:ring-1 focus:ring-blue-500"
                />
                <p className="text-[11px] text-gray-400 mt-1">
                  All citations (e.g. `(Smith et al., 2021)`) are automatically locked and preserved.
                </p>
              </div>

              {rewriteResult && (
                <div className="space-y-2 border-t border-gray-100 pt-3">
                  <div className="flex items-center justify-between font-semibold text-gray-800">
                    <span>Rewritten Version ({countWords(rewriteResult)} words):</span>
                  </div>
                  <div className="p-3 bg-gray-50 border border-gray-200 rounded-xl text-xs text-gray-800 max-h-48 overflow-y-auto leading-relaxed">
                    {rewriteResult}
                  </div>
                </div>
              )}
            </div>

            <div className="p-4 border-t border-gray-100 bg-gray-50 flex items-center justify-between">
              <button
                onClick={() => setShowRewriteModal(false)}
                className="text-gray-600 hover:text-gray-800 font-medium text-xs px-3 py-1.5"
              >
                Cancel
              </button>

              <div className="flex items-center gap-2">
                <button
                  onClick={handleExecuteRewrite}
                  disabled={rewriting}
                  className="flex items-center gap-1.5 bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-xs px-4 py-2 rounded-lg font-semibold shadow-xs transition"
                >
                  {rewriting ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />}
                  <span>{rewriting ? 'Rewriting...' : 'Rewrite Section'}</span>
                </button>

                {rewriteResult && (
                  <button
                    onClick={handleApplyRewrite}
                    className="flex items-center gap-1 bg-emerald-600 hover:bg-emerald-500 text-white text-xs px-4 py-2 rounded-lg font-semibold shadow-xs transition"
                  >
                    <CheckCircle2 size={13} />
                    <span>Apply to Editor</span>
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ------------------------------------------------------------- */}
      {/* ACADEMIC HUMANIZER MODAL (WITH LIVE ZEROGPT DETECTOR CHECK)   */}
      {/* ------------------------------------------------------------- */}
      {showHumanizeModal && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl w-full max-w-3xl max-h-[92vh] shadow-2xl border border-gray-200 flex flex-col overflow-hidden">
            <div className="p-4 border-b border-gray-100 flex items-center justify-between bg-purple-50/50">
              <div className="flex items-center gap-2">
                <Wand2 size={16} className="text-purple-600" />
                <div>
                  <h3 className="font-bold text-gray-900 text-sm">Anti-AI Humanizer & ZeroGPT Shield</h3>
                  <p className="text-[11px] text-gray-500">
                    Eliminates AI hallmarks and tests against live ZeroGPT AI detector directly
                  </p>
                </div>
              </div>
              <button
                onClick={() => setShowHumanizeModal(false)}
                className="text-gray-400 hover:text-gray-600 p-1"
              >
                <X size={16} />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-4 text-xs">
              {/* 1. Engine Selection */}
              <div className="bg-purple-50/50 p-3.5 rounded-xl border border-purple-100 space-y-2">
                <label className="block font-bold text-gray-800 text-xs">
                  AI Humanizer Engine:
                </label>
                <select
                  value={humanizeProvider}
                  onChange={(e) => {
                    const nextId = e.target.value;
                    const meta = getHumanizerProviderMeta(nextId);
                    setHumanizeProvider(nextId);
                    setHumanizeModel(meta.models?.[0] || '');
                  }}
                  className="w-full bg-white border border-gray-300 rounded-lg p-2.5 text-xs font-semibold text-gray-800 focus:ring-1 focus:ring-purple-500 shadow-2xs"
                >
                  {HUMANIZER_PROVIDERS.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.label}
                    </option>
                  ))}
                </select>
                <p className="text-[11px] text-gray-500">
                  {getHumanizerProviderMeta(humanizeProvider).description}
                </p>

                {getHumanizerProviderMeta(humanizeProvider).supportsStealthControls && (
                  <div className="pt-1 space-y-2 border-t border-purple-200/70">
                    <div className="grid grid-cols-3 gap-1.5 pt-1">
                      {STEALTH_TIERS.map((t) => (
                        <button
                          key={t.id}
                          type="button"
                          title={t.hint}
                          onClick={() => {
                            setStealthTier(t.id);
                            if (humanizeLlmBackbone === 'auto') {
                              setHumanizeModel(`${humanizeProvider}-${t.id}`);
                            }
                          }}
                          className={`px-2 py-1.5 rounded-md text-[11px] font-bold border transition ${
                            stealthTier === t.id
                              ? 'bg-purple-600 text-white border-purple-600'
                              : 'bg-white text-gray-700 border-gray-300 hover:border-purple-400'
                          }`}
                        >
                          {t.label}
                        </button>
                      ))}
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[10px] font-semibold text-gray-600 mb-0.5">Readability</label>
                        <select
                          value={stealthReadability}
                          onChange={(e) => setStealthReadability(e.target.value)}
                          className="w-full bg-white border border-gray-300 rounded-lg p-1.5 text-[11px] text-gray-800"
                        >
                          {STEALTH_READABILITY_OPTIONS.map((r) => (
                            <option key={r} value={r}>{r}</option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-[10px] font-semibold text-gray-600 mb-0.5">Purpose</label>
                        <select
                          value={stealthPurpose}
                          onChange={(e) => setStealthPurpose(e.target.value)}
                          className="w-full bg-white border border-gray-300 rounded-lg p-1.5 text-[11px] text-gray-800"
                        >
                          {STEALTH_PURPOSE_OPTIONS.map((pOpt) => (
                            <option key={pOpt} value={pOpt}>{pOpt}</option>
                          ))}
                        </select>
                      </div>
                    </div>
                  </div>
                )}

                {getHumanizerProviderMeta(humanizeProvider).supportsWritingStyle && (
                  <div className="pt-1">
                    <label className="block text-[10.5px] font-semibold text-gray-600 mb-1">
                      Writing Style (Clever AI):
                    </label>
                    <select
                      value={cleverWritingStyle}
                      onChange={(e) => setCleverWritingStyle(e.target.value)}
                      className="w-full bg-white border border-gray-300 rounded-lg p-2 text-xs font-medium text-gray-800"
                    >
                      {CLEVER_WRITING_STYLES.map((st) => (
                        <option key={st.id} value={st.id}>
                          {st.label}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                {getHumanizerProviderMeta(humanizeProvider).supportsBackbone ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                    <div>
                      <label className="block text-[10.5px] font-semibold text-gray-600 mb-1">
                        Cloud LLM Backbone:
                      </label>
                      <select
                        value={humanizeLlmBackbone}
                        onChange={(e) => {
                          const bb = e.target.value;
                          setHumanizeLlmBackbone(bb);
                          if (bb !== 'auto') {
                            const bbMeta = LLM_PROVIDERS.find((p) => p.id === bb);
                            setHumanizeModel(bbMeta?.models?.[0] || '');
                          } else {
                            setHumanizeModel(getHumanizerProviderMeta(humanizeProvider).models?.[0] || '');
                          }
                        }}
                        className="w-full bg-white border border-gray-300 rounded-lg p-2 text-xs text-gray-800"
                      >
                        {CLOUD_BACKBONE_OPTIONS.map((opt) => (
                          <option key={opt.id} value={opt.id}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    <BackboneModelSelect
                      backbone={humanizeLlmBackbone}
                      model={humanizeModel}
                      onChange={setHumanizeModel}
                      label="Backbone Model:"
                    />
                  </div>
                ) : (
                  (getHumanizerProviderMeta(humanizeProvider).models?.length || 0) > 1 && (
                    <div className="pt-1">
                      <label className="block text-[10.5px] font-semibold text-gray-600 mb-1">
                        Model:
                      </label>
                      <select
                        value={humanizeModel}
                        onChange={(e) => setHumanizeModel(e.target.value)}
                        className="w-full bg-white border border-gray-300 rounded-lg p-2 text-xs font-mono text-gray-800"
                      >
                        {(getHumanizerProviderMeta(humanizeProvider).models || []).map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                      </select>
                    </div>
                  )
                )}
              </div>

              {/* 2. Protected Keywords & Citations Lock */}
              <div className="bg-gray-50 p-3.5 rounded-xl border border-gray-200 space-y-1.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5 text-xs font-bold text-gray-800">
                    <ShieldCheck size={15} className="text-emerald-600" />
                    <span>Keywords to Protect</span>
                  </div>
                  <span className="text-[10px] text-emerald-700 font-semibold bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200">
                    Citations Automatically Protected
                  </span>
                </div>
                <input
                  type="text"
                  value={humanizeKeywords}
                  onChange={(e) => setHumanizeKeywords(e.target.value)}
                  placeholder="Enter keywords to keep exact: e.g. neural network, ANOVA, p < 0.05, 94.2%"
                  className="w-full bg-white border border-gray-300 rounded-lg p-2.5 text-xs focus:ring-1 focus:ring-purple-500 shadow-2xs"
                />
                <p className="text-[11px] text-gray-400">
                  All in-text citations like (Smith et al., 2021) and figures are protected automatically. Separate custom keywords with commas.
                </p>
              </div>

              {/* 3. Option for Checking GPT */}
              <div className="bg-slate-50 p-3 rounded-xl border border-slate-200 space-y-2.5">
                <div className="flex items-center justify-between gap-3">
                  <label className="flex items-center gap-2 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={untilZero ? true : verifyZeroGpt}
                      disabled={untilZero}
                      onChange={(e) => setVerifyZeroGpt(e.target.checked)}
                      className="w-4 h-4 rounded text-purple-600 focus:ring-purple-500 border-gray-300"
                    />
                    <div>
                      <span className="text-xs font-bold text-gray-800 block">
                        Verify with ZeroGPT AI Detector
                      </span>
                      <span className="text-[11px] text-gray-500 block">
                        Runs text through live ZeroGPT detector to calculate AI % score
                      </span>
                    </div>
                  </label>

                  <button
                    type="button"
                    onClick={() => handleRunZeroGptCheck(humanizeResult?.humanized || humanizeResult?.humanizedText || editor?.getText())}
                    disabled={zgChecking}
                    className="flex items-center gap-1.5 bg-white border border-gray-300 hover:border-purple-300 text-gray-700 px-3 py-1.5 rounded-lg text-xs font-semibold shadow-2xs transition"
                  >
                    {zgChecking ? <Loader2 size={13} className="animate-spin text-purple-600" /> : <ScanEye size={13} className="text-purple-600" />}
                    <span>{zgReport ? 'Re-check ZeroGPT' : 'Check ZeroGPT Score'}</span>
                  </button>
                </div>

                <label className="flex items-center gap-2 cursor-pointer select-none bg-emerald-50/80 border border-emerald-200 rounded-lg px-2.5 py-2">
                  <input
                    type="checkbox"
                    checked={untilZero}
                    onChange={(e) => {
                      const checked = e.target.checked;
                      setUntilZero(checked);
                      if (checked) setVerifyZeroGpt(true);
                    }}
                    className="w-4 h-4 rounded text-emerald-600 focus:ring-emerald-500 border-gray-300"
                  />
                  <div>
                    <span className="text-xs font-bold text-emerald-950 block">
                      Do not stop until 0% AI is achieved
                    </span>
                    <span className="text-[10.5px] text-emerald-700 block">
                      Reiterates ZeroGPT passes up to 50 passes until 0% AI or manual Stop &amp; Keep Best
                    </span>
                  </div>
                </label>
              </div>

              {/* ZeroGPT Live Score Banner if available */}
              {zgReport && (() => {
                const zgScore =
                  typeof zgReport.ai_percentage === 'number'
                    ? zgReport.ai_percentage
                    : typeof zgReport.fake_percentage === 'number'
                    ? zgReport.fake_percentage
                    : (parseFloat(zgReport.ai_percentage || zgReport.fake_percentage) || 0);
                return (
                  <div
                    className={`p-3 rounded-xl border flex items-center justify-between gap-3 text-xs ${
                      zgScore < 25
                        ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                        : zgScore < 65
                        ? 'bg-amber-50 border-amber-200 text-amber-900'
                        : 'bg-red-50 border-red-200 text-red-900'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <ScanEye size={17} className="shrink-0" />
                      <div>
                        <div className="font-bold">
                          ZeroGPT Score: {zgScore}% AI Probability
                          <span className="font-normal ml-1">({zgReport.feedback || (zgScore < 25 ? 'Human Written' : 'AI Flagged')})</span>
                        </div>
                        <div className="text-[11px] opacity-80">
                          {zgReport.text_words || 0} total words · {zgReport.ai_words || 0} words flagged
                        </div>
                      </div>
                    </div>

                    <button
                      onClick={() => handleRunZeroGptCheck(humanizeResult?.humanized || humanizeResult?.humanizedText || editor?.getText())}
                      disabled={zgChecking}
                      className="flex items-center gap-1 text-[11px] font-semibold underline px-2 py-1 rounded hover:bg-black/5"
                    >
                      {zgChecking ? <Loader2 size={11} className="animate-spin" /> : <RefreshCw size={11} />}
                      Re-check ZeroGPT
                    </button>
                  </div>
                );
              })()}

              {/* Stealth Local CPU Surrogate Summary if returned */}
              {humanizeResult?.surrogateMetrics?.after && (
                <div className="bg-slate-900 text-white rounded-xl p-3 border border-slate-800 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-emerald-300">
                      Local CPU Surrogate Ensemble Audit
                    </span>
                    <span className="font-mono text-[11px] px-2 py-0.5 rounded-full bg-emerald-950 text-emerald-300 border border-emerald-700">
                      Risk: {humanizeResult.surrogateMetrics.after.stealth_risk_percent}% AI
                      {humanizeResult.surrogateMetrics.risk_reduction_points > 0
                        ? ` (-${humanizeResult.surrogateMetrics.risk_reduction_points} pts)`
                        : ''}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[10.5px] text-slate-300">
                    <div>Fakespot: <strong className="text-white">{humanizeResult.surrogateMetrics.after.classifiers?.fakespot ?? 'N/A'}%</strong></div>
                    <div>RAID TMR: <strong className="text-white">{humanizeResult.surrogateMetrics.after.classifiers?.tmr ?? 'N/A'}%</strong></div>
                    <div>Fast-DetectGPT: <strong className="text-white">{humanizeResult.surrogateMetrics.after.fast_detect_ai_percent ?? 'N/A'}%</strong></div>
                    <div>Meaning Sim: <strong className="text-emerald-300">{humanizeResult.surrogateMetrics.after.semantic_similarity !== null ? `${Math.round(humanizeResult.surrogateMetrics.after.semantic_similarity * 100)}%` : '—'}</strong></div>
                  </div>
                </div>
              )}

              {/* Kiwix Mathematical Signals & Detector Metrics */}
              {humanizeResult?.detectorMetrics && (
                <div className="bg-slate-900 text-white rounded-xl p-3.5 border border-slate-800 space-y-2 text-xs">
                  <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                    <span className="font-bold text-xs text-indigo-300 flex items-center gap-1.5">
                      <Sparkles size={13} className="text-indigo-400" />
                      The Kiwix Engine · Mathematical Signal Neutralization
                    </span>
                    <span className="text-[10px] bg-emerald-950 text-emerald-400 border border-emerald-800 px-2 py-0.5 rounded-full font-semibold">
                      Bypasser Risk: {humanizeResult.detectorMetrics?.anti_bypasser_compliance || 'Passed'}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] pt-1">
                    <div className="bg-slate-800/80 p-2 rounded-lg">
                      <span className="text-slate-400 text-[10px] block">Binoculars Ratio</span>
                      <strong className="text-emerald-300 font-mono text-xs">
                        {humanizeResult.detectorMetrics?.binoculars_ratio ?? 'N/A'}
                      </strong>
                      <span className="text-[9px] text-slate-500 block">&ge; 0.8536 Human</span>
                    </div>
                    <div className="bg-slate-800/80 p-2 rounded-lg">
                      <span className="text-slate-400 text-[10px] block">DetectGPT Curvature</span>
                      <strong className="text-emerald-300 font-mono text-xs">
                        {humanizeResult.detectorMetrics?.detectgpt_curvature ?? 'N/A'}
                      </strong>
                      <span className="text-[9px] text-slate-500 block">&le; 2.0 Human</span>
                    </div>
                    <div className="bg-slate-800/80 p-2 rounded-lg">
                      <span className="text-slate-400 text-[10px] block">Bigram Novelty</span>
                      <strong className="text-indigo-300 font-mono text-xs">
                        {humanizeResult.detectorMetrics?.bigram_novelty_percent ?? '0'}%
                      </strong>
                      <span className="text-[9px] text-slate-500 block">Watermark Erased</span>
                    </div>
                    <div className="bg-slate-800/80 p-2 rounded-lg">
                      <span className="text-slate-400 text-[10px] block">Total Variation &Delta;</span>
                      <strong className="text-indigo-300 font-mono text-xs">
                        {humanizeResult.detectorMetrics?.total_variation_reduction ?? '0'}%
                      </strong>
                      <span className="text-[9px] text-slate-500 block">TV(M*, H) Compressed</span>
                    </div>
                  </div>
                  {humanizeResult.rlhfPurgedCount > 0 && (
                    <p className="text-[10.5px] text-slate-400">
                      Purged <strong>{humanizeResult.rlhfPurgedCount}</strong> post-2022 RLHF alignment markers (Kobak et al., 2025) and collapsed vague fillers.
                    </p>
                  )}
                </div>
              )}

              {/* Structural Pass Breakdown (Phase 1) */}
              {humanizeResult?.structuralBreakdown && (
                <div className="bg-slate-900 text-white rounded-xl p-3 border border-slate-800 space-y-2 text-xs">
                  <div className="flex items-center justify-between border-b border-slate-800 pb-1.5">
                    <span className="font-bold text-xs text-indigo-300">
                      Academic Structural Revision (Turnitin & GPTZero Hardened)
                    </span>
                    <span className="text-[10px] bg-indigo-950 text-indigo-300 border border-indigo-700 px-2 py-0.5 rounded-full font-semibold">
                      Zero Typo Attacks
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5 text-[11px] pt-0.5">
                    <span className="bg-emerald-950 text-emerald-300 border border-emerald-800 px-2.5 py-1 rounded-lg">
                      {humanizeResult.structuralBreakdown?.nominalizations_unpacked || 0} Nominalizations Unpacked
                    </span>
                    <span className="bg-indigo-950 text-indigo-300 border border-indigo-800 px-2.5 py-1 rounded-lg">
                      {humanizeResult.structuralBreakdown?.clause_inversions || 0} Clause Inversions
                    </span>
                    <span className="bg-purple-950 text-purple-300 border border-purple-800 px-2.5 py-1 rounded-lg">
                      {humanizeResult.structuralBreakdown?.mini_conclusions_pruned || 0} Mini-Conclusions Pruned
                    </span>
                    <span className="bg-amber-950 text-amber-300 border border-amber-800 px-2.5 py-1 rounded-lg">
                      {humanizeResult.structuralBreakdown?.triplets_dismantled || 0} Triplets Dismantled
                    </span>
                  </div>
                </div>
              )}

              {/* Writing Quality Review Summary if returned */}
              {humanizeResult?.qualityReview && (
                <div className="bg-indigo-50/50 border border-indigo-100 rounded-xl p-3">
                  <div className="flex items-center justify-between mb-2">
                    <span className="font-bold text-xs text-indigo-900">
                      Writing Quality Score: {humanizeResult.qualityReview.overall_score}/100
                    </span>
                    <span className="text-[10.5px] text-indigo-700">
                      Cadence: {humanizeResult.qualityReview.dimensions?.cadence_authenticity?.score || 85} | Burstiness: {humanizeResult.qualityReview.dimensions?.burstiness?.score || 80}
                    </span>
                  </div>
                  {humanizeResult.qualityReview.recommendations?.length > 0 && (
                    <p className="text-[11px] text-indigo-800 italic">
                      Tip: {humanizeResult.qualityReview.recommendations[0]}
                    </p>
                  )}
                </div>
              )}

              {/* Result Comparison */}
              {humanizeResult && (
                <div className="border border-purple-200 rounded-xl overflow-hidden bg-white shadow-xs">
                  <div className="bg-purple-50 px-3 py-2 border-b border-purple-200 flex items-center justify-between text-[11px] font-semibold text-purple-900">
                    <span className="flex items-center gap-1">
                      <Sparkle size={12} className="text-purple-600" />
                      Humanized Text ({humanizeResult.humanized_word_count || countWords(humanizeResult.humanized)} words vs {humanizeResult.original_word_count || countWords(editor?.getText())} original)
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setShowHumanizedPreviewModal(true)}
                        className="text-xs bg-indigo-600 hover:bg-indigo-700 text-white font-bold px-2.5 py-0.5 rounded shadow-2xs transition"
                      >
                        Open Side-by-Side Diff
                      </button>
                      <span className="text-purple-700 bg-purple-100/60 px-2 py-0.5 rounded font-mono text-[10px]">
                        Engine: {humanizeResult.provider || humanizeProvider}
                      </span>
                      {humanizeResult.preserved_citations?.length > 0 && (
                        <span className="text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                          ✓ {humanizeResult.preserved_citations.length} Citations Locked
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="p-4 text-xs text-gray-800 max-h-56 overflow-y-auto leading-relaxed space-y-3 whitespace-pre-wrap">
                    {humanizeResult.humanized || humanizeResult.humanizedText}
                  </div>
                </div>
              )}

              {humanizeVersions.length > 0 && (
                <VersionSelectorPanel
                  versions={humanizeVersions}
                  selectedIndex={selectedHumanizeVerIdx}
                  onSelectVersion={(ver, idx) => {
                    setSelectedHumanizeVerIdx(idx);
                    if (ver?.text) {
                      setHumanizeResult((prev) => prev ? { ...prev, humanized: ver.text, humanizedText: ver.text } : prev);
                      setPreviewModalData((prev) => ({
                        ...prev,
                        humanizedText: ver.text,
                        initialZeroGptReport: ver.zerogpt || prev.initialZeroGptReport,
                      }));
                    }
                    if (ver?.zerogpt) setZgReport(ver.zerogpt);
                  }}
                  onVersionsUpdated={(next) => {
                    setHumanizeVersions(next);
                    setPreviewModalData((prev) => ({ ...prev, versions: next }));
                  }}
                  compact
                />
              )}

              {humanizeResult && (
                <UndetectableWidget
                  textToCopy={humanizeResult.humanized || humanizeResult.humanizedText || ''}
                />
              )}

              {/* Writing Style selector inside modal already drives Clever AI cleanly on Execute */}
            </div>

            {humanizing && (
              <div className="px-5 py-3 border-t border-indigo-100 bg-white">
                <HumanizeProgressBar
                  active={humanizing}
                  progress={humanizeProgress}
                  verifyZeroGpt={untilZero ? true : verifyZeroGpt}
                  onCancel={(jid) => cancelHumanizeJob(jid).catch(() => {})}
                />
              </div>
            )}

            <div className="p-4 border-t border-gray-100 bg-gray-50 flex items-center justify-between">
              <button
                onClick={() => setShowHumanizeModal(false)}
                className="text-gray-600 hover:text-gray-800 font-medium text-xs px-3 py-1.5"
              >
                Cancel
              </button>

              <div className="flex items-center gap-2">
                <button
                  onClick={() => handleRunZeroGptCheck(humanizeResult?.humanized || editorToMarkdownText(editor))}
                  disabled={zgChecking || !currentSectionWords}
                  className="flex items-center gap-1.5 bg-gray-100 hover:bg-gray-200 text-gray-700 text-xs px-3 py-2 rounded-lg font-medium transition"
                  title="Test current text against ZeroGPT"
                >
                  {zgChecking ? <Loader2 size={12} className="animate-spin" /> : <ScanEye size={12} />}
                  Check ZeroGPT
                </button>

                <button
                  onClick={handleExecuteHumanize}
                  disabled={humanizing}
                  className="flex items-center gap-1.5 bg-purple-600 hover:bg-purple-500 disabled:opacity-60 text-white text-xs px-4 py-2 rounded-lg font-semibold shadow-xs transition"
                >
                  {humanizing ? <Loader2 size={13} className="animate-spin" /> : <Wand2 size={13} />}
                  <span>{humanizing ? 'Humanizing...' : 'Humanize Text'}</span>
                </button>

                {humanizeResult && (
                  <button
                    onClick={handleApplyHumanize}
                    className="flex items-center gap-1 bg-emerald-600 hover:bg-emerald-500 text-white text-xs px-4 py-2 rounded-lg font-semibold shadow-xs transition"
                  >
                    <CheckCircle2 size={13} />
                    <span>Apply Humanized Text</span>
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ------------------------------------------------------------- */}
      {/* GRAMMAR CHECKER & AUTO-CORRECTION MODAL                       */}
      {/* ------------------------------------------------------------- */}
      <GrammarCheckModal
        isOpen={showGrammarModal}
        onClose={() => setShowGrammarModal(false)}
        originalText={editorToMarkdownText(editor) || ''}
        grammarReport={grammarReport}
        onApplyCorrection={handleApplyGrammarCorrection}
      />

      {/* Clever AI On-Demand Humanize Modal (prefilled on click, style toggle, progress bar, ZeroGPT check) */}
      <CleverHumanizeModal
        isOpen={showCleverModal}
        onClose={() => setShowCleverModal(false)}
        initialText={editor ? editorToMarkdownText(editor) : ''}
        sectionName={section?.name || 'Section'}
        provider={provider}
        model={model}
        onApply={(humanizedText, originalSnapshot) => {
          setPreHumanizeSnapshot(originalSnapshot || editorToMarkdownText(editor));
          const html = textToEditorHtml(humanizedText);
          editor?.commands.setContent(html);
          onContentChange?.(html);
          if (projectId && (humanizedText.includes('(') || humanizedText.includes('['))) {
            syncInternalReferences(projectId, humanizedText).catch(() => {});
          }
          setShowCleverModal(false);
          setGenerationStats({
            action: 'Applied Clever AI humanized text',
            generatedWords: countWords(humanizedText),
            sectionTotal: countWords(humanizedText),
            targetLimit: targetLimit,
            timestamp: new Date().toLocaleTimeString(),
          });
        }}
      />

      {/* ------------------------------------------------------------- */}
      {/* HUMANIZED PREVIEW & SIDE-BY-SIDE DIFF MODAL                   */}
      {/* ------------------------------------------------------------- */}
      <ErrorBoundary title="Humanized Preview Modal Error" onReset={() => setShowHumanizedPreviewModal(false)}>
        <HumanizedPreviewModal
          isOpen={showHumanizedPreviewModal}
          onClose={() => setShowHumanizedPreviewModal(false)}
          title={previewModalData.title}
          originalText={previewModalData.originalText}
          humanizedText={previewModalData.humanizedText}
          initialZeroGptReport={previewModalData.initialZeroGptReport}
          versions={previewModalData.versions || humanizeVersions}
          recommendedVersionIndex={previewModalData.recommendedVersionIndex ?? recommendedHumanizeVerIdx}
          onSelectVersionText={(txt, ver, idx) => {
            if (typeof idx === 'number') setSelectedHumanizeVerIdx(idx);
            if (humanizeResult) {
              setHumanizeResult((prev) => prev ? { ...prev, humanized: txt, humanizedText: txt } : prev);
            }
            if (ver?.zerogpt) setZgReport(ver.zerogpt);
          }}
          onApply={previewModalData.onApply}
        />
      </ErrorBoundary>
    </div>
  );
}
