import React, { useEffect, useState } from 'react';
import {
  Check,
  Cpu,
  FileSearch,
  Loader2,
  ScanEye,
  ShieldCheck,
  Sparkles,
  Square,
  Wand2,
} from 'lucide-react';

const PHASE_STEPS = [
  { id: 'protect', label: 'Protect', icon: ShieldCheck },
  { id: 'distill', label: 'Distill', icon: FileSearch },
  { id: 'draft', label: 'Rewrite', icon: Wand2 },
  { id: 'surrogate', label: 'AI Audit', icon: Cpu },
  { id: 'zerogpt', label: 'ZeroGPT', icon: ScanEye },
];

const PHASE_ORDER = {
  protect: 0,
  distill: 1,
  draft: 2,
  surrogate: 3,
  zerogpt: 4,
  finalize: 5,
};

/**
 * Engaging live progress bar that reflects real backend humanization state
 * (protection, distillation, multi-strategy rewriting, local ONNX surrogate ranking,
 * and closed-loop ZeroGPT verification) across light and dark panels.
 */
export default function HumanizeProgressBar({
  active = false,
  progress = null,
  variant = 'light',
  verifyZeroGpt = true,
  batchProgress = null,
  compact = false,
  onCancel = null,
  className = '',
}) {
  const [liveClock, setLiveClock] = useState(0);
  const [stopping, setStopping] = useState(false);

  useEffect(() => {
    if (!active) {
      setStopping(false);
      return undefined;
    }
    const t0 = Date.now();
    setLiveClock(0);
    setStopping(false);
    const timer = setInterval(() => {
      setLiveClock(((Date.now() - t0) / 1000).toFixed(1));
    }, 150);
    return () => clearInterval(timer);
  }, [active]);

  if (!active && !progress) return null;

  const isDark = variant === 'dark';
  const pct = Math.max(2, Math.min(100, Math.round(progress?.percent ?? 4)));
  const status = progress?.status || (active ? 'running' : 'completed');
  const stage = progress?.stage || 'Initializing humanization pipeline...';
  const detail = progress?.detail || 'Preparing text protection and model routing...';
  const phase = progress?.phase || 'protect';
  const currentPhaseIdx = PHASE_ORDER[phase] ?? 0;
  const metrics = progress?.metrics || {};
  const history = Array.isArray(progress?.history) ? progress.history : [];
  const elapsedLabel =
    status === 'running'
      ? `${progress?.elapsed_s && progress.elapsed_s > Number(liveClock) ? progress.elapsed_s.toFixed(1) : liveClock}s`
      : `${progress?.elapsed_s ?? liveClock}s`;

  const visibleSteps = verifyZeroGpt
    ? PHASE_STEPS
    : PHASE_STEPS.map((s) => (s.id === 'zerogpt' ? { ...s, label: 'Finalize', icon: Sparkles } : s));

  const recentMilestones = history
    .filter((item) => item?.stage && item.stage !== stage)
    .slice(-3);

  const wrapperCls = isDark
    ? 'bg-slate-900/95 border border-indigo-500/40 text-slate-100 shadow-lg'
    : 'bg-gradient-to-br from-indigo-50/90 via-white to-purple-50/80 border border-indigo-200/90 text-slate-900 shadow-sm';

  const trackCls = isDark ? 'bg-slate-800 border border-slate-700/80' : 'bg-slate-200/80 border border-indigo-100';
  const fillCls =
    status === 'completed'
      ? 'bg-gradient-to-r from-emerald-500 to-teal-500'
      : 'bg-gradient-to-r from-indigo-600 via-purple-500 to-emerald-500 kiwix-progress-shimmer';

  return (
    <div
      role="status"
      aria-live="polite"
      className={`rounded-xl ${compact ? 'p-3' : 'p-4'} space-y-3 transition-all ${wrapperCls} ${className}`}
    >
      {/* Optional multi-section manuscript outer context */}
      {batchProgress && batchProgress.total > 0 && (
        <div
          className={`flex items-center justify-between text-[11px] pb-2 border-b ${
            isDark ? 'border-slate-800 text-indigo-300' : 'border-indigo-100 text-indigo-700'
          }`}
        >
          <span className="font-semibold flex items-center gap-1.5 truncate">
            <Sparkles size={12} className="shrink-0 text-purple-400" />
            <span className="truncate">
              Manuscript Section {batchProgress.current} of {batchProgress.total}: {batchProgress.currentName || 'Processing'}
            </span>
          </span>
          <span className="font-mono font-bold shrink-0 ml-2">
            {batchProgress.current}/{batchProgress.total}
          </span>
        </div>
      )}

      {/* Header Row: Active State + Elapsed + Percent */}
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2.5 min-w-0">
          <div
            className={`mt-0.5 w-7 h-7 rounded-lg flex items-center justify-center shrink-0 ${
              status === 'completed'
                ? isDark
                  ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                  : 'bg-emerald-100 text-emerald-700 border border-emerald-200'
                : isDark
                ? 'bg-indigo-500/20 text-indigo-300 border border-indigo-500/40'
                : 'bg-indigo-100 text-indigo-700 border border-indigo-200'
            }`}
          >
            {status === 'completed' ? (
              <Check size={14} strokeWidth={2.6} />
            ) : (
              <Loader2 size={14} className="animate-spin" />
            )}
          </div>
          <div className="min-w-0">
            <div className={`text-xs font-bold leading-snug ${isDark ? 'text-white' : 'text-slate-900'}`}>
              {stage}
            </div>
            <div className={`text-[11px] mt-0.5 leading-snug ${isDark ? 'text-slate-300' : 'text-slate-600'}`}>
              {detail}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {status === 'running' && onCancel && progress?.job_id && (
            <button
              type="button"
              disabled={stopping || progress?.cancelled}
              onClick={() => {
                setStopping(true);
                onCancel(progress.job_id);
              }}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-bold border transition disabled:opacity-50 ${
                isDark
                  ? 'bg-rose-950/70 text-rose-200 border-rose-700 hover:bg-rose-900'
                  : 'bg-rose-50 text-rose-700 border-rose-200 hover:bg-rose-100'
              }`}
              title="Stop iterating cleanly and keep the best result achieved so far"
            >
              <Square size={9} className="fill-current" />
              <span>{stopping || progress?.cancelled ? 'Stopping...' : 'Stop & Keep Best'}</span>
            </button>
          )}
          <span
            className={`text-[10.5px] font-mono px-2 py-0.5 rounded-full border ${
              isDark
                ? 'bg-slate-800 text-slate-300 border-slate-700'
                : 'bg-white text-slate-600 border-slate-200'
            }`}
          >
            {elapsedLabel}
          </span>
          <span
            className={`text-sm font-black font-mono tabular-nums ${
              status === 'completed'
                ? isDark
                  ? 'text-emerald-300'
                  : 'text-emerald-600'
                : isDark
                ? 'text-indigo-300'
                : 'text-indigo-700'
            }`}
          >
            {pct}%
          </span>
        </div>
      </div>

      {/* Main Progress Track */}
      <div className={`w-full h-3 rounded-full overflow-hidden ${trackCls}`}>
        <div
          className={`h-full rounded-full transition-all duration-500 ease-out ${fillCls}`}
          style={{ width: `${pct}%` }}
        />
      </div>

      {/* Pipeline Phase Stepper */}
      <div className="grid grid-cols-5 gap-1.5">
        {visibleSteps.map((step, idx) => {
          const Icon = step.icon;
          const isDone = status === 'completed' || currentPhaseIdx > idx;
          const isCurrent = status === 'running' && currentPhaseIdx === idx;
          return (
            <div
              key={step.id}
              className={`flex items-center justify-center gap-1 px-1.5 py-1 rounded-lg text-[10px] font-semibold border transition-all ${
                isDone
                  ? isDark
                    ? 'bg-emerald-950/70 text-emerald-300 border-emerald-700/70'
                    : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                  : isCurrent
                  ? isDark
                    ? 'bg-indigo-600/30 text-indigo-200 border-indigo-400 shadow-xs animate-pulse'
                    : 'bg-indigo-600 text-white border-indigo-600 shadow-xs'
                  : isDark
                  ? 'bg-slate-800/70 text-slate-500 border-slate-800'
                  : 'bg-white/80 text-slate-400 border-slate-200/80'
              }`}
            >
              {isDone ? (
                <Check size={10} className="shrink-0" strokeWidth={2.7} />
              ) : (
                <Icon size={10} className={`shrink-0 ${isCurrent ? 'animate-pulse' : ''}`} />
              )}
              <span className="truncate">{step.label}</span>
            </div>
          );
        })}
      </div>

      {/* Live Metric Chips from Backend Telemetry */}
      {(metrics.protectedCount != null ||
        metrics.backbone ||
        metrics.baselineRisk != null ||
        metrics.surrogatePercent != null ||
        metrics.similarity != null ||
        metrics.zerogptPercent != null) && (
        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
          {metrics.protectedCount != null && (
            <span
              className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                isDark
                  ? 'bg-slate-800 text-emerald-300 border-slate-700'
                  : 'bg-emerald-50 text-emerald-800 border-emerald-200'
              }`}
            >
              Locked: {metrics.protectedCount}
            </span>
          )}
          {metrics.backbone && (
            <span
              className={`text-[10px] font-mono px-2 py-0.5 rounded-full border truncate max-w-[220px] ${
                isDark
                  ? 'bg-slate-800 text-indigo-300 border-slate-700'
                  : 'bg-indigo-50 text-indigo-800 border-indigo-200'
              }`}
            >
              {metrics.backbone}
            </span>
          )}
          {metrics.surrogatePercent != null && (
            <span
              className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                metrics.surrogatePercent <= 35
                  ? isDark
                    ? 'bg-emerald-950 text-emerald-300 border-emerald-700'
                    : 'bg-emerald-50 text-emerald-800 border-emerald-200'
                  : isDark
                  ? 'bg-slate-800 text-amber-300 border-slate-700'
                  : 'bg-amber-50 text-amber-800 border-amber-200'
              }`}
            >
              ONNX Risk: {metrics.surrogatePercent}%
            </span>
          )}
          {metrics.similarity != null && (
            <span
              className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                isDark
                  ? 'bg-slate-800 text-sky-300 border-slate-700'
                  : 'bg-sky-50 text-sky-800 border-sky-200'
              }`}
            >
              Meaning: {metrics.similarity}%
            </span>
          )}
          {metrics.zerogptPercent != null && (
            <span
              className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                metrics.zerogptPercent <= 20
                  ? isDark
                    ? 'bg-emerald-950 text-emerald-300 border-emerald-700'
                    : 'bg-emerald-100 text-emerald-800 border-emerald-300'
                  : isDark
                  ? 'bg-slate-800 text-amber-300 border-slate-700'
                  : 'bg-amber-100 text-amber-900 border-amber-300'
              }`}
            >
              ZeroGPT: {metrics.zerogptPercent}% AI
            </span>
          )}
        </div>
      )}

      {/* Recent Stage Log Ticker */}
      {!compact && recentMilestones.length > 0 && (
        <div
          className={`text-[10px] pt-1.5 border-t space-y-0.5 ${
            isDark ? 'border-slate-800 text-slate-400' : 'border-indigo-100/80 text-slate-500'
          }`}
        >
          {recentMilestones.map((item, i) => (
            <div key={`${item.percent}-${i}`} className="flex items-center justify-between gap-2 truncate">
              <span className="truncate flex items-center gap-1">
                <Check size={9} className="text-emerald-500 shrink-0" />
                <span className="truncate">{item.stage}</span>
              </span>
              <span className="font-mono text-[9.5px] opacity-75 shrink-0">{item.at_s}s</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
