import React, { useEffect, useState } from 'react';
import {
  Wand2,
  X,
  ScanEye,
  CheckCircle2,
  Loader2,
  Copy,
  Check,
  ShieldCheck,
  Sparkles,
  ExternalLink,
} from 'lucide-react';
import { humanizeCleverDual, checkZeroGPT, cancelHumanizeJob } from '../api/humanize';
import HumanizeProgressBar from './HumanizeProgressBar';
import { CLEVER_WRITING_STYLES } from '../data/providers';

const WIDGET_ID = 'ef45e3e930b2430597734e7fe1cf2ebf';
const WIDGET_SCRIPT_SRC = 'https://widgets.cleverhumanizer.ai/widget.js';

function computeWordDiff(origText, newText) {
  const a = String(origText || '').trim().split(/\s+/).filter(Boolean);
  const b = String(newText || '').trim().split(/\s+/).filter(Boolean);
  if (a.length === 0 && b.length === 0) {
    return { segments: [], added: 0, removed: 0, pct: 0 };
  }
  // Guard O(N*M) LCS on huge passages by switching to sentence-level tokens
  const useWords = a.length * b.length <= 400000;
  const tokA = useWords ? a : String(origText || '').split(/(?<=[.!?])\s+/).filter(Boolean);
  const tokB = useWords ? b : String(newText || '').split(/(?<=[.!?])\s+/).filter(Boolean);

  const m = tokA.length;
  const n = tokB.length;
  const dp = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  for (let i = m - 1; i >= 0; i -= 1) {
    for (let j = n - 1; j >= 0; j -= 1) {
      dp[i][j] = tokA[i] === tokB[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }

  const segments = [];
  let i = 0;
  let j = 0;
  let added = 0;
  let removed = 0;
  let same = 0;

  const pushSeg = (type, token) => {
    if (segments.length > 0 && segments[segments.length - 1].type === type) {
      segments[segments.length - 1].text += ` ${token}`;
    } else {
      segments.push({ type, text: token });
    }
  };

  while (i < m && j < n) {
    if (tokA[i] === tokB[j]) {
      pushSeg('same', tokA[i]);
      same += 1;
      i += 1;
      j += 1;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      pushSeg('del', tokA[i]);
      removed += 1;
      i += 1;
    } else {
      pushSeg('add', tokB[j]);
      added += 1;
      j += 1;
    }
  }
  while (i < m) {
    pushSeg('del', tokA[i]);
    removed += 1;
    i += 1;
  }
  while (j < n) {
    pushSeg('add', tokB[j]);
    added += 1;
    j += 1;
  }

  const total = Math.max(1, same + removed);
  const pct = Math.min(100, Math.round(((removed + added) / (total + added)) * 100));
  return { segments, added, removed, pct };
}

/**
 * Clever AI-Style Dual-Version Humanizer Modal.
 * Matches Clever AI's website workflow:
 * - Prefilled Original Text on left with word count & Remove text / Clear
 * - WRITING STYLE toggle: Normal | Clear & Structured
 * - Live animated progress bar while analyzing & restructuring
 * - Produces 2 ZeroGPT-scored humanized versions and highlights the best one as "Best Pick"
 * - Direct "Check with ZeroGPT" and "Apply Humanized Content" buttons
 */
export default function CleverHumanizeModal({
  isOpen,
  onClose,
  initialText = '',
  sectionName = 'Section',
  provider = 'auto',
  model = null,
  customKeywords = [],
  onApply,
}) {
  const [sourceText, setSourceText] = useState(initialText);
  const [writingStyle, setWritingStyle] = useState('normal');
  const [humanizing, setHumanizing] = useState(false);
  const [jobProgress, setJobProgress] = useState(null);
  const [versions, setVersions] = useState([]);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [error, setError] = useState('');
  const [zgChecking, setZgChecking] = useState(false);
  const [copiedOut, setCopiedOut] = useState(false);
  const [showExternalEmbed, setShowExternalEmbed] = useState(false);

  useEffect(() => {
    if (isOpen) {
      setSourceText(initialText || '');
      setVersions([]);
      setSelectedIdx(0);
      setError('');
      setJobProgress(null);
      setShowExternalEmbed(false);
    }
  }, [isOpen, initialText]);

  useEffect(() => {
    if (!isOpen || !showExternalEmbed) return;
    const existing = document.querySelector(`script[src="${WIDGET_SCRIPT_SRC}"]`);
    if (existing?.parentNode) existing.parentNode.removeChild(existing);
    const script = document.createElement('script');
    script.src = WIDGET_SCRIPT_SRC;
    script.async = true;
    document.body.appendChild(script);
  }, [isOpen, showExternalEmbed]);

  if (!isOpen) return null;

  const activeVersion = versions[selectedIdx] || null;
  const wordCount = (t) => (t && t.trim() ? t.trim().split(/\s+/).length : 0);

  const handleHumanize = async () => {
    if (!sourceText.trim()) return;
    setHumanizing(true);
    setJobProgress(null);
    setError('');
    setVersions([]);
    try {
      const backbone = provider || 'auto';
      const key = localStorage.getItem(`articleaid_key_${backbone}`) || null;
      const res = await humanizeCleverDual({
        text: sourceText,
        writingStyle,
        provider: backbone,
        model: model || null,
        apiKey: key,
        customKeywords,
        sectionType: sectionName,
        onProgress: setJobProgress,
      });
      const list = res.data?.versions || [];
      if (list.length === 0) {
        throw new Error('Humanizer returned no versions.');
      }
      setVersions(list);
      setSelectedIdx(res.data?.recommended_index ?? 0);
    } catch (err) {
      setError('Humanization failed: ' + (err?.response?.data?.detail || err.message));
      setJobProgress(null);
    } finally {
      setHumanizing(false);
    }
  };

  const handleCheckZeroGpt = async () => {
    if (!activeVersion?.text?.trim()) return;
    setZgChecking(true);
    setError('');
    try {
      const res = await checkZeroGPT(activeVersion.text);
      const rep = res.data || {};
      const ok = rep.ok !== false && rep.fake_percentage !== null && rep.fake_percentage !== undefined;
      setVersions((prev) =>
        prev.map((v, idx) =>
          idx === selectedIdx
            ? {
                ...v,
                ai_percent: ok ? rep.fake_percentage : v.ai_percent,
                verified: ok,
                flagged_count: (rep.flagged_sentences || []).length,
                zerogpt: rep,
              }
            : v
        )
      );
    } catch (err) {
      setError('ZeroGPT check failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setZgChecking(false);
    }
  };

  const handleCopyResult = async () => {
    if (!activeVersion?.text) return;
    try {
      await navigator.clipboard.writeText(activeVersion.text);
      setCopiedOut(true);
      setTimeout(() => setCopiedOut(false), 1600);
    } catch {}
  };

  const handleApply = () => {
    const out = (activeVersion?.text || '').trim();
    if (!out) return;
    onApply?.(out, sourceText);
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-[1px] flex items-center justify-center p-4">
      <div className="bg-[#FAF8F4] border border-[#D8D3C8] rounded-2xl shadow-2xl w-full max-w-5xl max-h-[92vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-5 py-3.5 bg-[#1C1B18] text-white flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="p-1.5 rounded-lg bg-[#0E7B54] text-white">
              <Wand2 size={16} />
            </div>
            <div>
              <h3 className="text-sm font-semibold">Clever AI Humanizer — {sectionName}</h3>
              <p className="text-[11px] text-stone-300">
                Normal &amp; Clear &amp; Structured modes · ArticleAid Dual-Version ZeroGPT Rewriter (or click External Clever Embed for cleverhumanizer.ai directly)
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-stone-300 hover:text-white p-1 rounded"
          >
            <X size={16} />
          </button>
        </div>

        {/* Writing Style Bar matching Clever AI screenshot */}
        <div className="px-5 py-2.5 bg-white border-b border-[#E6E2D8] flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <span className="text-[11px] font-bold tracking-wider uppercase text-[#5C574D] font-mono">
              WRITING STYLE
            </span>
            <div className="inline-flex items-center gap-1.5">
              {CLEVER_WRITING_STYLES.map((st) => {
                const active = writingStyle === st.id;
                return (
                  <button
                    key={st.id}
                    type="button"
                    onClick={() => setWritingStyle(st.id)}
                    className={`px-3 py-1 rounded-full text-xs font-semibold border transition cursor-pointer ${
                      active
                        ? 'bg-[#0E7B54]/10 text-[#0E7B54] border-[#0E7B54]'
                        : 'bg-[#FAF8F4] text-[#5C574D] border-[#D8D3C8] hover:text-[#1C1B18]'
                    }`}
                  >
                    {st.label}
                  </button>
                );
              })}
            </div>
          </div>

          <button
            type="button"
            onClick={() => setShowExternalEmbed((v) => !v)}
            className="inline-flex items-center gap-1 text-[11px] font-medium text-[#5C574D] hover:text-[#7A1F2B] cursor-pointer"
          >
            <ExternalLink size={11} />
            <span>{showExternalEmbed ? 'Hide External Clever Embed' : 'External Clever Embed'}</span>
          </button>
        </div>

        {/* Main 2-Column Body */}
        <div className="p-5 overflow-y-auto space-y-4 text-xs flex-1">
          {showExternalEmbed && (
            <div className="bg-white border border-[#D8D3C8] rounded-xl p-2">
              <div data-clever-widget={WIDGET_ID} data-theme="light" />
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Left Column: Original text (prefilled) */}
            <div className="bg-white border border-[#D8D3C8] rounded-xl flex flex-col overflow-hidden">
              <div className="px-4 py-2.5 bg-[#F3F0EA] border-b border-[#E6E2D8] flex items-center justify-between">
                <span className="font-semibold text-[#1C1B18]">Original text</span>
                <button
                  type="button"
                  onClick={() => setSourceText('')}
                  disabled={!sourceText}
                  className="text-[11px] font-medium text-[#5C574D] hover:text-[#1C1B18] disabled:opacity-40 cursor-pointer"
                >
                  Remove text
                </button>
              </div>
              <textarea
                rows={13}
                value={sourceText}
                onChange={(e) => setSourceText(e.target.value)}
                placeholder="Section text..."
                className="p-3.5 text-xs text-[#1C1B18] leading-relaxed resize-none focus:outline-none flex-1 bg-white"
              />
              <div className="px-4 py-2.5 border-t border-[#E6E2D8] bg-[#FAF8F4] flex items-center justify-between">
                <span className="text-[11px] text-[#5C574D]">
                  Words: <strong className="text-[#1C1B18]">{wordCount(sourceText)}</strong> / 3,000
                </span>
                <button
                  type="button"
                  onClick={handleHumanize}
                  disabled={humanizing || !sourceText.trim()}
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-xs font-semibold bg-[#0E7B54] hover:bg-[#0a6343] disabled:opacity-50 text-white transition cursor-pointer"
                >
                  {humanizing ? <Loader2 size={13} className="animate-spin" /> : <Wand2 size={13} />}
                  <span>{humanizing ? 'Humanizing...' : 'Humanize AI'}</span>
                </button>
              </div>
            </div>

            {/* Right Column: Result text (Progress Bar + 2 Versions with Best Pick) */}
            <div className="bg-white border border-[#D8D3C8] rounded-xl flex flex-col overflow-hidden">
              <div className="px-4 py-2.5 bg-[#F3F0EA] border-b border-[#E6E2D8] flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-[#1C1B18]">Result text</span>
                {versions.length > 0 && (
                  <div className="flex items-center gap-1.5">
                    {versions.map((v, idx) => {
                      const isSelected = idx === selectedIdx;
                      return (
                        <button
                          key={v.id}
                          type="button"
                          onClick={() => setSelectedIdx(idx)}
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold border transition cursor-pointer ${
                            isSelected
                              ? 'bg-[#1C1B18] text-white border-[#1C1B18]'
                              : 'bg-white text-[#5C574D] border-[#D8D3C8] hover:text-[#1C1B18]'
                          }`}
                        >
                          <span>{v.label}</span>
                          {v.is_best_pick && (
                            <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded-full bg-emerald-500 text-white text-[9.5px]">
                              <Sparkles size={9} /> Best Pick
                            </span>
                          )}
                          {v.verified && v.ai_percent !== null && (
                            <span
                              className={`text-[10px] ${
                                isSelected
                                  ? 'text-emerald-300'
                                  : v.ai_percent <= 15
                                  ? 'text-emerald-700'
                                  : 'text-amber-700'
                              }`}
                            >
                              {v.ai_percent}% AI
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>

              {humanizing ? (
                <div className="flex-1 p-5 flex flex-col justify-center min-h-[260px]">
                  <HumanizeProgressBar
                    active={humanizing}
                    progress={jobProgress}
                    verifyZeroGpt={true}
                    onCancel={(jid) => cancelHumanizeJob(jid).catch(() => {})}
                  />
                </div>
              ) : activeVersion ? (
                <textarea
                  rows={13}
                  value={activeVersion.text}
                  onChange={(e) => {
                    const val = e.target.value;
                    setVersions((prev) =>
                      prev.map((v, idx) =>
                        idx === selectedIdx
                          ? { ...v, text: val, word_count: wordCount(val), verified: false }
                          : v
                      )
                    );
                  }}
                  className="p-3.5 text-xs text-[#1C1B18] leading-relaxed resize-none focus:outline-none flex-1 bg-white"
                />
              ) : (
                <div className="flex-1 p-6 flex items-center justify-center text-center text-[#8B867D] min-h-[260px]">
                  Click <strong>Humanize AI</strong> on the left to generate 2 humanized versions and see the recommended <strong>Best Pick</strong>.
                </div>
              )}

              <div className="px-4 py-2.5 border-t border-[#E6E2D8] bg-[#FAF8F4] flex items-center justify-between">
                <span className="text-[11px] text-[#5C574D]">
                  Result words: <strong className="text-[#1C1B18]">{activeVersion ? wordCount(activeVersion.text) : 0}</strong>
                </span>
                <button
                  type="button"
                  onClick={handleCopyResult}
                  disabled={!activeVersion?.text}
                  className="inline-flex items-center gap-1 px-3 py-1 rounded-full text-[11px] font-semibold bg-white border border-[#D8D3C8] text-[#1C1B18] hover:bg-[#F3F0EA] disabled:opacity-40 transition cursor-pointer"
                >
                  {copiedOut ? <Check size={11} className="text-emerald-600" /> : <Copy size={11} />}
                  <span>{copiedOut ? 'Copied' : 'Copy Text'}</span>
                </button>
              </div>
            </div>
          </div>

          {/* Selected Version Diff / Changes Made vs. Original */}
          {activeVersion && !humanizing && (() => {
            const diff = computeWordDiff(sourceText, activeVersion.text);
            return (
              <div className="bg-white border border-[#D8D3C8] rounded-xl overflow-hidden">
                <div className="px-4 py-2 bg-[#F3F0EA] border-b border-[#E6E2D8] flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-[#1C1B18] text-xs">
                    Changes Made in {activeVersion.label} vs. Original
                  </span>
                  <div className="flex items-center gap-2 text-[11px]">
                    <span className="px-2 py-0.5 rounded-full bg-red-50 text-red-700 border border-red-200 font-medium">
                      −{diff.removed} removed
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 font-medium">
                      +{diff.added} added
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-[#1C1B18]/5 text-[#1C1B18] font-semibold">
                      {diff.pct}% modified
                    </span>
                  </div>
                </div>
                <div className="p-3.5 max-h-48 overflow-y-auto text-xs leading-relaxed text-[#1C1B18]">
                  {diff.segments.map((seg, idx) =>
                    seg.type === 'same' ? (
                      <span key={idx}>{seg.text} </span>
                    ) : seg.type === 'del' ? (
                      <span
                        key={idx}
                        className="bg-red-100/80 text-red-800 line-through px-1 rounded mx-0.5"
                      >
                        {seg.text}{' '}
                      </span>
                    ) : (
                      <span
                        key={idx}
                        className="bg-emerald-100/90 text-emerald-900 font-medium px-1 rounded mx-0.5"
                      >
                        {seg.text}{' '}
                      </span>
                    )
                  )}
                </div>
              </div>
            );
          })()}

          {/* Selected Version ZeroGPT Summary */}
          {activeVersion?.zerogpt && (
            <div
              className={`rounded-xl border px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 ${
                !activeVersion.verified
                  ? 'bg-stone-100 border-stone-200 text-stone-700'
                  : activeVersion.ai_percent === 0
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                  : activeVersion.ai_percent <= 20
                  ? 'bg-amber-50 border-amber-200 text-amber-900'
                  : 'bg-red-50 border-red-200 text-red-900'
              }`}
            >
              <div className="flex items-center gap-2">
                <ShieldCheck size={15} />
                <span className="font-bold">
                  {activeVersion.label} ZeroGPT Score:{' '}
                  {activeVersion.verified ? `${activeVersion.ai_percent}% AI Probability` : 'Unverified'}
                </span>
                {activeVersion.is_best_pick && (
                  <span className="text-[10.5px] font-semibold px-2 py-0.5 rounded-full bg-emerald-600 text-white">
                    Recommended Best Pick
                  </span>
                )}
              </div>
              {activeVersion.verified && (
                <span className="text-[11px] font-medium">
                  {activeVersion.flagged_count} flagged sentence{activeVersion.flagged_count === 1 ? '' : 's'}
                </span>
              )}
            </div>
          )}

          {error && <p className="text-red-600 text-xs font-medium">{error}</p>}
        </div>

        {/* Footer Actions */}
        <div className="px-5 py-3.5 bg-[#F3F0EA] border-t border-[#D8D3C8] flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1.5 text-xs font-medium text-[#5C574D] hover:text-[#1C1B18] cursor-pointer"
          >
            Cancel
          </button>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleCheckZeroGpt}
              disabled={zgChecking || humanizing || !activeVersion?.text}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-white border border-[#D8D3C8] text-[#1C1B18] hover:bg-[#FAF8F4] disabled:opacity-50 transition cursor-pointer"
            >
              {zgChecking ? <Loader2 size={13} className="animate-spin" /> : <ScanEye size={13} />}
              <span>{zgChecking ? 'Checking ZeroGPT...' : 'Check with ZeroGPT'}</span>
            </button>

            <button
              type="button"
              onClick={handleApply}
              disabled={humanizing || !activeVersion?.text}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold bg-[#7A1F2B] hover:bg-[#611722] disabled:opacity-45 text-white transition cursor-pointer"
            >
              <CheckCircle2 size={13} />
              <span>Apply {activeVersion ? activeVersion.label : 'Humanized Content'}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
