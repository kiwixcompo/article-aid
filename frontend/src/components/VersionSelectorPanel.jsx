import React, { useState, useMemo } from 'react';
import { ArrowUpDown, Award, CheckCircle2, Loader2, ScanEye, Sparkles } from 'lucide-react';
import { checkZeroGPT } from '../api/humanize';

/**
 * Interactive post-humanization version selector & ZeroGPT batch scorer.
 * Lets users inspect all generated strategy/iteration drafts, run ZeroGPT
 * across unverified drafts, and apply the lowest-AI-score draft.
 */
export default function VersionSelectorPanel({
  versions = [],
  selectedIndex = 0,
  onSelectVersion,
  onVersionsUpdated,
  compact = false,
}) {
  const [scoringAll, setScoringAll] = useState(false);
  const [scoringIdx, setScoringIdx] = useState(null);
  const [scoreErr, setScoreErr] = useState('');
  const [sortByLeastAi, setSortByLeastAi] = useState(false);

  // Recompute dynamic best index based on live ZeroGPT ai_percent first, then surrogate risk
  const computedBestIdx = useMemo(() => {
    if (!Array.isArray(versions) || versions.length === 0) return 0;
    let bestI = 0;
    let bestTuple = [9999, 9999, 0];
    versions.forEach((v, idx) => {
      const ai = typeof v?.ai_percent === 'number' ? v.ai_percent : 9999;
      const risk = typeof v?.surrogate_risk_percent === 'number' ? v.surrogate_risk_percent : 9999;
      const cur = [ai, risk, idx];
      if (
        cur[0] < bestTuple[0] ||
        (cur[0] === bestTuple[0] && cur[1] < bestTuple[1])
      ) {
        bestTuple = cur;
        bestI = idx;
      }
    });
    return bestI;
  }, [versions]);

  if (!Array.isArray(versions) || versions.length === 0) {
    return null;
  }

  const scoreSingleVersion = async (idx, currentList) => {
    const item = currentList[idx];
    if (!item?.text?.trim()) return currentList;
    setScoringIdx(idx);
    try {
      const res = await checkZeroGPT(item.text);
      const data = res?.data || {};
      const ok = data.ok === true && typeof data.fake_percentage === 'number';
      const next = currentList.map((v, i) =>
        i === idx
          ? {
              ...v,
              ai_percent: ok ? data.fake_percentage : v.ai_percent,
              verified: ok ? true : v.verified,
              flagged_count: ok ? (data.flagged_sentences || []).length : v.flagged_count,
              zerogpt: { ...data, checked_at: Math.floor(Date.now() / 1000) },
            }
          : v
      );
      onVersionsUpdated?.(next);
      return next;
    } catch (err) {
      setScoreErr(err?.response?.data?.detail || err?.message || 'ZeroGPT check failed');
      return currentList;
    } finally {
      setScoringIdx(null);
    }
  };

  const handleScoreAllVersions = async () => {
    if (scoringAll) return;
    setScoreErr('');
    setScoringAll(true);
    let working = [...versions];
    let bestSeenIdx = computedBestIdx;
    try {
      for (let i = 0; i < working.length; i += 1) {
        if (working[i]?.verified && typeof working[i]?.ai_percent === 'number') {
          continue;
        }
        working = await scoreSingleVersion(i, working);
      }
      // Mark best pick dynamically after all versions are checked
      let minAi = 9999;
      let minRisk = 9999;
      working.forEach((v, idx) => {
        const ai = typeof v?.ai_percent === 'number' ? v.ai_percent : 9999;
        const rk = typeof v?.surrogate_risk_percent === 'number' ? v.surrogate_risk_percent : 9999;
        if (ai < minAi || (ai === minAi && rk < minRisk)) {
          minAi = ai;
          minRisk = rk;
          bestSeenIdx = idx;
        }
      });
      const finalized = working.map((v, idx) => ({ ...v, is_best_pick: idx === bestSeenIdx }));
      onVersionsUpdated?.(finalized);
      if (finalized[bestSeenIdx]) {
        onSelectVersion?.(finalized[bestSeenIdx], bestSeenIdx);
      }
    } finally {
      setScoringAll(false);
      setScoringIdx(null);
    }
  };

  const indexedVersions = useMemo(() => {
    const mapped = (Array.isArray(versions) ? versions : []).map((ver, origIdx) => ({
      ver,
      origIdx,
    }));
    if (!sortByLeastAi) return mapped;
    return [...mapped].sort((a, b) => {
      const aiA = typeof a.ver?.ai_percent === 'number' ? a.ver.ai_percent : 9999;
      const aiB = typeof b.ver?.ai_percent === 'number' ? b.ver.ai_percent : 9999;
      if (aiA !== aiB) return aiA - aiB;
      const riskA = typeof a.ver?.surrogate_risk_percent === 'number' ? a.ver.surrogate_risk_percent : 9999;
      const riskB = typeof b.ver?.surrogate_risk_percent === 'number' ? b.ver.surrogate_risk_percent : 9999;
      if (riskA !== riskB) return riskA - riskB;
      return a.origIdx - b.origIdx;
    });
  }, [versions, sortByLeastAi]);

  const hasUnscored = versions.some((v) => !(v?.verified && typeof v?.ai_percent === 'number'));
  const bestVer = versions[computedBestIdx];
  const bestAiLabel =
    typeof bestVer?.ai_percent === 'number' ? `${bestVer.ai_percent}%` : null;

  return (
    <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles size={14} className="text-indigo-600" />
          <span className="text-xs font-bold text-slate-800">
            Generated Versions ({versions.length}) · Pick or Compare AI Scores
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setSortByLeastAi((prev) => !prev)}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition ${
              sortByLeastAi
                ? 'bg-emerald-600 text-white border-emerald-600 shadow-2xs'
                : 'bg-white hover:bg-slate-100 text-slate-700 border-slate-300'
            }`}
            title="Sort versions from lowest AI % score to highest"
          >
            <ArrowUpDown size={12} />
            <span>{sortByLeastAi ? 'Sorted: Least AI %' : 'Sort: Least AI %'}</span>
          </button>

          {bestVer && (
            <button
              type="button"
              onClick={() => {
                setSortByLeastAi(true);
                onSelectVersion?.(bestVer, computedBestIdx);
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-amber-100 hover:bg-amber-200 text-amber-900 border border-amber-300 transition"
              title="Jump to and select the lowest AI-score version"
            >
              <Award size={12} />
              <span>Pick Best{bestAiLabel ? ` (${bestAiLabel})` : ''}</span>
            </button>
          )}

          <button
            type="button"
            onClick={handleScoreAllVersions}
            disabled={scoringAll}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white shadow-2xs transition"
          >
            {scoringAll ? <Loader2 size={12} className="animate-spin" /> : <ScanEye size={12} />}
            <span>
              {scoringAll
                ? `Scoring v${(scoringIdx ?? 0) + 1}/${versions.length}…`
                : hasUnscored
                ? 'Score All Versions (ZeroGPT)'
                : 'All Versions Scored'}
            </span>
          </button>
        </div>
      </div>

      {scoreErr && (
        <p className="text-[11px] text-rose-600 bg-rose-50 border border-rose-200 px-2.5 py-1 rounded-lg">
          {scoreErr}
        </p>
      )}

      <div
        className={`grid gap-2 overflow-y-auto pr-1 ${
          compact
            ? 'grid-cols-1 sm:grid-cols-2 max-h-48'
            : 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 max-h-64'
        }`}
      >
        {indexedVersions.map(({ ver, origIdx: idx }) => {
          const isSelected = idx === selectedIndex;
          const isBest = idx === computedBestIdx;
          const aiScore = typeof ver?.ai_percent === 'number' ? ver.ai_percent : null;
          const surrRisk = typeof ver?.surrogate_risk_percent === 'number' ? ver.surrogate_risk_percent : null;
          const isZero = aiScore === 0;
          const badgeClass =
            aiScore === null
              ? 'bg-slate-100 text-slate-600 border-slate-200'
              : aiScore <= 5
              ? 'bg-emerald-100 text-emerald-800 border-emerald-300'
              : aiScore < 25
              ? 'bg-amber-100 text-amber-800 border-amber-300'
              : 'bg-rose-100 text-rose-800 border-rose-300';

          return (
            <button
              key={ver.id || `${idx}-${ver.strategy}`}
              type="button"
              onClick={() => onSelectVersion?.(ver, idx)}
              className={`text-left p-2.5 rounded-xl border transition flex flex-col justify-between gap-1.5 ${
                isSelected
                  ? 'bg-white border-indigo-500 ring-2 ring-indigo-200 shadow-xs'
                  : 'bg-white/80 hover:bg-white border-slate-200 hover:border-indigo-300'
              }`}
            >
              <div className="flex items-start justify-between gap-1.5">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-[11px] font-bold text-slate-900 truncate">
                      v{idx + 1} · {ver.strategy?.replace(/_/g, ' ') || ver.label || 'Draft'}
                    </span>
                    {isBest && (
                      <span className="inline-flex items-center gap-0.5 text-[9.5px] font-bold px-1.5 py-0.5 rounded-full bg-amber-100 text-amber-800 border border-amber-300">
                        <Award size={9} /> Best
                      </span>
                    )}
                    {isSelected && (
                      <CheckCircle2 size={12} className="text-indigo-600 shrink-0" />
                    )}
                  </div>
                </div>

                <span className={`text-[10.5px] font-bold px-2 py-0.5 rounded-full border shrink-0 ${badgeClass}`}>
                  {scoringIdx === idx
                    ? 'Checking…'
                    : aiScore !== null
                    ? `${aiScore}% AI${isZero ? ' ✓' : ''}`
                    : 'Unscored'}
                </span>
              </div>

              <div className="flex items-center justify-between text-[10px] text-slate-500">
                <span>{ver.word_count || (ver.text ? ver.text.split(/\s+/).length : 0)} words</span>
                {surrRisk !== null && <span>ONNX Risk: {surrRisk}%</span>}
                {typeof ver?.flagged_count === 'number' && ver.verified && (
                  <span>{ver.flagged_count} flagged</span>
                )}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
