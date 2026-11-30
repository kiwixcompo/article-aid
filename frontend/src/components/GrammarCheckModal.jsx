import React, { useState } from 'react';
import {
  X,
  CheckCircle2,
  AlertCircle,
  Sparkles,
  ArrowRight,
  Copy,
  Check,
  ShieldCheck,
  BookCheck,
} from 'lucide-react';

export default function GrammarCheckModal({
  isOpen,
  onClose,
  originalText,
  grammarReport,
  onApplyCorrection,
}) {
  const [copied, setCopied] = useState(false);
  const [activeTab, setActiveTab] = useState('issues'); // 'issues' | 'preview'

  if (!isOpen || !grammarReport) return null;

  const { corrected_text, issues = [], issues_count = 0, grammar_score = 100 } = grammarReport;

  const handleCopyCorrected = () => {
    navigator.clipboard.writeText(corrected_text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const getTypeBadge = (type) => {
    switch (type?.toLowerCase()) {
      case 'spelling':
        return 'bg-purple-100 text-purple-800 border-purple-200';
      case 'punctuation':
        return 'bg-amber-100 text-amber-800 border-amber-200';
      case 'clarity':
        return 'bg-emerald-100 text-emerald-800 border-emerald-200';
      default:
        return 'bg-blue-100 text-blue-800 border-blue-200';
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4 animate-in fade-in duration-200">
      <div className="bg-white rounded-2xl w-full max-w-2xl max-h-[90vh] shadow-2xl border border-gray-200 flex flex-col overflow-hidden">
        {/* Header */}
        <div className="p-4 border-b border-gray-200 bg-gray-50 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center shrink-0">
              <BookCheck size={17} />
            </div>
            <div>
              <h3 className="font-bold text-gray-900 text-sm flex items-center gap-2">
                <span>Grammar & Auto-Correction</span>
                <span className="text-[11px] bg-emerald-100 text-emerald-800 font-semibold px-2 py-0.5 rounded-full">
                  Score: {grammar_score}/100
                </span>
              </h3>
              <p className="text-[11px] text-gray-500">
                {issues_count > 0
                  ? `${issues_count} issue${issues_count > 1 ? 's' : ''} detected & corrected`
                  : 'No grammatical errors found. Prose is clean.'}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600 p-1.5 rounded-lg hover:bg-gray-200 transition"
          >
            <X size={17} />
          </button>
        </div>

        {/* Tab switcher */}
        <div className="flex border-b border-gray-200 px-5 pt-2 gap-4 text-xs font-semibold">
          <button
            onClick={() => setActiveTab('issues')}
            className={`pb-2 border-b-2 transition ${
              activeTab === 'issues'
                ? 'border-indigo-600 text-indigo-600'
                : 'border-transparent text-gray-500 hover:text-gray-800'
            }`}
          >
            Itemized Corrections ({issues_count})
          </button>
          <button
            onClick={() => setActiveTab('preview')}
            className={`pb-2 border-b-2 transition ${
              activeTab === 'preview'
                ? 'border-indigo-600 text-indigo-600'
                : 'border-transparent text-gray-500 hover:text-gray-800'
            }`}
          >
            Full Corrected Text Preview
          </button>
        </div>

        {/* Body */}
        <div className="p-5 overflow-y-auto space-y-3 flex-1 text-xs">
          {activeTab === 'issues' && (
            <>
              {issues.length === 0 ? (
                <div className="text-center py-8 text-gray-500 space-y-2">
                  <CheckCircle2 size={32} className="mx-auto text-emerald-500" />
                  <p className="font-semibold text-gray-800">Flawless Academic Grammar</p>
                  <p className="text-[11px] text-gray-400">
                    No spelling, agreement, punctuation, or clarity issues found in this section.
                  </p>
                </div>
              ) : (
                issues.map((issue, idx) => (
                  <div
                    key={issue.id || idx}
                    className="p-3 bg-gray-50/80 border border-gray-200 rounded-xl space-y-2 hover:border-indigo-200 transition"
                  >
                    <div className="flex items-center justify-between">
                      <span
                        className={`text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full border ${getTypeBadge(
                          issue.type
                        )}`}
                      >
                        {issue.type || 'Grammar'}
                      </span>
                      <span className="text-gray-400 text-[10px]">Correction #{idx + 1}</span>
                    </div>

                    {/* Diff view */}
                    <div className="flex items-center gap-2 flex-wrap text-xs pt-0.5">
                      <span className="line-through text-red-600 bg-red-50 border border-red-200 px-2 py-0.5 rounded font-mono text-[11px]">
                        {issue.original}
                      </span>
                      <ArrowRight size={12} className="text-gray-400 shrink-0" />
                      <span className="font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded font-mono text-[11px]">
                        {issue.corrected}
                      </span>
                    </div>

                    {/* Explanation */}
                    <p className="text-gray-600 text-[11px] leading-relaxed pt-1 border-t border-gray-200/60">
                      💡 {issue.explanation}
                    </p>
                  </div>
                ))
              )}
            </>
          )}

          {activeTab === 'preview' && (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-gray-500 text-[11px]">
                <span>Complete text with all corrections applied:</span>
                <button
                  onClick={handleCopyCorrected}
                  className="flex items-center gap-1 text-indigo-600 hover:text-indigo-800 font-medium"
                >
                  {copied ? <Check size={12} /> : <Copy size={12} />}
                  <span>{copied ? 'Copied!' : 'Copy Text'}</span>
                </button>
              </div>
              <div className="p-4 bg-gray-50 border border-gray-200 rounded-xl text-xs text-gray-800 leading-relaxed max-h-72 overflow-y-auto">
                {corrected_text}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="p-4 border-t border-gray-200 bg-gray-50 flex items-center justify-between">
          <button
            onClick={onClose}
            className="text-gray-600 hover:text-gray-800 font-medium text-xs px-3 py-1.5"
          >
            Cancel
          </button>

          <div className="flex items-center gap-2">
            <button
              onClick={() => onApplyCorrection(corrected_text)}
              className="flex items-center gap-1.5 bg-indigo-600 hover:bg-indigo-500 text-white text-xs px-4 py-2 rounded-lg font-semibold shadow-xs transition"
            >
              <CheckCircle2 size={13} />
              <span>Auto-Correct All ({issues_count} fixes)</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
