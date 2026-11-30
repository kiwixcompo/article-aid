import React, { useState, useEffect } from 'react';
import {
  GraduationCap,
  Sparkles,
  RefreshCw,
  Copy,
  Check,
  X,
  BookOpen,
  HelpCircle,
  Lightbulb,
  Cpu,
  AlertTriangle,
  Globe2,
  ChevronDown,
  ChevronRight,
  Loader2,
  FileText,
} from 'lucide-react';
import { getPlainSummary, generatePlainSummary } from '../api/projects';

export default function PlainSummaryModal({
  isOpen,
  onClose,
  projectId,
  projectTitle,
}) {
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [summaryData, setSummaryData] = useState(null);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [expandedSectionIdx, setExpandedSectionIdx] = useState(0);

  useEffect(() => {
    if (!isOpen || !projectId) return;
    setLoading(true);
    setError('');
    getPlainSummary(projectId)
      .then((res) => {
        setSummaryData(res.data?.summary || null);
      })
      .catch((err) => {
        setError('Failed to load plain-English summary. Click Regenerate to build it.');
      })
      .finally(() => {
        setLoading(false);
      });
  }, [isOpen, projectId]);

  const handleRegenerate = async () => {
    setGenerating(true);
    setError('');
    try {
      const llmRaw = localStorage.getItem('articleaid_llm');
      const llm = llmRaw ? JSON.parse(llmRaw) : { provider: 'groq' };
      const key = localStorage.getItem(`articleaid_key_${llm.provider}`) || '';

      const res = await generatePlainSummary(projectId, {
        provider: llm.provider || 'groq',
        model: llm.model || null,
        api_key: key || null,
      });
      setSummaryData(res.data?.summary || null);
    } catch (err) {
      setError('Generation failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setGenerating(false);
    }
  };

  const handleCopy = () => {
    if (!summaryData) return;
    const text = `
=== ${summaryData.headline || projectTitle} ===
[10th-Grade Plain English Explainer — No Stone Left Unturned]

1. THE BIG PICTURE:
${summaryData.big_picture || ''}

2. HOW IT WORKS (THE EXPERIMENTS IN PLAIN ENGLISH):
${summaryData.how_it_works || ''}

3. KEY FINDINGS (WHAT THE NUMBERS MEAN):
${summaryData.key_findings || ''}

4. THE PLOT TWISTS & LIMITATIONS:
${summaryData.plot_twists_limitations || ''}

5. REAL-WORLD IMPACT:
${summaryData.real_world_impact || ''}

6. SECTION-BY-SECTION CHEAT SHEET:
${(summaryData.section_breakdown || [])
  .map((s) => `• ${s.section_name}: ${s.summary} (Takeaway: ${s.takeaway})`)
  .join('\n\n')}
`.trim();

    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-3 sm:p-5 overflow-y-auto">
      <div className="bg-white rounded-2xl max-w-4xl w-full max-h-[92vh] flex flex-col shadow-2xl border border-gray-200 overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* Header Bar */}
        <div className="px-5 py-4 bg-gradient-to-r from-indigo-900 via-slate-900 to-indigo-950 text-white flex items-center justify-between shrink-0">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-indigo-500/20 text-indigo-300 border border-indigo-400/30 shrink-0">
              <GraduationCap size={22} />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base sm:text-lg font-bold text-white tracking-tight">
                  10th-Grade Plain English Explainer
                </h2>
                <span className="text-[10px] bg-emerald-500/20 text-emerald-300 border border-emerald-400/30 px-2 py-0.5 rounded-full font-semibold">
                  No Stone Left Unturned
                </span>
              </div>
              <p className="text-xs text-indigo-200/80 truncate max-w-lg">
                Complete, jargon-free overview of "{projectTitle}" for students, journalists & authors
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleCopy}
              disabled={!summaryData || loading}
              className="p-1.5 sm:px-3 sm:py-1.5 rounded-lg text-xs font-semibold bg-white/10 hover:bg-white/20 text-white transition flex items-center gap-1.5 border border-white/10 disabled:opacity-50"
              title="Copy plain-English summary"
            >
              {copied ? <Check size={13} className="text-emerald-400" /> : <Copy size={13} />}
              <span className="hidden sm:inline">{copied ? 'Copied' : 'Copy Summary'}</span>
            </button>

            <button
              onClick={handleRegenerate}
              disabled={generating || loading}
              className="p-1.5 sm:px-3 sm:py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white transition flex items-center gap-1.5 shadow-xs disabled:opacity-50"
              title="Regenerate summary with active AI model"
            >
              <RefreshCw size={13} className={generating ? 'animate-spin' : ''} />
              <span className="hidden sm:inline">{generating ? 'Generating…' : 'Regenerate'}</span>
            </button>

            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition"
              title="Close Explainer"
            >
              <X size={18} />
            </button>
          </div>
        </div>

        {/* Readability Meter Bar */}
        {summaryData?.metrics && (
          <div className="bg-slate-100/90 border-b border-gray-200 px-5 py-2 flex flex-wrap items-center justify-between text-xs text-gray-700 gap-2 shrink-0">
            <div className="flex items-center gap-4">
              <span className="flex items-center gap-1.5 font-semibold text-slate-800">
                <Lightbulb size={13} className="text-amber-500" />
                Reading Level: <strong className="text-indigo-700">{summaryData.metrics.level_label || 'Grade 10'}</strong>
              </span>
              <span className="text-gray-400">•</span>
              <span className="text-gray-600">
                Reading Ease: <strong>{summaryData.metrics.reading_ease}/100</strong> (Easy & Engaging)
              </span>
              <span className="text-gray-400">•</span>
              <span className="text-gray-600">
                Est. Read Time: <strong>~{summaryData.metrics.reading_minutes || 3} min</strong>
              </span>
            </div>

            <span className="text-[11px] text-gray-500 italic">
              Generated with: {summaryData.generated_with || 'Plain-English Engine'}
            </span>
          </div>
        )}

        {/* Modal Scrollable Body */}
        <div className="flex-1 overflow-y-auto p-5 sm:p-7 space-y-6 bg-slate-50/50">
          {loading && (
            <div className="flex flex-col items-center justify-center py-20 text-gray-500 space-y-3">
              <Loader2 size={32} className="animate-spin text-indigo-600" />
              <p className="text-sm font-semibold text-gray-700">
                Synthesizing comprehensive 10th-grade explainer…
              </p>
              <p className="text-xs text-gray-400 max-w-sm text-center">
                Translating academic jargon, statistical tables, and methodology into clear everyday concepts with zero stones left unturned.
              </p>
            </div>
          )}

          {error && !loading && (
            <div className="p-4 bg-red-50 border border-red-200 rounded-xl text-red-700 text-xs flex items-center justify-between">
              <span>{error}</span>
              <button
                onClick={handleRegenerate}
                className="font-bold underline text-red-800 hover:text-red-900"
              >
                Retry Now
              </button>
            </div>
          )}

          {!loading && summaryData && (
            <>
              {/* Big Headline */}
              <div className="bg-white p-5 rounded-2xl border border-indigo-100 shadow-2xs">
                <span className="text-[10px] font-bold uppercase tracking-wider text-indigo-600 bg-indigo-50 px-2.5 py-1 rounded-full mb-2 inline-block">
                  High School Student & Author Cheat Sheet
                </span>
                <h3 className="text-xl sm:text-2xl font-black text-gray-900 tracking-tight leading-snug">
                  {summaryData.headline || projectTitle}
                </h3>
              </div>

              {/* 5 Core Pillars Grid */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {/* 1. The Big Picture */}
                <div className="bg-white p-5 rounded-2xl border border-gray-200 shadow-2xs space-y-2">
                  <div className="flex items-center gap-2 text-indigo-600 font-bold text-sm">
                    <Globe2 size={16} />
                    <h4>1. The Big Picture (Why This Matters)</h4>
                  </div>
                  <p className="text-gray-700 text-xs leading-relaxed font-sans">
                    {summaryData.big_picture}
                  </p>
                </div>

                {/* 2. How It Works */}
                <div className="bg-white p-5 rounded-2xl border border-gray-200 shadow-2xs space-y-2">
                  <div className="flex items-center gap-2 text-blue-600 font-bold text-sm">
                    <Cpu size={16} />
                    <h4>2. How It Works (The Experiments in Plain English)</h4>
                  </div>
                  <p className="text-gray-700 text-xs leading-relaxed font-sans">
                    {summaryData.how_it_works}
                  </p>
                </div>

                {/* 3. Key Findings */}
                <div className="bg-white p-5 rounded-2xl border border-gray-200 shadow-2xs space-y-2">
                  <div className="flex items-center gap-2 text-emerald-600 font-bold text-sm">
                    <Lightbulb size={16} />
                    <h4>3. The Big Discoveries (What the Numbers Mean)</h4>
                  </div>
                  <p className="text-gray-700 text-xs leading-relaxed font-sans">
                    {summaryData.key_findings}
                  </p>
                </div>

                {/* 4. Plot Twists & Limitations */}
                <div className="bg-white p-5 rounded-2xl border border-gray-200 shadow-2xs space-y-2">
                  <div className="flex items-center gap-2 text-amber-600 font-bold text-sm">
                    <AlertTriangle size={16} />
                    <h4>4. The Catch & Limitations (What's Still Uncertain)</h4>
                  </div>
                  <p className="text-gray-700 text-xs leading-relaxed font-sans">
                    {summaryData.plot_twists_limitations}
                  </p>
                </div>
              </div>

              {/* 5. Real-World Impact Banner */}
              <div className="bg-gradient-to-br from-indigo-50 to-purple-50 p-5 rounded-2xl border border-indigo-100 shadow-2xs space-y-2">
                <div className="flex items-center gap-2 text-indigo-900 font-bold text-sm">
                  <Sparkles size={16} className="text-indigo-600" />
                  <h4>5. Real-World Impact: What Changes Tomorrow?</h4>
                </div>
                <p className="text-gray-800 text-xs leading-relaxed font-sans">
                  {summaryData.real_world_impact}
                </p>
              </div>

              {/* 6. Section-by-Section "Cheat Sheet" */}
              <div className="bg-white p-5 rounded-2xl border border-gray-200 shadow-2xs space-y-3">
                <div className="flex items-center justify-between border-b border-gray-100 pb-2">
                  <div className="flex items-center gap-2 text-gray-900 font-bold text-sm">
                    <BookOpen size={16} className="text-indigo-600" />
                    <h4>6. Section-by-Section "Cheat Sheet" (Chronological Breakdown)</h4>
                  </div>
                  <span className="text-[11px] text-gray-500">
                    {summaryData.section_breakdown?.length || 0} sections summarized
                  </span>
                </div>

                <p className="text-xs text-gray-500">
                  Click any section below to see what the author argued, tested, or proved in simple words:
                </p>

                <div className="space-y-2">
                  {(summaryData.section_breakdown || []).map((sec, idx) => {
                    const isExpanded = expandedSectionIdx === idx;
                    return (
                      <div
                        key={idx}
                        className="border border-gray-200/90 rounded-xl overflow-hidden transition"
                      >
                        <button
                          onClick={() => setExpandedSectionIdx(isExpanded ? null : idx)}
                          className={`w-full px-4 py-2.5 flex items-center justify-between text-left transition ${
                            isExpanded ? 'bg-indigo-50/70 text-indigo-900 font-bold' : 'bg-gray-50 hover:bg-gray-100 text-gray-800 font-medium'
                          }`}
                        >
                          <span className="text-xs flex items-center gap-2">
                            <span className="w-5 h-5 rounded-full bg-indigo-100 text-indigo-700 flex items-center justify-center text-[10px] font-bold">
                              {idx + 1}
                            </span>
                            {sec.section_name}
                          </span>
                          {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                        </button>

                        {isExpanded && (
                          <div className="p-4 bg-white space-y-2 text-xs border-t border-gray-100 animate-in fade-in duration-100 font-sans">
                            <p className="text-gray-700 leading-relaxed">{sec.summary}</p>
                            {sec.takeaway && (
                              <div className="p-2.5 bg-indigo-50/60 rounded-lg text-indigo-900 border border-indigo-100 flex items-start gap-2">
                                <strong className="text-indigo-700 shrink-0 text-[11px]">Big Takeaway:</strong>
                                <span className="text-[11px]">{sec.takeaway}</span>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-5 py-3 border-t border-gray-200 bg-white flex items-center justify-between shrink-0">
          <span className="text-[11px] text-gray-500">
            Use this explainer to double-check that your paper's logical flow makes intuitive sense from beginning to end.
          </span>
          <button
            onClick={onClose}
            className="px-4 py-2 bg-slate-900 hover:bg-slate-800 text-white rounded-xl text-xs font-semibold shadow-xs transition"
          >
            Close Explainer
          </button>
        </div>
      </div>
    </div>
  );
}
