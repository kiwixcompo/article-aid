import React, { useState } from 'react';
import { ShieldCheck, KeyRound, Check, AlertTriangle } from 'lucide-react';

/**
 * Displays live ZeroGPT score alongside Undetectable AI's multi-detector breakdown
 * (when UNDETECTABLE_API_KEY is configured in backend/.env or local settings).
 */
export default function MultiDetectorPanel({
  zerogptReport = null,
  undetectableReport = null,
  onSaveUndetectableKey = null,
}) {
  const [editingKey, setEditingKey] = useState(false);
  const [keyDraft, setKeyDraft] = useState(
    () => localStorage.getItem('articleaid_key_undetectable') || ''
  );

  const hasZg =
    zerogptReport &&
    zerogptReport.ok !== false &&
    zerogptReport.fake_percentage !== null &&
    zerogptReport.fake_percentage !== undefined;

  const hasUd = Boolean(undetectableReport);
  const udOk = Boolean(undetectableReport?.ok && Array.isArray(undetectableReport?.detectors));
  const udConfigured = Boolean(undetectableReport?.configured);

  if (!hasZg && !hasUd) return null;

  const handleSaveKey = () => {
    const clean = keyDraft.trim();
    if (clean) {
      localStorage.setItem('articleaid_key_undetectable', clean);
    } else {
      localStorage.removeItem('articleaid_key_undetectable');
    }
    setEditingKey(false);
    onSaveUndetectableKey?.(clean);
  };

  return (
    <div className="space-y-2.5">
      {hasUd && (
        <div className="bg-white border border-slate-200 rounded-lg p-3 text-xs space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 font-bold text-slate-800">
              <ShieldCheck size={14} className="text-indigo-600" />
              <span>Undetectable AI · Multi-Detector Cross-Check</span>
            </div>
            {udOk && undetectableReport.human_percent !== null && undetectableReport.human_percent !== undefined ? (
              <span
                className={`px-2 py-0.5 rounded-full text-[11px] font-bold border ${
                  undetectableReport.human_percent >= 75
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : undetectableReport.human_percent >= 50
                    ? 'bg-amber-50 text-amber-700 border-amber-200'
                    : 'bg-red-50 text-red-700 border-red-200'
                }`}
              >
                {undetectableReport.human_percent}% Human ({undetectableReport.ai_percent}% AI)
              </span>
            ) : !udConfigured ? (
              <button
                type="button"
                onClick={() => setEditingKey((v) => !v)}
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-600 hover:text-indigo-800 underline"
              >
                <KeyRound size={11} />
                <span>{editingKey ? 'Cancel' : 'Configure Undetectable API Key'}</span>
              </button>
            ) : (
              <span className="inline-flex items-center gap-1 text-[11px] text-amber-700 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">
                <AlertTriangle size={11} />
                <span>{undetectableReport.error || 'Unavailable'}</span>
              </span>
            )}
          </div>

          {!udConfigured && !editingKey && (
            <p className="text-[11px] text-slate-500">
              Free ZeroGPT check remains active. Add <code className="font-mono bg-slate-100 px-1 rounded">UNDETECTABLE_API_KEY</code> (in <code className="font-mono bg-slate-100 px-1 rounded">backend/.env</code> or via the button above) to show Undetectable AI scores alongside ZeroGPT.
            </p>
          )}

          {editingKey && (
            <div className="flex items-center gap-2 pt-1">
              <input
                type="password"
                value={keyDraft}
                onChange={(e) => setKeyDraft(e.target.value)}
                placeholder="Paste Undetectable AI API key (ai-detect.undetectable.ai)..."
                className="flex-1 text-xs border border-slate-300 rounded px-2.5 py-1.5 font-mono"
              />
              <button
                type="button"
                onClick={handleSaveKey}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold"
              >
                <Check size={12} />
                Save &amp; Run
              </button>
            </div>
          )}

          {udOk && undetectableReport.detectors.length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 pt-1">
              {undetectableReport.detectors.map((d) => {
                const passing = d.verdict === 'Human';
                return (
                  <div
                    key={d.key}
                    className={`flex items-center justify-between px-2 py-1 rounded border text-[11px] ${
                      passing
                        ? 'bg-emerald-50/70 border-emerald-200 text-emerald-800'
                        : 'bg-red-50/70 border-red-200 text-red-800'
                    }`}
                  >
                    <span className="font-semibold truncate">{d.name}</span>
                    <span className="font-mono font-bold ml-1">{d.score}%</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
