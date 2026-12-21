import React, { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import {
  SpellCheck,
  Check,
  X,
  Copy,
  AlertTriangle,
  Sparkles,
  Zap,
  Gauge,
  Info,
  RotateCw,
} from 'lucide-react';
import { checkGrammar, getGrammarTones } from '../api/grammar';

const FALLBACK_TONES = [
  { id: 'academic', label: 'Academic', description: 'Scholarly writing.', target: { formality: 0.9, confidence: 0.6, warmth: 0.15 } },
  { id: 'formal', label: 'Formal', description: 'Reports and official writing.', target: { formality: 0.85, confidence: 0.65, warmth: 0.25 } },
  { id: 'business', label: 'Business / Professional', description: 'Clear workplace communication.', target: { formality: 0.7, confidence: 0.75, warmth: 0.5 } },
  { id: 'neutral', label: 'Neutral', description: 'General-purpose writing.', target: { formality: 0.5, confidence: 0.55, warmth: 0.4 } },
  { id: 'friendly', label: 'Friendly', description: 'Warm and conversational.', target: { formality: 0.35, confidence: 0.55, warmth: 0.85 } },
  { id: 'informal', label: 'Informal / Casual', description: 'Relaxed everyday writing.', target: { formality: 0.15, confidence: 0.5, warmth: 0.7 } },
  { id: 'confident', label: 'Confident / Assertive', description: 'Direct and decisive.', target: { formality: 0.6, confidence: 0.95, warmth: 0.45 } },
];

const CATEGORY = {
  correctness: { label: 'Correctness', mark: 'bg-red-200/80', chip: 'bg-red-50 text-red-700 border-red-200' },
  clarity: { label: 'Clarity', mark: 'bg-blue-200/80', chip: 'bg-blue-50 text-blue-700 border-blue-200' },
  engagement: { label: 'Engagement', mark: 'bg-emerald-200/80', chip: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  delivery: { label: 'Delivery', mark: 'bg-violet-200/80', chip: 'bg-violet-50 text-violet-700 border-violet-200' },
};

const SAMPLE = `i think we dont have enough data , but it's gonna be fine!  In order to proceed we must recieve a approval. The results (Johnson et al., 2022) showed an 18.4% gain (p < 0.01). The report was written by the the team alot of times.`;

// An issue is only valid while the text under it is unchanged.
const isLive = (text, i) => text.slice(i.start, i.end) === i.original;

export default function GrammarChecker() {
  const [text, setText] = useState('');
  const [tone, setTone] = useState('neutral');
  const [tones, setTones] = useState(FALLBACK_TONES);
  const [mode, setMode] = useState('fast');
  const [live, setLive] = useState(true);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [dismissed, setDismissed] = useState(() => new Set());
  const [activeId, setActiveId] = useState(null);
  const [filter, setFilter] = useState('all');
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);

  const textareaRef = useRef(null);
  const backdropRef = useRef(null);
  const reqId = useRef(0);
  const abortRef = useRef(null);

  useEffect(() => {
    getGrammarTones()
      .then((res) => res.data?.tones?.length && setTones(res.data.tones))
      .catch(() => {});
  }, []);

  const runCheck = useCallback(
    async (value, checkMode) => {
      if (!value.trim()) {
        setResult(null);
        setLoading(false);
        return;
      }
      const id = ++reqId.current;
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      setLoading(true);
      setError('');
      try {
        const res = await checkGrammar({ text: value, tone, mode: checkMode, signal: ctrl.signal });
        if (id !== reqId.current) return; // stale response
        setResult(res.data);
      } catch (err) {
        if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') return;
        if (id === reqId.current) setError(err.response?.data?.detail || err.message || 'Check failed.');
      } finally {
        if (id === reqId.current) setLoading(false);
      }
    },
    [tone]
  );

  // Live checking: rules-only, debounced. Deep (AI) checks are always an explicit click.
  useEffect(() => {
    if (!live || mode !== 'fast') return undefined;
    const t = setTimeout(() => runCheck(text, 'fast'), 900);
    return () => clearTimeout(t);
  }, [text, tone, live, mode, runCheck]);

  const visibleIssues = useMemo(() => {
    if (!result) return [];
    return result.issues.filter((i) => !dismissed.has(i.id) && isLive(text, i));
  }, [result, text, dismissed]);

  const listedIssues = useMemo(
    () => visibleIssues.filter((i) => filter === 'all' || i.category === filter),
    [visibleIssues, filter]
  );

  const counts = useMemo(() => {
    const c = { correctness: 0, clarity: 0, engagement: 0, delivery: 0 };
    visibleIssues.forEach((i) => { c[i.category] += 1; });
    return c;
  }, [visibleIssues]);

  // ---- highlighting ------------------------------------------------------
  const segments = useMemo(() => {
    const out = [];
    let pos = 0;
    [...visibleIssues].sort((a, b) => a.start - b.start).forEach((i) => {
      if (i.start < pos) return;
      if (i.start > pos) out.push({ t: text.slice(pos, i.start) });
      out.push({ t: text.slice(i.start, i.end), issue: i });
      pos = i.end;
    });
    if (pos < text.length) out.push({ t: text.slice(pos) });
    return out;
  }, [visibleIssues, text]);

  const syncScroll = (e) => {
    if (backdropRef.current) backdropRef.current.scrollTop = e.target.scrollTop;
  };

  const pickIssueAtCaret = (e) => {
    const pos = e.target.selectionStart;
    const hit = visibleIssues.find((i) => pos >= i.start && pos <= i.end);
    setActiveId(hit ? hit.id : null);
  };

  const focusIssue = (issue) => {
    setActiveId(issue.id);
    const ta = textareaRef.current;
    if (ta) {
      ta.focus();
      ta.setSelectionRange(issue.start, issue.end);
    }
  };

  // ---- applying fixes (local, so offsets of remaining issues stay correct) ----
  const applyMany = (toApply) => {
    const fixable = toApply
      .filter((i) => i.replacement !== null && i.replacement !== undefined && isLive(text, i))
      .sort((a, b) => b.start - a.start);
    if (!fixable.length) return;
    let next = text;
    let lastStart = Infinity;
    const used = [];
    fixable.forEach((i) => {
      if (i.end > lastStart) return; // overlaps one already applied
      next = next.slice(0, i.start) + i.replacement + next.slice(i.end);
      lastStart = i.start;
      used.push(i);
    });
    const usedIds = new Set(used.map((u) => u.id));
    setResult((prev) => {
      if (!prev) return prev;
      const remaining = prev.issues
        .filter((i) => !usedIds.has(i.id))
        .map((i) => {
          let shift = 0;
          used.forEach((u) => {
            if (u.end <= i.start) shift += u.replacement.length - (u.end - u.start);
          });
          return shift ? { ...i, start: i.start + shift, end: i.end + shift } : i;
        });
      return { ...prev, issues: remaining };
    });
    setText(next);
    setActiveId(null);
  };

  const dismiss = (id) => setDismissed((prev) => new Set(prev).add(id));

  const fixAllCorrectness = () =>
    applyMany(visibleIssues.filter((i) => i.category === 'correctness' && i.replacement != null));

  const fixableCount = visibleIssues.filter((i) => i.category === 'correctness' && i.replacement != null).length;

  const handleCopy = () => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const currentTone = tones.find((t) => t.id === tone) || tones[0];
  const tr = result?.toneReport;
  const scoreColor =
    !result ? 'text-slate-400' : result.score >= 85 ? 'text-emerald-600' : result.score >= 60 ? 'text-amber-600' : 'text-red-600';

  const editorTypography = 'font-sans text-sm leading-relaxed p-4 whitespace-pre-wrap break-words [scrollbar-gutter:stable]';

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6 sm:py-8">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between pb-6 border-b border-slate-200 gap-4 mb-6">
        <div>
          <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#7A1F2B] block mb-1">
            Academic Copy-Editing
          </span>
          <h1 className="font-editorial text-xl sm:text-2xl lg:text-[28px] font-bold text-[#1C1B18] flex items-center gap-2 leading-snug">
            <SpellCheck className="text-indigo-600 shrink-0" size={24} />
            <span>Grammar &amp; Tone Checker</span>
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-1">
            Hybrid checking: fast rules for instant fixes, plus an optional AI pass for context-dependent errors and tone.
          </p>
        </div>
        <div className="flex items-center gap-4">
          <div className="md:text-right">
            <span className="text-xs text-slate-500 block">Writing score</span>
            <span className={`text-3xl font-black ${scoreColor}`}>{result ? result.score : '--'}</span>
          </div>
        </div>
      </div>

      {/* Controls */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm mb-6 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="md:col-span-1">
            <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1.5">Target tone</label>
            <select
              value={tone}
              onChange={(e) => setTone(e.target.value)}
              className="w-full text-xs bg-slate-50 border border-slate-300 rounded-lg p-2.5 font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              {tones.map((t) => (
                <option key={t.id} value={t.id}>{t.label}</option>
              ))}
            </select>
            <p className="text-[11px] text-slate-500 mt-1">{currentTone?.description}</p>
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1.5">Check depth</label>
            <div className="flex rounded-lg border border-slate-300 overflow-hidden text-xs font-semibold">
              <button
                type="button"
                onClick={() => setMode('fast')}
                className={`flex-1 px-3 py-2 flex items-center justify-center gap-1.5 ${mode === 'fast' ? 'bg-indigo-600 text-white' : 'bg-white text-slate-700'}`}
              >
                <Zap size={13} /> Fast (rules)
              </button>
              <button
                type="button"
                onClick={() => setMode('full')}
                className={`flex-1 px-3 py-2 flex items-center justify-center gap-1.5 ${mode === 'full' ? 'bg-indigo-600 text-white' : 'bg-white text-slate-700'}`}
              >
                <Sparkles size={13} /> Deep (AI)
              </button>
            </div>
            <p className="text-[11px] text-slate-500 mt-1">
              {mode === 'fast'
                ? 'Instant, offline-capable. Checks as you type.'
                : 'Adds an AI pass for context errors and tone. Runs when you press Check; uses your daily quota.'}
            </p>
          </div>

          <div className="flex flex-col justify-end gap-2">
            <label className={`flex items-center gap-2 text-xs font-medium ${mode === 'fast' ? 'text-slate-700' : 'text-slate-400'}`}>
              <input
                type="checkbox"
                checked={live && mode === 'fast'}
                disabled={mode !== 'fast'}
                onChange={(e) => setLive(e.target.checked)}
                className="w-4 h-4 rounded text-indigo-600 border-slate-300"
              />
              Check as I type
            </label>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => runCheck(text, mode)}
                disabled={loading || !text.trim()}
                className="flex-1 flex items-center justify-center gap-2 px-4 py-2 text-xs font-bold text-white bg-indigo-600 hover:bg-indigo-500 rounded-lg disabled:opacity-50"
              >
                <RotateCw size={14} className={loading ? 'animate-spin' : ''} />
                {loading ? 'Checking...' : 'Check now'}
              </button>
              <button
                type="button"
                onClick={() => { setText(SAMPLE); setResult(null); setDismissed(new Set()); }}
                className="px-3 py-2 text-xs font-semibold text-indigo-600 border border-slate-300 rounded-lg bg-white"
              >
                Sample
              </button>
            </div>
          </div>
        </div>
      </div>

      {error && (
        <div className="mb-6 bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl p-4 flex items-center gap-2">
          <AlertTriangle size={16} className="shrink-0" /> <span>{error}</span>
        </div>
      )}

      {result?.engines?.languagetool === 'unavailable' && (
        <div className="mb-4 flex items-start gap-2 text-[11px] text-slate-500 bg-slate-50 border border-slate-200 rounded-lg p-3">
          <Info size={14} className="shrink-0 mt-0.5 text-slate-400" />
          <span>LanguageTool is not installed on the server, so checks use the built-in rules{result.mode === 'full' ? ' and the AI pass' : ''}. Install it for broader coverage.</span>
        </div>
      )}
      {result?.engines?.llm === 'failed' && (
        <div className="mb-4 flex items-start gap-2 text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-lg p-3">
          <AlertTriangle size={14} className="shrink-0 mt-0.5" />
          <span>The AI pass failed (provider error or rate limit), so only rule-based results are shown. Try again shortly.</span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6 mb-8">
        {/* Editor */}
        <div className="lg:col-span-3 flex flex-col bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
          <div className="flex items-center justify-between px-4 py-3 bg-slate-50 border-b border-slate-200">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-600">Your text</span>
            <div className="flex items-center gap-3 text-xs text-slate-500">
              <span>{result?.wordCount ?? (text.trim() ? text.trim().split(/\s+/).length : 0)} words</span>
              <button onClick={handleCopy} disabled={!text} className="flex items-center gap-1 font-medium text-slate-600 hover:text-slate-900 disabled:opacity-40">
                {copied ? <Check size={14} className="text-emerald-600" /> : <Copy size={14} />}
                {copied ? 'Copied' : 'Copy'}
              </button>
            </div>
          </div>

          {/* Mirror technique: highlights live in a backdrop under a transparent textarea. */}
          <div className="relative h-[440px]">
            <div
              ref={backdropRef}
              aria-hidden="true"
              className={`absolute inset-0 overflow-hidden pointer-events-none text-transparent ${editorTypography}`}
            >
              {segments.map((seg, idx) =>
                seg.issue ? (
                  <mark
                    key={idx}
                    className={`rounded-sm text-transparent ${CATEGORY[seg.issue.category].mark} ${seg.issue.id === activeId ? 'ring-2 ring-indigo-500' : ''}`}
                  >
                    {seg.t}
                  </mark>
                ) : (
                  <span key={idx}>{seg.t}</span>
                )
              )}
              {'\n'}
            </div>
            <textarea
              ref={textareaRef}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onScroll={syncScroll}
              onClick={pickIssueAtCaret}
              onKeyUp={pickIssueAtCaret}
              maxLength={25000}
              spellCheck={false}
              placeholder="Type or paste your text here..."
              className={`absolute inset-0 w-full h-full resize-none overflow-y-auto bg-transparent text-slate-800 focus:outline-none ${editorTypography}`}
            />
          </div>
        </div>

        {/* Suggestions */}
        <div className="lg:col-span-2 flex flex-col bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
          <div className="px-4 py-3 bg-slate-50 border-b border-slate-200">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-600">
                Suggestions ({visibleIssues.length})
              </span>
              <button
                onClick={fixAllCorrectness}
                disabled={!fixableCount}
                className="text-[11px] font-bold text-indigo-600 hover:text-indigo-800 disabled:text-slate-300"
              >
                Fix all errors ({fixableCount})
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {[['all', 'All', visibleIssues.length], ...Object.entries(CATEGORY).map(([k, v]) => [k, v.label, counts[k]])].map(([k, label, n]) => (
                <button
                  key={k}
                  onClick={() => setFilter(k)}
                  className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border ${filter === k ? 'bg-indigo-600 text-white border-indigo-600' : 'bg-white text-slate-600 border-slate-300'}`}
                >
                  {label} {n}
                </button>
              ))}
            </div>
          </div>

          <div className="flex-1 max-h-[440px] overflow-y-auto divide-y divide-slate-100">
            {listedIssues.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-400">
                {!text.trim() ? 'Start writing to see suggestions.' : result ? 'No issues found here.' : 'Checking...'}
              </div>
            ) : (
              listedIssues.map((i) => (
                <div
                  key={i.id}
                  onClick={() => focusIssue(i)}
                  className={`p-3 cursor-pointer text-xs ${i.id === activeId ? 'bg-indigo-50/70' : 'hover:bg-slate-50'}`}
                >
                  <div className="flex items-center gap-2 mb-1.5">
                    <span className={`px-2 py-0.5 rounded-full border text-[10px] font-bold ${CATEGORY[i.category].chip}`}>
                      {CATEGORY[i.category].label}
                    </span>
                    <span className="text-[11px] text-slate-500">{i.type}</span>
                    {i.source === 'llm' && <span className="text-[10px] text-indigo-500 font-semibold">AI</span>}
                  </div>
                  {i.replacement != null ? (
                    <div className="font-mono text-[12px] mb-1">
                      <span className="line-through text-red-600 bg-red-50 px-1 rounded">{i.original.length > 60 ? `${i.original.slice(0, 60)}...` : i.original}</span>
                      <span className="mx-1.5 text-slate-400">→</span>
                      <span className="text-emerald-700 bg-emerald-50 px-1 rounded">{i.replacement === '' ? '(remove)' : i.replacement}</span>
                    </div>
                  ) : (
                    <div className="font-mono text-[12px] mb-1 text-slate-700 bg-slate-100 px-1 rounded inline-block max-w-full truncate">
                      {i.original.length > 70 ? `${i.original.slice(0, 70)}...` : i.original}
                    </div>
                  )}
                  <p className="text-slate-600 leading-snug">{i.message}</p>
                  <div className="flex gap-2 mt-2">
                    {i.replacement != null && (
                      <button
                        onClick={(e) => { e.stopPropagation(); applyMany([i]); }}
                        className="flex items-center gap-1 px-2.5 py-1 rounded-md bg-indigo-600 text-white font-semibold"
                      >
                        <Check size={12} /> Accept
                      </button>
                    )}
                    <button
                      onClick={(e) => { e.stopPropagation(); dismiss(i.id); }}
                      className="flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-300 text-slate-600 font-semibold bg-white"
                    >
                      <X size={12} /> Dismiss
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Tone & readability report */}
      {tr && (
        <div className="bg-white border border-slate-200 rounded-xl p-6 shadow-sm mb-8">
          <div className="flex flex-col md:flex-row md:items-center justify-between pb-4 border-b border-slate-200 gap-4 mb-5">
            <div>
              <h2 className="text-lg font-bold text-slate-800 flex items-center gap-2">
                <Gauge className="text-indigo-600" size={20} /> Tone report
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Target: <b>{tr.targetLabel}</b>. Reads as: <b>{tr.detectedLabel}</b>. This is a heuristic estimate, not a verdict.
              </p>
            </div>
            <div className="text-right">
              <span className="text-xs text-slate-500 block">Tone match</span>
              <span className="text-2xl font-black text-indigo-700">{tr.match === null ? '--' : `${tr.match}%`}</span>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-5">
            {['formality', 'confidence', 'warmth'].map((axis) => (
              <div key={axis} className="bg-slate-50 border border-slate-200 rounded-lg p-3">
                <div className="flex justify-between text-xs mb-2">
                  <span className="font-semibold text-slate-700 capitalize">{axis}</span>
                  <span className="text-slate-500">{Math.round(tr.scores[axis] * 100)} <span className="text-slate-400">/ target {Math.round(tr.targetScores[axis] * 100)}</span></span>
                </div>
                <div className="relative w-full bg-slate-200 h-2 rounded-full">
                  <div className="h-full bg-indigo-500 rounded-full transition-all" style={{ width: `${tr.scores[axis] * 100}%` }} />
                  <div className="absolute -top-1 w-0.5 h-4 bg-slate-800" style={{ left: `${tr.targetScores[axis] * 100}%` }} title="Target" />
                </div>
              </div>
            ))}
          </div>

          <ul className="text-xs text-slate-700 space-y-1.5 list-disc list-inside mb-4">
            {tr.messages.map((m, idx) => <li key={idx}>{m}</li>)}
          </ul>

          {result.readability?.fleschReadingEase != null && (
            <div className="flex flex-wrap gap-3 text-[11px] text-slate-500">
              <span className="px-2.5 py-1 rounded-md bg-slate-100">Flesch reading ease: <b>{result.readability.fleschReadingEase}</b></span>
              <span className="px-2.5 py-1 rounded-md bg-slate-100">Grade level: <b>{result.readability.fleschKincaidGrade}</b></span>
              <span className="px-2.5 py-1 rounded-md bg-slate-100">Avg sentence: <b>{result.readability.avgSentenceLength}</b> words</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
