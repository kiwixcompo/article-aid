import React, { useState, useMemo, useEffect } from 'react';
import {
  X,
  Copy,
  Check,
  ShieldCheck,
  SpellCheck,
  Loader2,
  CheckCircle2,
  Sparkles,
  Zap,
  ArrowRight,
  RotateCw,
  GitCompare,
} from 'lucide-react';
import { checkZeroGPT } from '../api/humanize';
import VersionSelectorPanel from './VersionSelectorPanel';
import UndetectableWidget from './UndetectableWidget';
import { checkGrammar } from '../api/grammar';

const hasScore = (r) => r && r.ok !== false && r.fake_percentage !== null && r.fake_percentage !== undefined;

/**
 * Standard token-based Myers-style Longest Common Subsequence diffing.
 * Splits text into tokens (words and whitespace/punctuation) and produces
 * highlighted addition and deletion chunks. Defensively safeguarded against
 * non-string inputs, memory freeze, or infinite backtracking.
 */
function computeTokenDiff(origInput, humInput) {
  const origStr = typeof origInput === 'string' ? origInput : String(origInput || '');
  const humStr = typeof humInput === 'string' ? humInput : String(humInput || '');

  if (!origStr && !humStr) return { origDiff: [], humDiff: [], diffCount: 0 };
  if (!origStr) return { origDiff: [], humDiff: [{ text: humStr, type: 'added' }], diffCount: 1 };
  if (!humStr) return { origDiff: [{ text: origStr, type: 'removed' }], humDiff: [], diffCount: 1 };

  try {
    // Tokenize preserving spaces
    const tokenize = (str) => str.match(/\S+|\s+/g) || [];
    const tokens1 = tokenize(origStr);
    const tokens2 = tokenize(humStr);

    const n = tokens1.length;
    const m = tokens2.length;

    // For large texts (> 1500 tokens), fallback to line/paragraph diffing to avoid O(N*M) allocation freeze
    if (n * m > 1500000) {
      const lines1 = origStr.split('\n');
      const lines2 = humStr.split('\n');
      return {
        origDiff: [{ text: origStr, type: 'equal' }],
        humDiff: [{ text: humStr, type: 'equal' }],
        diffCount: Math.abs(lines1.length - lines2.length),
      };
    }

    // Build LCS table
    const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = 0; i < n; i++) {
      for (let j = 0; j < m; j++) {
        if (tokens1[i] === tokens2[j]) {
          dp[i + 1][j + 1] = dp[i][j] + 1;
        } else {
          dp[i + 1][j + 1] = Math.max(dp[i + 1][j], dp[i][j + 1]);
        }
      }
    }

    // Backtrack to extract diff chunks
    let i = n;
    let j = m;
    const origChunks = [];
    const humChunks = [];
    let diffCount = 0;
    let steps = 0;
    const maxSteps = (n + m) * 4 + 100;

    while ((i > 0 || j > 0) && steps++ < maxSteps) {
      if (i > 0 && j > 0 && tokens1[i - 1] === tokens2[j - 1]) {
        origChunks.push({ text: tokens1[i - 1], type: 'equal' });
        humChunks.push({ text: tokens2[j - 1], type: 'equal' });
        i--;
        j--;
      } else if (j > 0 && (i === 0 || dp[i][j - 1] >= dp[i - 1][j])) {
        humChunks.push({ text: tokens2[j - 1], type: 'added' });
        if (tokens2[j - 1].trim()) diffCount++;
        j--;
      } else if (i > 0 && (j === 0 || dp[i][j - 1] < dp[i - 1][j])) {
        origChunks.push({ text: tokens1[i - 1], type: 'removed' });
        if (tokens1[i - 1].trim()) diffCount++;
        i--;
      } else {
        // Defensive safeguard if condition ever falls through
        if (j > 0) j--;
        else if (i > 0) i--;
      }
    }

    origChunks.reverse();
    humChunks.reverse();

    // Helper to merge consecutive chunks of same type
    const mergeChunks = (chunks) => {
      const res = [];
      for (const c of chunks) {
        if (res.length > 0 && res[res.length - 1].type === c.type) {
          res[res.length - 1].text += c.text;
        } else {
          res.push({ ...c });
        }
      }
      return res;
    };

    return {
      origDiff: mergeChunks(origChunks),
      humDiff: mergeChunks(humChunks),
      diffCount,
    };
  } catch (err) {
    console.error('Error computing diff:', err);
    return {
      origDiff: [{ text: origStr, type: 'equal' }],
      humDiff: [{ text: humStr, type: 'equal' }],
      diffCount: 0,
    };
  }
}

export default function HumanizedPreviewModal({
  isOpen,
  onClose,
  title = 'Humanized Text Preview & Verification',
  originalText = '',
  humanizedText = '',
  initialZeroGptReport = null,
  iterationLog = null,
  metaInfo = null,
  versions = [],
  recommendedVersionIndex = 0,
  onSelectVersionText = null,
  onApply,
}) {
  const [copied, setCopied] = useState(false);
  const [checkingZeroGpt, setCheckingZeroGpt] = useState(false);
  const [zeroGptReport, setZeroGptReport] = useState(initialZeroGptReport);
  const [localVersions, setLocalVersions] = useState(Array.isArray(versions) ? versions : []);
  const [selectedVerIdx, setSelectedVerIdx] = useState(recommendedVersionIndex || 0);
  const [activeHumanizedText, setActiveHumanizedText] = useState(humanizedText);
  const [checkingGrammar, setCheckingGrammar] = useState(false);
  const [grammarResult, setGrammarResult] = useState(null);
  const [activeTab, setActiveTab] = useState('diff'); // default to 'diff' so user immediately sees comparison!
  const [highlightChanges, setHighlightChanges] = useState(true);

  useEffect(() => {
    const incoming = Array.isArray(versions) ? versions : [];
    const startIdx =
      incoming.length > 0
        ? Math.max(0, Math.min(incoming.length - 1, recommendedVersionIndex || 0))
        : 0;
    setLocalVersions(incoming);
    setSelectedVerIdx(startIdx);
    const chosen = incoming[startIdx]?.text || humanizedText;
    setActiveHumanizedText(chosen);
    setZeroGptReport(incoming[startIdx]?.zerogpt || initialZeroGptReport || null);
  }, [isOpen, humanizedText, versions, recommendedVersionIndex, initialZeroGptReport]);

  // Memoized diff computation (must be declared BEFORE any early return to obey React Rules of Hooks)
  const { origDiff, humDiff, diffCount } = useMemo(() => {
    return computeTokenDiff(originalText, activeHumanizedText);
  }, [originalText, activeHumanizedText]);

  if (!isOpen) return null;

  const handleCopy = () => {
    if (!activeHumanizedText) return;
    navigator.clipboard.writeText(activeHumanizedText);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleRunZeroGpt = async () => {
    if (!activeHumanizedText.trim()) return;
    setCheckingZeroGpt(true);
    try {
      const res = await checkZeroGPT(activeHumanizedText);
      const rep = res.data || null;
      setZeroGptReport(rep);
      if (localVersions.length > 0 && rep) {
        const ok = rep.ok === true && typeof rep.fake_percentage === 'number';
        setLocalVersions((prev) =>
          prev.map((v, idx) =>
            idx === selectedVerIdx
              ? {
                  ...v,
                  ai_percent: ok ? rep.fake_percentage : v.ai_percent,
                  verified: ok ? true : v.verified,
                  flagged_count: ok ? (rep.flagged_sentences || []).length : v.flagged_count,
                  zerogpt: { ...rep, checked_at: Math.floor(Date.now() / 1000) },
                }
              : v
          )
        );
      }
    } catch (err) {
      alert('ZeroGPT check failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setCheckingZeroGpt(false);
    }
  };

  const handleRunGrammar = async () => {
    if (!activeHumanizedText.trim()) return;
    setCheckingGrammar(true);
    try {
      const res = await checkGrammar({
        text: activeHumanizedText,
        tone: 'academic',
        mode: 'fast',
      });
      setGrammarResult(res.data);
      setActiveTab('grammar');
    } catch (err) {
      alert('Grammar check failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setCheckingGrammar(false);
    }
  };

  const scoreOk = hasScore(zeroGptReport);
  const currentScore = scoreOk
    ? zeroGptReport.fake_percentage
    : zeroGptReport?.ai_percentage ?? null;

  const originalWords = originalText.trim() ? originalText.trim().split(/\s+/).length : 0;
  const humanizedWords = activeHumanizedText.trim() ? activeHumanizedText.trim().split(/\s+/).length : 0;

  const isExactIdentical = originalText.trim() === activeHumanizedText.trim();

  return (
    <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-3 md:p-6 animate-in fade-in duration-200">
      <div className="bg-white rounded-2xl w-full max-w-5xl max-h-[92vh] shadow-2xl border border-gray-200 flex flex-col overflow-hidden">
        {/* Header */}
        <div className="p-4 md:px-6 border-b border-gray-200 bg-gray-50 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-indigo-600 to-purple-600 text-white flex items-center justify-center shadow-xs">
              <Sparkles size={18} />
            </div>
            <div>
              <h3 className="font-bold text-gray-900 text-sm md:text-base flex items-center gap-2">
                <span>{title}</span>
                {scoreOk && (
                  <span
                    className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full border ${
                      currentScore <= 15
                        ? 'bg-emerald-50 text-emerald-800 border-emerald-300'
                        : currentScore <= 35
                        ? 'bg-amber-50 text-amber-800 border-amber-300'
                        : 'bg-red-50 text-red-800 border-red-300'
                    }`}
                  >
                    ZeroGPT: {currentScore}% AI
                  </span>
                )}
                {diffCount > 0 && (
                  <span className="text-[11px] font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200 px-2 py-0.5 rounded-full">
                    {diffCount} edit{diffCount > 1 ? 's' : ''} applied
                  </span>
                )}
              </h3>
              <p className="text-xs text-gray-500">
                {humanizedWords} words (vs {originalWords} original) · Side-by-side comparison with highlighted changes
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600 p-1.5 rounded-lg hover:bg-gray-200 transition"
          >
            <X size={18} />
          </button>
        </div>

        {/* Action Toolbar */}
        <div className="px-6 py-2.5 bg-slate-50 border-b border-gray-200 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-1.5 bg-gray-200/80 p-0.5 rounded-lg font-semibold">
            <button
              onClick={() => setActiveTab('diff')}
              className={`flex items-center gap-1.5 px-3 py-1 rounded-md transition ${
                activeTab === 'diff'
                  ? 'bg-white text-indigo-700 shadow-2xs font-bold'
                  : 'text-gray-600 hover:text-gray-900'
              }`}
            >
              <GitCompare size={13} />
              <span>Side-by-Side Diff</span>
            </button>
            <button
              onClick={() => setActiveTab('preview')}
              className={`px-3 py-1 rounded-md transition ${
                activeTab === 'preview'
                  ? 'bg-white text-indigo-700 shadow-2xs font-bold'
                  : 'text-gray-600 hover:text-gray-900'
              }`}
            >
              Humanized Clean Output
            </button>
            <button
              onClick={() => setActiveTab('grammar')}
              className={`px-3 py-1 rounded-md transition ${
                activeTab === 'grammar'
                  ? 'bg-white text-indigo-700 shadow-2xs font-bold'
                  : 'text-gray-600 hover:text-gray-900'
              }`}
            >
              Grammar Report {grammarResult?.issues?.length ? `(${grammarResult.issues.length})` : ''}
            </button>
            <button
              onClick={() => setActiveTab('undetectable')}
              className={`px-3 py-1 rounded-md transition ${
                activeTab === 'undetectable'
                  ? 'bg-white text-emerald-700 shadow-2xs font-bold'
                  : 'text-gray-600 hover:text-gray-900'
              }`}
            >
              Undetectable AI Widget
            </button>
          </div>

          <div className="flex items-center gap-2">
            {activeTab === 'diff' && (
              <label className="flex items-center gap-1.5 text-xs text-gray-600 font-medium cursor-pointer select-none mr-2">
                <input
                  type="checkbox"
                  checked={highlightChanges}
                  onChange={(e) => setHighlightChanges(e.target.checked)}
                  className="rounded text-indigo-600 focus:ring-indigo-500"
                />
                <span>Highlight Edits</span>
              </label>
            )}

            <button
              onClick={handleRunZeroGpt}
              disabled={checkingZeroGpt || !activeHumanizedText}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-gray-300 hover:bg-gray-100 text-gray-700 rounded-lg font-medium transition shadow-2xs disabled:opacity-50"
              title="Run ZeroGPT check on this humanized text"
            >
              {checkingZeroGpt ? (
                <Loader2 size={13} className="animate-spin text-indigo-600" />
              ) : (
                <ShieldCheck size={13} className="text-emerald-600" />
              )}
              <span>{checkingZeroGpt ? 'Checking ZeroGPT...' : 'Check ZeroGPT on Humanized'}</span>
            </button>

            <button
              onClick={handleRunGrammar}
              disabled={checkingGrammar || !activeHumanizedText}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-white border border-gray-300 hover:bg-gray-100 text-gray-700 rounded-lg font-medium transition shadow-2xs disabled:opacity-50"
              title="Run scholarly grammar and tone check"
            >
              {checkingGrammar ? (
                <Loader2 size={13} className="animate-spin text-indigo-600" />
              ) : (
                <SpellCheck size={13} className="text-emerald-600" />
              )}
              <span>{checkingGrammar ? 'Checking Grammar...' : 'Check Grammar'}</span>
            </button>

            <button
              onClick={handleCopy}
              className="flex items-center gap-1 text-gray-600 hover:text-gray-900 px-2 py-1.5 rounded-lg hover:bg-gray-200 transition"
              title="Copy to clipboard"
            >
              {copied ? <Check size={14} className="text-emerald-600" /> : <Copy size={14} />}
              <span>{copied ? 'Copied' : 'Copy'}</span>
            </button>
          </div>
        </div>

        {/* Detector Status Banner */}
        {zeroGptReport && (
          <div className="px-6 py-2 bg-slate-100 border-b border-gray-200 flex items-center justify-between text-xs">
            <div className="flex items-center gap-2 text-slate-700">
              <ShieldCheck
                size={15}
                className={!scoreOk ? 'text-slate-400' : currentScore <= 15 ? 'text-emerald-600' : 'text-amber-600'}
              />
              <span className="font-bold">ZeroGPT Detection Result:</span>
              <span className="text-slate-500 italic">
                {scoreOk ? zeroGptReport.feedback : zeroGptReport.error ? `Unverified: ${zeroGptReport.error}` : 'Unverified'}
              </span>
            </div>
            <span
              className={`font-black px-2.5 py-0.5 rounded-full text-[11px] ${
                !scoreOk
                  ? 'bg-slate-200 text-slate-600'
                  : currentScore === 0
                  ? 'bg-emerald-100 text-emerald-800'
                  : currentScore <= 20
                  ? 'bg-emerald-50 text-emerald-700'
                  : currentScore <= 35
                  ? 'bg-amber-100 text-amber-800'
                  : 'bg-red-100 text-red-800'
              }`}
            >
              {scoreOk ? `${currentScore}% AI Score` : 'Unverified'}
            </span>
          </div>
        )}

        {/* Content Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-4 text-sm text-gray-800 leading-relaxed font-sans">
          {localVersions.length > 0 && (
            <VersionSelectorPanel
              versions={localVersions}
              selectedIndex={selectedVerIdx}
              onSelectVersion={(ver, idx) => {
                setSelectedVerIdx(idx);
                if (ver?.text) {
                  setActiveHumanizedText(ver.text);
                  onSelectVersionText?.(ver.text, ver, idx);
                }
                if (ver?.zerogpt) {
                  setZeroGptReport(ver.zerogpt);
                }
              }}
              onVersionsUpdated={setLocalVersions}
              compact
            />
          )}

          {activeTab === 'preview' && (
            <div className="bg-white rounded-xl p-5 border border-gray-200/80 shadow-2xs whitespace-pre-wrap leading-relaxed text-[13.5px]">
              {activeHumanizedText || <span className="text-gray-400 italic">No humanized text available.</span>}
            </div>
          )}

          {activeTab === 'undetectable' && (
            <UndetectableWidget textToCopy={activeHumanizedText} />
          )}

          {activeTab === 'diff' && (
            <div className="space-y-3">
              {isExactIdentical && (
                <div className="p-3 bg-amber-50 border border-amber-200 text-amber-800 text-xs rounded-xl flex items-center gap-2">
                  <span className="font-bold">Notice:</span>
                  <span>The humanized output is identical to the original draft. Consider selecting the <strong>Detector-Feedback Loop</strong> engine or a higher rewrite intensity.</span>
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 h-full">
                {/* Left Pane: Original */}
                <div className="flex flex-col bg-slate-50 border border-slate-200 rounded-xl overflow-hidden shadow-2xs">
                  <div className="px-4 py-2.5 bg-slate-200/60 border-b border-slate-200 font-bold text-xs text-slate-700 flex justify-between items-center">
                    <span className="flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-slate-400"></span>
                      <span>Original Draft</span>
                    </span>
                    <span className="font-normal text-slate-500">{originalWords} words</span>
                  </div>
                  <div className="p-4 text-[13px] text-slate-700 overflow-y-auto whitespace-pre-wrap max-h-[52vh] leading-relaxed">
                    {highlightChanges ? (
                      origDiff.map((chunk, idx) => {
                        if (chunk.type === 'removed') {
                          return (
                            <mark
                              key={idx}
                              className="bg-red-100 text-red-800 line-through rounded-xs px-0.5 mx-0.2"
                              title="Removed or replaced in humanized version"
                            >
                              {chunk.text}
                            </mark>
                          );
                        }
                        return <span key={idx}>{chunk.text}</span>;
                      })
                    ) : (
                      originalText || <span className="italic text-slate-400">Empty</span>
                    )}
                  </div>
                </div>

                {/* Right Pane: Humanized */}
                <div className="flex flex-col bg-purple-50/20 border border-purple-200 rounded-xl overflow-hidden shadow-2xs">
                  <div className="px-4 py-2.5 bg-purple-100/70 border-b border-purple-200 font-bold text-xs text-purple-900 flex justify-between items-center">
                    <span className="flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
                      <span>Humanized Version</span>
                    </span>
                    <span className="font-normal text-purple-700">{humanizedWords} words</span>
                  </div>
                  <div className="p-4 text-[13px] text-slate-800 overflow-y-auto whitespace-pre-wrap max-h-[52vh] leading-relaxed">
                    {highlightChanges ? (
                      humDiff.map((chunk, idx) => {
                        if (chunk.type === 'added') {
                          return (
                            <mark
                              key={idx}
                              className="bg-emerald-100 text-emerald-900 font-semibold rounded-xs px-0.5 mx-0.2"
                              title="Added or revised by humanizer"
                            >
                              {chunk.text}
                            </mark>
                          );
                        }
                        return <span key={idx}>{chunk.text}</span>;
                      })
                    ) : (
                      activeHumanizedText
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}

          {activeTab === 'grammar' && (
            <div className="space-y-4">
              {grammarResult ? (
                <>
                  <div className="flex items-center justify-between bg-indigo-50 border border-indigo-200 rounded-xl p-3 text-xs">
                    <div>
                      <span className="font-bold text-indigo-900">Grammar Health Score: </span>
                      <span className="font-extrabold text-indigo-700 text-sm">{grammarResult.score ?? 100}/100</span>
                      <p className="text-[11px] text-indigo-700">
                        {grammarResult.issues?.length || 0} issue(s) identified across clarity, correctness, and flow.
                      </p>
                    </div>
                    {grammarResult.tone?.label && (
                      <span className="bg-indigo-100 text-indigo-800 font-semibold px-2.5 py-1 rounded-full text-[11px]">
                        Detected Tone: {grammarResult.tone.label}
                      </span>
                    )}
                  </div>

                  <div className="space-y-2 max-h-[45vh] overflow-y-auto">
                    {(grammarResult.issues || []).map((issue, idx) => (
                      <div
                        key={idx}
                        className="p-3 bg-white border border-gray-200 rounded-xl text-xs space-y-1 shadow-2xs"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-bold text-gray-800">{issue.message}</span>
                          <span className="text-[10px] uppercase font-bold px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                            {issue.category}
                          </span>
                        </div>
                        <div className="flex items-center gap-2 text-xs pt-1">
                          <span className="line-through text-red-600 bg-red-50 px-1.5 py-0.5 rounded font-mono">
                            {issue.original}
                          </span>
                          <ArrowRight size={12} className="text-gray-400" />
                          <span className="text-emerald-700 bg-emerald-50 px-1.5 py-0.5 rounded font-mono font-bold">
                            {issue.replacement || '(remove)'}
                          </span>
                        </div>
                      </div>
                    ))}
                    {(grammarResult.issues || []).length === 0 && (
                      <div className="text-center py-8 text-xs text-gray-500">
                        <CheckCircle2 size={24} className="text-emerald-600 mx-auto mb-2" />
                        No grammar or spelling issues detected. Prose is clean.
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <div className="text-center py-8 text-xs text-gray-500">
                  <SpellCheck size={28} className="text-gray-400 mx-auto mb-2" />
                  <p>Click "Check Grammar" above to run the rule and tone analysis on this humanized version.</p>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="p-4 border-t border-gray-200 bg-gray-50 flex items-center justify-between">
          <button
            onClick={onClose}
            className="text-gray-600 hover:text-gray-800 font-medium text-xs px-3 py-1.5"
          >
            Close
          </button>
          <div className="flex items-center gap-2">
            {onApply && (
              <button
                onClick={() => {
                  onApply(activeHumanizedText);
                  onClose();
                }}
                className="flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white text-xs px-4 py-2 rounded-xl font-bold shadow-xs transition"
              >
                <CheckCircle2 size={14} />
                <span>Apply to Manuscript</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
