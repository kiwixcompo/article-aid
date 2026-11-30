import React, { useState, useEffect, useCallback } from 'react';
import { ChevronDown, KeyRound, ExternalLink, Check, X, ShieldAlert, Sparkles } from 'lucide-react';
import { saveApiKey, getKeyStatus, fetchProviderModels } from '../api/llm';
import { LLM_PROVIDERS as PROVIDERS } from '../data/providers';
import { filterProviderModels } from '../utils/modelFilters';

export default function ProviderSelector({ value, onChange }) {
  const [provider, setProvider] = useState(value?.provider || PROVIDERS[0].id);
  const [model, setModel] = useState(value?.model || PROVIDERS[0].models[0]);
  const [showKeyModal, setShowKeyModal] = useState(false);
  const [keyInput, setKeyInput] = useState('');
  const [keySavedMessage, setKeySavedMessage] = useState('');
  const [serverStatus, setServerStatus] = useState({});
  const [liveModelsByProvider, setLiveModelsByProvider] = useState({});
  const [freeModelsByProvider, setFreeModelsByProvider] = useState({});
  const [paidModelsByProvider, setPaidModelsByProvider] = useState({});
  const [reasoningModelsByProvider, setReasoningModelsByProvider] = useState({});
  const [tierFilter, setTierFilter] = useState('all'); // 'all' | 'free' | 'paid'
  const [modeFilter, setModeFilter] = useState('all'); // 'all' | 'standard' | 'reasoning'
  const [showRecCard, setShowRecCard] = useState(false);

  const currentProvider = PROVIDERS.find((p) => p.id === provider) || PROVIDERS[0];
  const liveModels = liveModelsByProvider[provider];
  const availableModels = liveModels && liveModels.length > 0 ? liveModels : currentProvider.models;
  const { filtered: displayedModels, counts } = filterProviderModels({
    provider,
    models: availableModels,
    freeModels: freeModelsByProvider[provider] || [],
    paidModels: paidModelsByProvider[provider] || [],
    reasoningModels: reasoningModelsByProvider[provider] || [],
    tierFilter,
    modeFilter,
  });
  const effectiveModels = displayedModels.length > 0 ? displayedModels : availableModels;

  useEffect(() => {
    if (value?.provider) setProvider(value.provider);
    if (value?.model) setModel(value.model);
  }, [value]);

  useEffect(() => {
    getKeyStatus()
      .then((res) => setServerStatus(res.data || {}))
      .catch(() => {});
  }, []);

  const refreshModels = useCallback(
    async (targetProvider, explicitKey = undefined) => {
      const storedKey =
        explicitKey !== undefined
          ? explicitKey
          : localStorage.getItem(`articleaid_key_${targetProvider}`) || null;
      try {
        const res = await fetchProviderModels(targetProvider, storedKey);
        const fetched = res.data?.models;
        const fetchedFree = res.data?.free_models;
        const fetchedPaid = res.data?.paid_models;
        const fetchedReasoning = res.data?.reasoning_models;
        if (Array.isArray(fetched) && fetched.length > 0) {
          setLiveModelsByProvider((prev) => ({ ...prev, [targetProvider]: fetched }));
          if (Array.isArray(fetchedFree)) {
            setFreeModelsByProvider((prev) => ({ ...prev, [targetProvider]: fetchedFree }));
          }
          if (Array.isArray(fetchedPaid)) {
            setPaidModelsByProvider((prev) => ({ ...prev, [targetProvider]: fetchedPaid }));
          }
          if (Array.isArray(fetchedReasoning)) {
            setReasoningModelsByProvider((prev) => ({ ...prev, [targetProvider]: fetchedReasoning }));
          }
          if (targetProvider === provider && !fetched.includes(model)) {
            setModel(fetched[0]);
            onChange?.({ provider: targetProvider, model: fetched[0] });
          }
        }
      } catch {
        // Keep static fallback list if live discovery is unavailable
      }
    },
    [provider, model, onChange]
  );

  useEffect(() => {
    refreshModels(provider);
  }, [provider, refreshModels]);

  const hasKey =
    ['ollama', 'offline', 'dadananjesha', 'lynote', 'jialinyyzz', 'texthumanize', 'stealthhumanizer'].includes(provider) ||
    Boolean(localStorage.getItem(`articleaid_key_${provider}`)) ||
    Boolean(serverStatus[provider]);

  const handleProviderChange = (e) => {
    const prov = PROVIDERS.find((p) => p.id === e.target.value) || PROVIDERS[0];
    const cached = liveModelsByProvider[prov.id];
    const nextModel = cached && cached.length > 0 ? cached[0] : prov.models[0];
    setProvider(prov.id);
    setTierFilter('all');
    setModeFilter('all');
    setModel(nextModel);
    onChange?.({ provider: prov.id, model: nextModel });
  };

  const handleModelChange = (e) => {
    setModel(e.target.value);
    onChange?.({ provider, model: e.target.value });
  };

  const handleOpenKeyModal = () => {
    const existing = localStorage.getItem(`articleaid_key_${provider}`) || '';
    setKeyInput(existing);
    setKeySavedMessage('');
    setShowKeyModal(true);
  };

  const handleSaveKey = async () => {
    const trimmed = keyInput.trim();
    if (trimmed) {
      localStorage.setItem(`articleaid_key_${provider}`, trimmed);
      try {
        await saveApiKey(provider, trimmed);
        setServerStatus((prev) => ({ ...prev, [provider]: true }));
      } catch {}
      await refreshModels(provider, trimmed);
      setKeySavedMessage('API key saved and active!');
      setTimeout(() => setShowKeyModal(false), 900);
    } else {
      localStorage.removeItem(`articleaid_key_${provider}`);
      setLiveModelsByProvider((prev) => {
        const next = { ...prev };
        delete next[provider];
        return next;
      });
      setKeySavedMessage('Key cleared.');
    }
  };

  return (
    <div className="flex flex-nowrap items-center gap-1 min-w-0">
      {/* Provider + recommendation hover group */}
      <div
        className="relative flex items-center"
        onMouseEnter={() => setShowRecCard(true)}
        onMouseLeave={() => setShowRecCard(false)}
      >
        <div className="relative">
          <select
            value={provider}
            onChange={handleProviderChange}
            onFocus={() => setShowRecCard(true)}
            onBlur={() => setShowRecCard(false)}
            className="appearance-none border border-[#D8D3C8] hover:border-[#7A1F2B]/50 rounded-md pl-2 pr-5 py-1 text-[11px] bg-white text-[#1C1B18] font-medium focus:outline-none focus:ring-1 focus:ring-[#7A1F2B] shadow-2xs max-w-[108px] truncate cursor-pointer"
            title={`${currentProvider.label} — hover for model recommendations`}
          >
            {PROVIDERS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
          <ChevronDown
            size={11}
            className="absolute right-1.5 top-1/2 -translate-y-1/2 pointer-events-none text-gray-400"
          />
        </div>

        {showRecCard && currentProvider.recommendation && (
          <div className="absolute left-0 top-full pt-1.5 z-50 w-80 sm:w-96">
            <div className="bg-[#FCFBF8] border border-[#D8D3C8] rounded-xl shadow-xl p-3.5 text-left space-y-2">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-[#1C1B18]">
                    <Sparkles size={13} className="text-[#7A1F2B] shrink-0" />
                    <span>{currentProvider.label}</span>
                  </div>
                  <p className="text-[11px] text-[#5C574D] mt-0.5">{currentProvider.tag}</p>
                </div>
              </div>

              <div className="text-[11px] text-[#1C1B18]">
                <span className="font-semibold text-[#7A1F2B]">Best for: </span>
                {currentProvider.recommendation.bestFor}
              </div>

              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[#5C574D] mb-1">
                  Recommended Models (click to select)
                </p>
                <div className="flex flex-wrap gap-1">
                  {(() => {
                    const staticRecs = currentProvider.recommendation.recommendedModels || [];
                    const liveMatched = liveModels?.length
                      ? staticRecs.filter((m) => availableModels.includes(m))
                      : staticRecs;
                    const recList = liveMatched.length > 0 ? liveMatched : availableModels.slice(0, 3);
                    return recList;
                  })().map((recModel) => {
                    const isSelected = model === recModel;
                    return (
                      <button
                        key={recModel}
                        type="button"
                        onMouseDown={(e) => {
                          e.preventDefault();
                          setModel(recModel);
                          onChange?.({ provider, model: recModel });
                          setShowRecCard(false);
                        }}
                        className={`px-2 py-0.5 rounded-md text-[11px] font-medium border transition-colors cursor-pointer ${
                          isSelected
                            ? 'bg-[#7A1F2B] text-white border-[#7A1F2B]'
                            : 'bg-white text-[#1C1B18] border-[#D8D3C8] hover:border-[#7A1F2B] hover:text-[#7A1F2B]'
                        }`}
                      >
                        {recModel}
                      </button>
                    );
                  })}
                </div>
              </div>

              <p className="text-[11px] text-[#5C574D] leading-relaxed border-t border-[#E6E1D6] pt-2">
                <span className="font-semibold text-[#1C1B18]">Why: </span>
                {currentProvider.recommendation.why}
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Compact Tier (All / Free / Paid) + Mode (All / Std / Reasoning) selects */}
      <div className="relative shrink-0">
        <select
          value={tierFilter}
          onChange={(e) => {
            const nextTier = e.target.value;
            setTierFilter(nextTier);
            const { filtered: nextList } = filterProviderModels({
              provider,
              models: availableModels,
              freeModels: freeModelsByProvider[provider] || [],
              paidModels: paidModelsByProvider[provider] || [],
              reasoningModels: reasoningModelsByProvider[provider] || [],
              tierFilter: nextTier,
              modeFilter,
            });
            if (nextList.length > 0 && !nextList.includes(model)) {
              setModel(nextList[0]);
              onChange?.({ provider, model: nextList[0] });
            }
          }}
          aria-label="Filter models by pricing tier"
          title={`Pricing filter (${counts.free} free, ${counts.paid} paid)`}
          className="appearance-none border border-[#D8D3C8] hover:border-[#7A1F2B]/50 rounded-md pl-2 pr-4 py-1 text-[11px] bg-[#F7F4EC] text-[#1C1B18] font-medium focus:outline-none focus:ring-1 focus:ring-[#7A1F2B] cursor-pointer"
        >
          <option value="all">All ({counts.all})</option>
          <option value="free" disabled={counts.free === 0}>
            Free ({counts.free})
          </option>
          <option value="paid" disabled={counts.paid === 0}>
            Paid ({counts.paid})
          </option>
        </select>
        <ChevronDown
          size={10}
          className="absolute right-1 top-1/2 -translate-y-1/2 pointer-events-none text-gray-500"
        />
      </div>

      <div className="relative shrink-0">
        <select
          value={modeFilter}
          onChange={(e) => {
            const nextMode = e.target.value;
            setModeFilter(nextMode);
            const { filtered: nextList } = filterProviderModels({
              provider,
              models: availableModels,
              freeModels: freeModelsByProvider[provider] || [],
              paidModels: paidModelsByProvider[provider] || [],
              reasoningModels: reasoningModelsByProvider[provider] || [],
              tierFilter,
              modeFilter: nextMode,
            });
            if (nextList.length > 0 && !nextList.includes(model)) {
              setModel(nextList[0]);
              onChange?.({ provider, model: nextList[0] });
            }
          }}
          aria-label="Filter models by reasoning capability"
          title={`Capability filter (${counts.standard} standard, ${counts.reasoning} reasoning)`}
          className="appearance-none border border-[#D8D3C8] hover:border-[#7A1F2B]/50 rounded-md pl-2 pr-4 py-1 text-[11px] bg-[#F7F4EC] text-[#1C1B18] font-medium focus:outline-none focus:ring-1 focus:ring-[#7A1F2B] cursor-pointer"
        >
          <option value="all">All Modes</option>
          <option value="standard" disabled={counts.standard === 0}>
            Std ({counts.standard})
          </option>
          <option value="reasoning" disabled={counts.reasoning === 0}>
            Reason ({counts.reasoning})
          </option>
        </select>
        <ChevronDown
          size={10}
          className="absolute right-1 top-1/2 -translate-y-1/2 pointer-events-none text-gray-500"
        />
      </div>

      {/* Model dropdown */}
      <div className="relative">
        <select
          value={effectiveModels.includes(model) ? model : effectiveModels[0]}
          onChange={handleModelChange}
          className="appearance-none border border-[#D8D3C8] hover:border-[#7A1F2B]/50 rounded-md pl-2 pr-5 py-1 text-[11px] bg-white text-[#1C1B18] focus:outline-none focus:ring-1 focus:ring-[#7A1F2B] shadow-2xs max-w-[130px] xl:max-w-[155px] truncate cursor-pointer"
          title={`Model: ${model}${liveModels?.length ? ' (live from account)' : ''}`}
        >
          {effectiveModels.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
        <ChevronDown
          size={11}
          className="absolute right-1.5 top-1/2 -translate-y-1/2 pointer-events-none text-gray-400"
        />
      </div>

      {/* API Key Modal Trigger */}
      {currentProvider.keyUrl && (
        <button
          type="button"
          onClick={handleOpenKeyModal}
          className={`flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-medium border shadow-2xs transition-all shrink-0 ${
            hasKey
              ? 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100'
              : 'bg-amber-50 text-amber-700 border-amber-300 hover:bg-amber-100 animate-pulse'
          }`}
          title={hasKey ? 'API Key is configured and active' : 'API Key is missing - click to configure'}
        >
          <KeyRound size={11} className={hasKey ? 'text-emerald-600' : 'text-amber-600'} />
          <span className="hidden 2xl:inline">{hasKey ? 'Active' : 'Set Key'}</span>
        </button>
      )}

      {/* API Key Modal */}
      {showKeyModal && (
        <div className="fixed inset-0 bg-black/40 backdrop-blur-xs flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl border border-gray-200 space-y-4">
            <div className="flex items-center justify-between border-b border-gray-100 pb-3">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-xl bg-indigo-50 text-indigo-600">
                  <KeyRound size={18} />
                </div>
                <div>
                  <h3 className="font-bold text-gray-900 text-sm">
                    Configure {currentProvider.label} API Key
                  </h3>
                  <p className="text-[11px] text-gray-400">100% Free Tier Supported</p>
                </div>
              </div>
              <button
                onClick={() => setShowKeyModal(false)}
                className="text-gray-400 hover:text-gray-600 p-1"
              >
                <X size={16} />
              </button>
            </div>

            <div className="space-y-2">
              <label className="block text-xs font-semibold text-gray-700">
                Paste your {currentProvider.label} API Key:
              </label>
              <input
                type="password"
                value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)}
                placeholder={currentProvider.keyPlaceholder || 'gsk_..., AIza..., nvapi-...'}
                className="w-full border border-gray-300 rounded-xl px-3 py-2 text-xs font-mono focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <p className="text-[11px] text-gray-500">
                Don't have a key yet? Get one for free with zero credit card needed:
              </p>
              {currentProvider.keyUrl && (
                <a
                  href={currentProvider.keyUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-xs text-indigo-600 hover:underline font-medium"
                >
                  Get free key at {currentProvider.keyUrl.split('/')[2]}
                  <ExternalLink size={12} />
                </a>
              )}
            </div>

            {keySavedMessage && (
              <p className="text-xs text-emerald-600 font-semibold flex items-center gap-1">
                <Check size={13} /> {keySavedMessage}
              </p>
            )}

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-gray-100">
              <button
                type="button"
                onClick={() => setShowKeyModal(false)}
                className="px-3.5 py-1.5 text-xs text-gray-600 hover:bg-gray-100 rounded-lg transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSaveKey}
                className="px-4 py-1.5 text-xs bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg font-medium shadow-sm transition"
              >
                Save & Activate Key
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
