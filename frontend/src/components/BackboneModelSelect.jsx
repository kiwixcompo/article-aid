import React, { useState, useEffect } from 'react';
import { fetchProviderModels } from '../api/llm';
import { LLM_PROVIDERS } from '../data/providers';
import { filterProviderModels } from '../utils/modelFilters';

/**
 * Shared Backbone Model selector for Humanizer panels (SectionEditor, FullContentModal, Humanizer).
 * Fetches live account models via /llm/models (falling back to static provider definitions)
 * and provides Free/Paid + Standard/Reasoning filters for all providers.
 */
export default function BackboneModelSelect({
  backbone,
  model,
  onChange,
  dark = false,
  label = 'Backbone Model:',
}) {
  const [liveByBackbone, setLiveByBackbone] = useState({});
  const [freeByBackbone, setFreeByBackbone] = useState({});
  const [paidByBackbone, setPaidByBackbone] = useState({});
  const [reasoningByBackbone, setReasoningByBackbone] = useState({});
  const [tierFilter, setTierFilter] = useState('all');
  const [modeFilter, setModeFilter] = useState('all');

  const staticModels =
    LLM_PROVIDERS.find((p) => p.id === backbone)?.models ||
    [];

  useEffect(() => {
    setTierFilter('all');
    setModeFilter('all');
    if (!backbone || backbone === 'auto' || backbone === 'cloudflare') return;
    let cancelled = false;
    const storedKey = localStorage.getItem(`articleaid_key_${backbone}`) || null;
    fetchProviderModels(backbone, storedKey)
      .then((res) => {
        if (cancelled) return;
        const fetched = res.data?.models;
        const fetchedFree = res.data?.free_models;
        const fetchedPaid = res.data?.paid_models;
        const fetchedReasoning = res.data?.reasoning_models;
        if (Array.isArray(fetched) && fetched.length > 0) {
          setLiveByBackbone((prev) => ({ ...prev, [backbone]: fetched }));
          if (Array.isArray(fetchedFree)) {
            setFreeByBackbone((prev) => ({ ...prev, [backbone]: fetchedFree }));
          }
          if (Array.isArray(fetchedPaid)) {
            setPaidByBackbone((prev) => ({ ...prev, [backbone]: fetchedPaid }));
          }
          if (Array.isArray(fetchedReasoning)) {
            setReasoningByBackbone((prev) => ({ ...prev, [backbone]: fetchedReasoning }));
          }
          if (!fetched.includes(model)) {
            onChange?.(fetched[0]);
          }
        }
      })
      .catch(() => {
        // Keep static fallback models
      });
    return () => {
      cancelled = true;
    };
  }, [backbone]);

  const baseModels = liveByBackbone[backbone]?.length ? liveByBackbone[backbone] : staticModels;
  const { filtered: filteredModels, counts } = filterProviderModels({
    provider: backbone,
    models: baseModels,
    freeModels: freeByBackbone[backbone] || [],
    paidModels: paidByBackbone[backbone] || [],
    reasoningModels: reasoningByBackbone[backbone] || [],
    tierFilter,
    modeFilter,
  });
  const models = filteredModels.length > 0 ? filteredModels : baseModels;

  if (backbone === 'auto' || models.length === 0) return null;

  const labelCls = dark
    ? 'block text-[10px] font-semibold text-slate-400'
    : 'block text-[10.5px] font-semibold text-gray-600';
  const selectCls = dark
    ? 'w-full bg-slate-900 border border-slate-700 text-white rounded-lg p-1.5 text-[11px] font-mono'
    : 'w-full bg-white border border-gray-300 rounded-lg p-2 text-xs font-mono text-gray-800';
  const pillWrapCls = dark
    ? 'inline-flex items-center rounded border border-slate-700 bg-slate-800 p-0.5 text-[10px]'
    : 'inline-flex items-center rounded border border-[#D8D3C8] bg-[#F7F4EC] p-0.5 text-[10px]';

  const applyFilterChange = (nextTier, nextMode) => {
    const { filtered: next } = filterProviderModels({
      provider: backbone,
      models: baseModels,
      freeModels: freeByBackbone[backbone] || [],
      paidModels: paidByBackbone[backbone] || [],
      reasoningModels: reasoningByBackbone[backbone] || [],
      tierFilter: nextTier,
      modeFilter: nextMode,
    });
    if (next.length > 0 && !next.includes(model)) {
      onChange?.(next[0]);
    }
  };

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1">
        <label className={labelCls}>{label}</label>
        <div className="flex items-center gap-1">
          <div className={pillWrapCls}>
            {[
              { id: 'all', label: 'All', count: counts.all },
              { id: 'free', label: 'Free', count: counts.free },
              { id: 'paid', label: 'Paid', count: counts.paid },
            ].map((opt) => {
              const disabled = opt.id !== 'all' && opt.count === 0;
              return (
                <button
                  key={opt.id}
                  type="button"
                  disabled={disabled}
                  onClick={() => {
                    setTierFilter(opt.id);
                    applyFilterChange(opt.id, modeFilter);
                  }}
                  title={`${opt.label} models (${opt.count})`}
                  className={`px-1.5 py-0.5 rounded font-medium ${
                    disabled
                      ? 'opacity-40 cursor-not-allowed'
                      : tierFilter === opt.id
                        ? 'bg-[#7A1F2B] text-white cursor-pointer'
                        : dark
                          ? 'text-slate-300 hover:text-white cursor-pointer'
                          : 'text-[#5C574D] hover:text-[#1C1B18] cursor-pointer'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
          <div className={pillWrapCls}>
            {[
              { id: 'all', label: 'All', count: counts.standard + counts.reasoning },
              { id: 'standard', label: 'Std', count: counts.standard },
              { id: 'reasoning', label: 'Reasoning', count: counts.reasoning },
            ].map((opt) => {
              const disabled = opt.id !== 'all' && opt.count === 0;
              return (
                <button
                  key={opt.id}
                  type="button"
                  disabled={disabled}
                  onClick={() => {
                    setModeFilter(opt.id);
                    applyFilterChange(tierFilter, opt.id);
                  }}
                  title={`${opt.label} models (${opt.count})`}
                  className={`px-1.5 py-0.5 rounded font-medium ${
                    disabled
                      ? 'opacity-40 cursor-not-allowed'
                      : modeFilter === opt.id
                        ? 'bg-[#1C1B18] text-white cursor-pointer'
                        : dark
                          ? 'text-slate-300 hover:text-white cursor-pointer'
                          : 'text-[#5C574D] hover:text-[#1C1B18] cursor-pointer'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>
      <select
        value={models.includes(model) ? model : models[0]}
        onChange={(e) => onChange?.(e.target.value)}
        className={selectCls}
      >
        {models.map((m) => (
          <option key={m} value={m}>
            {m}
          </option>
        ))}
      </select>
    </div>
  );
}
