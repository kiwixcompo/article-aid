import React, { useState } from 'react';
import {
  AlertTriangle,
  BookCheck,
  BookMarked,
  CheckCircle2,
  Loader2,
  ShieldCheck,
  Sparkles,
  Table2,
  Wand2,
  X,
} from 'lucide-react';
import { cleanProjectArticle, applyCleanedArticle } from '../api/projects';
import { cancelHumanizeJob } from '../api/humanize';
import {
  CLOUD_BACKBONE_OPTIONS,
  HUMANIZER_PROVIDERS,
  STEALTH_TIERS,
} from '../data/providers';
import { textToEditorHtml } from '../utils/tableFormat';
import HumanizeProgressBar from './HumanizeProgressBar';
import UndetectableWidget from './UndetectableWidget';

export default function ArticleCleanerModal({
  isOpen,
  onClose,
  project,
  sections = [],
  references = [],
  onApplied,
}) {
  const [engine, setEngine] = useState('kiwix');
  const [stealthTier, setStealthTier] = useState('stealth');
  const [llmProvider, setLlmProvider] = useState('auto');
  const [customKeywords, setCustomKeywords] = useState('');
  const [maxIterations, setMaxIterations] = useState(10);
  const [targetAiPercent, setTargetAiPercent] = useState(0);
  const [untilZero, setUntilZero] = useState(false);

  const [cleaning, setCleaning] = useState(false);
  const [progress, setProgress] = useState(null);
  const [errorMsg, setErrorMsg] = useState('');
  const [result, setResult] = useState(null);
  const [previewIdx, setPreviewIdx] = useState(0);
  const [applying, setApplying] = useState(false);

  if (!isOpen) return null;

  const nonEmptyCount = sections.filter((s) => (s.content || '').trim().length > 0).length;

  const handleStartCleaning = async () => {
    if (!project?.id) return;
    setCleaning(true);
    setProgress(null);
    setErrorMsg('');
    setResult(null);
    setPreviewIdx(0);
    try {
      const kwList = customKeywords
        .split(',')
        .map((k) => k.trim())
        .filter(Boolean);
      const iters = Math.max(0, Math.min(15, parseInt(maxIterations, 10) || 10));
      const target = Math.max(0, Math.min(100, parseFloat(targetAiPercent) || 0));
      const res = await cleanProjectArticle(
        project.id,
        {
          engine,
          stealth_tier: stealthTier,
          llm_provider: llmProvider,
          custom_keywords: kwList.length ? kwList : null,
          max_iterations_per_section: untilZero ? 15 : iters,
          target_ai_percent: untilZero ? 0 : target,
          until_zero: Boolean(untilZero),
        },
        setProgress
      );
      setResult(res.data || null);
    } catch (err) {
      setErrorMsg(err?.response?.data?.detail || err.message || 'Article cleaning failed.');
    } finally {
      setCleaning(false);
    }
  };

  const handleApplyAll = async () => {
    if (!project?.id || !result?.cleaned_sections) return;
    setApplying(true);
    setErrorMsg('');
    try {
      const payloadSections = result.cleaned_sections.map((sec) => {
        const rawTxt = sec.cleaned_text || '';
        const isRef = (sec.name || '').trim().toLowerCase() === 'references';
        const htmlContent = isRef
          ? rawTxt
              .split(/\n{2,}/)
              .filter(Boolean)
              .map((p) => `<p>${p}</p>`)
              .join('')
          : textToEditorHtml(rawTxt);
        return { id: sec.id, content: htmlContent };
      });
      await applyCleanedArticle(project.id, {
        sections: payloadSections,
        newlyAddedReferences: result.reference_audit?.newly_added_references || [],
      });
      await onApplied?.();
      onClose();
    } catch (err) {
      setErrorMsg('Failed to apply cleaned manuscript: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setApplying(false);
    }
  };

  const cleanedList = result?.cleaned_sections || [];
  const activePreviewSec = cleanedList[previewIdx] || null;
  const finalAi = result?.finalAiPercent;

  return (
    <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-3 md:p-6">
      <div className="bg-white rounded-2xl w-full max-w-5xl max-h-[92vh] shadow-2xl border border-slate-200 flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-4 sm:px-6 py-3.5 sm:py-4 bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 text-white flex items-start sm:items-center justify-between gap-3">
          <div className="flex items-start sm:items-center gap-3 min-w-0">
            <div className="w-9 h-9 sm:w-10 sm:h-10 rounded-xl bg-emerald-500/20 border border-emerald-400/40 flex items-center justify-center text-emerald-300 shrink-0">
              <Sparkles size={19} />
            </div>
            <div className="min-w-0">
              <h2 className="font-editorial text-base sm:text-lg font-bold flex flex-wrap items-center gap-2 leading-snug">
                <span>Article Cleaner &amp; Publication Polish</span>
                <span className="text-[10px] font-sans font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-indigo-500/30 border border-indigo-400/40 text-indigo-200">
                  4-Stage Verification
                </span>
              </h2>
              <p className="text-xs text-slate-300 mt-0.5">
                Audits citations &amp; references · Repairs formatting, figures &amp; tables · Drives flagged sections to 0% AI · Polishes grammar
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            disabled={applying}
            className="text-slate-300 hover:text-white p-1.5 rounded-lg hover:bg-white/10 transition shrink-0"
          >
            <X size={18} />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-3.5 sm:p-5 space-y-5 bg-slate-50/60">
          {/* Cleaner Configuration */}
          <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-2xs space-y-3">
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
              <div>
                <label className="block text-[11px] font-bold text-slate-700 mb-1">Humanizer Engine</label>
                <select
                  value={engine}
                  onChange={(e) => setEngine(e.target.value)}
                  disabled={cleaning}
                  className="w-full text-xs border border-slate-300 rounded-lg p-2 bg-white font-medium"
                >
                  {HUMANIZER_PROVIDERS.filter((p) => p.id === 'kiwix' || p.id === 'stealth').map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.label.split(' (')[0]}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-bold text-slate-700 mb-1">Aggressiveness Tier</label>
                <select
                  value={stealthTier}
                  onChange={(e) => setStealthTier(e.target.value)}
                  disabled={cleaning}
                  className="w-full text-xs border border-slate-300 rounded-lg p-2 bg-white font-medium"
                >
                  {STEALTH_TIERS.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-bold text-slate-700 mb-1">LLM Backbone</label>
                <select
                  value={llmProvider}
                  onChange={(e) => setLlmProvider(e.target.value)}
                  disabled={cleaning}
                  className="w-full text-xs border border-slate-300 rounded-lg p-2 bg-white font-medium"
                >
                  {CLOUD_BACKBONE_OPTIONS.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div>
                  <label className="block text-[11px] font-bold text-slate-700 mb-1">Max Passes</label>
                  <input
                    type="number"
                    min={0}
                    max={15}
                    value={maxIterations}
                    onChange={(e) => setMaxIterations(e.target.value)}
                    disabled={cleaning}
                    className="w-full text-xs border border-slate-300 rounded-lg p-2 bg-white"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-bold text-slate-700 mb-1">Target AI %</label>
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={untilZero ? 0 : targetAiPercent}
                    onChange={(e) => setTargetAiPercent(e.target.value)}
                    disabled={cleaning || untilZero}
                    className="w-full text-xs border border-slate-300 rounded-lg p-2 bg-white disabled:bg-slate-100"
                  />
                </div>
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer select-none bg-emerald-50/70 border border-emerald-200 rounded-lg px-3 py-2">
              <input
                type="checkbox"
                checked={untilZero}
                onChange={(e) => setUntilZero(e.target.checked)}
                disabled={cleaning}
                className="w-4 h-4 rounded text-emerald-600 focus:ring-emerald-500 border-slate-300"
              />
              <div>
                <span className="font-bold text-emerald-950 block">Do not stop until 0% AI is achieved (per section)</span>
                <span className="text-[11px] text-emerald-700 block">
                  Reiterates ZeroGPT sentence surgery up to 50 passes per section until 0% AI or manual cancellation.
                </span>
              </div>
            </label>

            <div className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-center">
              <input
                type="text"
                value={customKeywords}
                onChange={(e) => setCustomKeywords(e.target.value)}
                disabled={cleaning}
                placeholder="Extra protected terms (citations, numbers, and tables are protected automatically)..."
                className="flex-1 text-xs border border-slate-300 rounded-lg p-2 bg-white"
              />
              <button
                type="button"
                onClick={handleStartCleaning}
                disabled={cleaning || nonEmptyCount === 0}
                className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-500 hover:to-purple-500 disabled:opacity-50 text-white text-xs font-bold shadow-sm transition shrink-0"
              >
                {cleaning ? <Loader2 size={14} className="animate-spin" /> : <Wand2 size={14} />}
                <span>{cleaning ? 'Cleaning Full Article...' : `Run Full Article Cleaner (${nonEmptyCount} Sections)`}</span>
              </button>
            </div>
          </div>

          {/* Engaging Live Progress Bar */}
          {cleaning && (
            <HumanizeProgressBar
              active={cleaning}
              progress={progress}
              verifyZeroGpt={true}
              onCancel={(jid) => cancelHumanizeJob(jid).catch(() => {})}
            />
          )}

          {errorMsg && (
            <div className="bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl p-3.5 flex items-center gap-2">
              <AlertTriangle size={15} className="shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* Post-Clean Audit Dashboard */}
          {result && (
            <div className="space-y-4">
              {/* Top Publish-Ready Banner */}
              <div
                className={`p-4 rounded-xl border flex flex-wrap items-center justify-between gap-3 ${
                  result.publish_ready
                    ? 'bg-emerald-50 border-emerald-300 text-emerald-950'
                    : 'bg-amber-50 border-amber-300 text-amber-950'
                }`}
              >
                <div className="flex items-center gap-2.5">
                  <ShieldCheck
                    size={22}
                    className={result.publish_ready ? 'text-emerald-600' : 'text-amber-600'}
                  />
                  <div>
                    <div className="text-sm font-bold">
                      {result.publish_ready
                        ? 'Article Cleaned & Ready for Publication'
                        : 'Cleaning Complete — Review Remaining Sections'}
                    </div>
                    <div className="text-xs opacity-85">
                      Completed in {result.processingTime}s · Quality Score {result.quality_review?.overall_score ?? '—'}/100 · Grammar {result.grammar_audit?.average_score ?? 100}/100
                    </div>
                  </div>
                </div>
                <span
                  className={`px-3 py-1 rounded-full text-xs font-black border ${
                    finalAi === 0
                      ? 'bg-emerald-600 text-white border-emerald-700'
                      : finalAi !== null && finalAi !== undefined && finalAi <= 15
                      ? 'bg-amber-100 text-amber-900 border-amber-300'
                      : 'bg-white text-slate-800 border-slate-300'
                  }`}
                >
                  Final ZeroGPT: {finalAi !== null && finalAi !== undefined ? `${finalAi}% AI` : 'Unverified'}
                </span>
              </div>

              {/* 4 Pillar Metrics */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                <div className="bg-white border border-slate-200 rounded-xl p-3 space-y-1">
                  <div className="flex items-center gap-1.5 font-bold text-slate-800">
                    <BookMarked size={14} className="text-indigo-600" />
                    <span>References &amp; Citations</span>
                  </div>
                  <div className="text-slate-600">
                    Matched: <strong>{result.reference_audit?.matched_count ?? 0}</strong> / {result.reference_audit?.total_inline_citations ?? 0}
                  </div>
                  <div className="text-emerald-700 font-semibold">
                    Recovered Missing: {result.reference_audit?.recovered_count ?? 0} · Grounding {result.reference_audit?.grounding_score ?? 100}%
                  </div>
                </div>

                <div className="bg-white border border-slate-200 rounded-xl p-3 space-y-1">
                  <div className="flex items-center gap-1.5 font-bold text-slate-800">
                    <Table2 size={14} className="text-purple-600" />
                    <span>Tables &amp; Figures</span>
                  </div>
                  <div className="text-slate-600">
                    Tables checked: <strong>{result.formatting_audit?.tables_repaired ?? 0}</strong>
                  </div>
                  <div className="text-slate-600">
                    Figures isolated: <strong>{result.formatting_audit?.figures_repaired ?? 0}</strong>
                  </div>
                </div>

                <div className="bg-white border border-slate-200 rounded-xl p-3 space-y-1">
                  <div className="flex items-center gap-1.5 font-bold text-slate-800">
                    <BookCheck size={14} className="text-emerald-600" />
                    <span>Grammar &amp; Polish</span>
                  </div>
                  <div className="text-slate-600">
                    Score: <strong>{result.grammar_audit?.average_score ?? 100}/100</strong>
                  </div>
                  <div className="text-slate-600">
                    Auto-fixed: <strong>{result.grammar_audit?.fixed_count ?? 0}</strong> · Left: {result.grammar_audit?.remaining_issues ?? 0}
                  </div>
                </div>

                <div className="bg-white border border-slate-200 rounded-xl p-3 space-y-1">
                  <div className="flex items-center gap-1.5 font-bold text-slate-800">
                    <Sparkles size={14} className="text-amber-600" />
                    <span>AI Humanization</span>
                  </div>
                  <div className="text-slate-600">
                    Sections rewritten: <strong>{(result.section_ai_reports || []).filter((r) => r.rewritten).length}</strong> / {(result.section_ai_reports || []).length}
                  </div>
                  <div className="text-slate-600">
                    Style Quality: <strong>{result.quality_review?.overall_score ?? '—'}/100</strong>
                  </div>
                </div>
              </div>

              {/* Undetectable AI Multi-Detector Widget */}
              <UndetectableWidget
                textToCopy={activePreviewSec?.cleaned_text || ''}
                subtitle="Paste any cleaned section below to check Grammarly, QuillBot, GPTZero, CopyLeaks, ZeroGPT & Originality"
              />

              {/* Per-section Before -> After AI table */}
              {Array.isArray(result.section_ai_reports) && result.section_ai_reports.length > 0 && (
                <div className="bg-white border border-slate-200 rounded-xl overflow-hidden text-xs">
                  <div className="px-4 py-2.5 bg-slate-100 border-b border-slate-200 font-bold text-slate-800">
                    Per-Section AI Detection Before &amp; After
                  </div>
                  <div className="divide-y divide-slate-100">
                    {result.section_ai_reports.map((sr) => (
                      <div key={sr.section_name} className="px-4 py-2 flex items-center justify-between gap-2">
                        <span className="font-semibold text-slate-800">{sr.section_name}</span>
                        <div className="flex items-center gap-3 font-mono text-[11px]">
                          <span className="text-slate-500">
                            Before: {sr.before_ai_percent !== null && sr.before_ai_percent !== undefined ? `${sr.before_ai_percent}%` : 'Unverified'}
                          </span>
                          <span className="text-slate-400">→</span>
                          <span
                            className={`font-bold px-2 py-0.5 rounded-full ${
                              sr.after_ai_percent === 0
                                ? 'bg-emerald-100 text-emerald-800'
                                : sr.after_ai_percent !== null && sr.after_ai_percent <= 15
                                ? 'bg-amber-100 text-amber-800'
                                : 'bg-slate-100 text-slate-700'
                            }`}
                          >
                            After: {sr.after_ai_percent !== null && sr.after_ai_percent !== undefined ? `${sr.after_ai_percent}%` : 'Unverified'}
                          </span>
                          <span className="text-slate-400">({sr.passes_used || 0} passes)</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Cleaned Sections Preview */}
              {cleanedList.length > 0 && (
                <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
                  <div className="px-3 py-2 bg-slate-100 border-b border-slate-200 flex items-center gap-1.5 overflow-x-auto">
                    {cleanedList.map((s, idx) => (
                      <button
                        key={s.id || idx}
                        type="button"
                        onClick={() => setPreviewIdx(idx)}
                        className={`px-2.5 py-1 rounded-md text-[11px] font-semibold whitespace-nowrap transition ${
                          previewIdx === idx
                            ? 'bg-indigo-600 text-white shadow-2xs'
                            : 'bg-white text-slate-700 border border-slate-200 hover:bg-slate-50'
                        }`}
                      >
                        {s.name}
                      </button>
                    ))}
                  </div>
                  {activePreviewSec && (
                    <div className="p-4 max-h-60 overflow-y-auto text-xs text-slate-800 leading-relaxed whitespace-pre-wrap">
                      {activePreviewSec.cleaned_text || <span className="text-slate-400 italic">Empty section</span>}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-200 bg-white flex items-center justify-between">
          <button
            type="button"
            onClick={onClose}
            disabled={applying}
            className="text-xs font-semibold text-slate-600 hover:text-slate-900 px-3 py-1.5"
          >
            Close
          </button>

          {result?.cleaned_sections && (
            <button
              type="button"
              onClick={handleApplyAll}
              disabled={applying}
              className="inline-flex items-center gap-2 px-5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-bold shadow-sm transition"
            >
              {applying ? <Loader2 size={14} className="animate-spin" /> : <CheckCircle2 size={14} />}
              <span>{applying ? 'Applying Cleaned Manuscript...' : 'Apply Cleaned Article & References to Project'}</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
