import React, { useState, useEffect } from 'react';
import {
  Sparkles,
  Zap,
  Copy,
  Check,
  AlertTriangle,
  FileText,
  Info,
  ShieldCheck,
  Activity,
  BookCheck,
} from 'lucide-react';
import {
  humanizeText,
  analyzeQuality,
  analyzeSurrogates,
  getProviders,
  getHumanizeProfiles,
  checkZeroGPT,
  cancelHumanizeJob,
} from '../api/humanize';
import { checkGrammar as checkGrammarQuality } from '../api/quality';
import { checkGrammar as checkGrammarReplica } from '../api/grammar';
import GrammarCheckModal from '../components/GrammarCheckModal';
import HumanizedPreviewModal from '../components/HumanizedPreviewModal';
import HumanizeProgressBar from '../components/HumanizeProgressBar';
import UndetectableWidget from '../components/UndetectableWidget';
import VersionSelectorPanel from '../components/VersionSelectorPanel';
import {
  HUMANIZER_PROVIDERS,
  LLM_PROVIDERS,
  CLOUD_BACKBONE_OPTIONS,
  CLEVER_WRITING_STYLES,
  STEALTH_TIERS,
  STEALTH_READABILITY_OPTIONS,
  STEALTH_PURPOSE_OPTIONS,
  getHumanizerProviderMeta,
} from '../data/providers';
import BackboneModelSelect from '../components/BackboneModelSelect';
import { restoreAndRepairTables } from '../utils/tableFormat';
import { repairTablesAndFigures } from '../api/humanize';

const SAMPLE_AI_TEXT = `Furthermore, it is pivotal to delve into the intricate tapestry of modern clinical medicine. Artificial intelligence plays a crucial role in revolutionizing the healthcare landscape (Johnson et al., 2022). Moreover, it is worth noting that patient outcomes improved by 18.4% across multiple trials (p < 0.01). Ultimately, these innovative interventions serve as a testament to the fast-paced evolution of medical technology.`;

// A report is only a real score when the detector actually answered.
const hasScore = (r) => r && r.ok !== false && r.fake_percentage !== null && r.fake_percentage !== undefined;

export default function Humanizer() {
  const [inputText, setInputText] = useState('');
  const [outputText, setOutputText] = useState('');
  const [loading, setLoading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [checking, setChecking] = useState(false);
  const [copied, setCopied] = useState(false);

  const [providers, setProviders] = useState([]);
  const [selectedProvider, setSelectedProvider] = useState(HUMANIZER_PROVIDERS[0].id);
  const [selectedModel, setSelectedModel] = useState(HUMANIZER_PROVIDERS[0].models[0]);
  const [llmBackbone, setLlmBackbone] = useState('auto');
  const [profilesData, setProfilesData] = useState({ modes: [], tones: [], styles: [] });
  const [stealthTier, setStealthTier] = useState('stealth');
  const [readability, setReadability] = useState('University');
  const [purpose, setPurpose] = useState('Academic Paper');
  const [surrogateReport, setSurrogateReport] = useState(null);
  const [scanningSurrogate, setScanningSurrogate] = useState(false);

  const [mode] = useState('standard');
  const [tone] = useState('zerogpt_stealth');
  const [style] = useState('balanced');
  const [cleverWritingStyle, setCleverWritingStyle] = useState('normal');
  const [cleverRunning, setCleverRunning] = useState(false);
  const [lengthPref] = useState('maintain');
  const [customWordCount] = useState('');
  const [customKeywords, setCustomKeywords] = useState('');
  const [verifyZeroGpt, setVerifyZeroGpt] = useState(true);
  const [untilZero, setUntilZero] = useState(false);
  const [maxIterations, setMaxIterations] = useState(10);
  const [targetAiPercent, setTargetAiPercent] = useState(0);
  const [instructions, setInstructions] = useState('');

  const [qualityReport, setQualityReport] = useState(null);
  const [zeroGptReport, setZeroGptReport] = useState(null);
  const [versions, setVersions] = useState([]);
  const [selectedVersionIdx, setSelectedVersionIdx] = useState(0);
  const [recommendedVersionIdx, setRecommendedVersionIdx] = useState(0);
  const [detectorMetrics, setDetectorMetrics] = useState(null);
  const [metaInfo, setMetaInfo] = useState(null);
  const [errorMsg, setErrorMsg] = useState('');
  const [iterationLog, setIterationLog] = useState(null);
  const [progressState, setProgressState] = useState(null);

  // Grammar Checker State
  const [showGrammarModal, setShowGrammarModal] = useState(false);
  const [checkingGrammar, setCheckingGrammar] = useState(false);
  const [grammarReport, setGrammarReport] = useState(null);

  // Humanized Preview & Verification Modal State
  const [showPreviewModal, setShowPreviewModal] = useState(false);

  useEffect(() => {
    getProviders()
      .then((res) => setProviders(res.data?.providers || []))
      .catch((err) => console.error('Failed to load providers:', err));
    getHumanizeProfiles()
      .then((res) => setProfilesData(res.data || { modes: [], tones: [], styles: [] }))
      .catch((err) => console.error('Failed to load profiles:', err));
  }, []);

  const inputWordCount = inputText.trim() ? inputText.trim().split(/\s+/).length : 0;
  const outputWordCount = outputText.trim() ? outputText.trim().split(/\s+/).length : 0;
  const wordDiff = outputWordCount - inputWordCount;

  const resetResults = () => {
    setOutputText('');
    setQualityReport(null);
    setZeroGptReport(null);
    setVersions([]);
    setSelectedVersionIdx(0);
    setRecommendedVersionIdx(0);
    setDetectorMetrics(null);
    setSurrogateReport(null);
    setMetaInfo(null);
    setIterationLog(null);
    setErrorMsg('');
  };

  const handleLoadSample = () => {
    setInputText(SAMPLE_AI_TEXT);
    resetResults();
  };

  const handleAnalyzeOnly = async () => {
    if (!inputText.trim()) return;
    setAnalyzing(true);
    setErrorMsg('');
    try {
      const res = await analyzeQuality(inputText);
      setQualityReport(res.data);
    } catch (err) {
      setErrorMsg(err.response?.data?.detail || 'Analysis failed.');
    } finally {
      setAnalyzing(false);
    }
  };

  const handleCheckScore = async (overrideTarget = null) => {
    const target = typeof overrideTarget === 'string' ? overrideTarget : (outputText || inputText);
    if (!target.trim()) return;
    setChecking(true);
    setErrorMsg('');
    try {
      const res = await checkZeroGPT(target);
      setZeroGptReport(res.data || null);
    } catch (err) {
      setErrorMsg('ZeroGPT check failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setChecking(false);
    }
  };

  const handleSurrogateScan = async () => {
    const target = outputText || inputText;
    if (!target.trim()) return;
    setScanningSurrogate(true);
    setErrorMsg('');
    try {
      const res = await analyzeSurrogates(target, outputText ? inputText : null, true, true);
      setSurrogateReport({
        before: null,
        after: res.data,
        risk_reduction_points: null,
      });
    } catch (err) {
      setErrorMsg('Local CPU surrogate scan failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setScanningSurrogate(false);
    }
  };

  const handleCheckGrammar = async (targetText) => {
    const textToCheck = targetText || outputText || inputText;
    if (!textToCheck.trim()) return;
    setCheckingGrammar(true);
    setErrorMsg('');
    try {
      const res = await checkGrammar({
        text: textToCheck,
        provider: 'groq',
        model: 'openai/gpt-oss-120b',
      });
      setGrammarReport(res.data);
      setShowGrammarModal(true);
    } catch (err) {
      setErrorMsg('Grammar check failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setCheckingGrammar(false);
    }
  };

  const handleApplyGrammarCorrection = (correctedText) => {
    if (outputText) {
      setOutputText(correctedText);
    } else {
      setInputText(correctedText);
    }
    setShowGrammarModal(false);
    setGrammarReport(null);
  };

  const handleHumanize = async () => {
    if (!inputText.trim()) return;
    setLoading(true);
    setProgressState(null);
    resetResults();

    const kwList = customKeywords.split(',').map((k) => k.trim()).filter(Boolean);
    const iters = Math.max(0, Math.min(15, parseInt(maxIterations, 10) || 0));
    const target = Math.max(0, Math.min(100, parseFloat(targetAiPercent) || 0));
    const activeMeta = getHumanizerProviderMeta(selectedProvider);
    const backboneMeta = LLM_PROVIDERS.find((p) => p.id === llmBackbone);
    const effectiveModel = activeMeta.supportsBackbone
      ? (llmBackbone !== 'auto' ? selectedModel : null)
      : selectedModel;
    const keyLookupProvider =
      activeMeta.supportsBackbone && llmBackbone !== 'auto'
        ? llmBackbone
        : selectedProvider;
    const savedKey = localStorage.getItem(`articleaid_key_${keyLookupProvider}`) || null;

    try {
      const isClever = selectedProvider === 'clever';
      const res = await humanizeText({
        text: inputText,
        mode,
        tone: isClever ? cleverWritingStyle : tone,
        style: isClever ? cleverWritingStyle : style,
        length: lengthPref,
        targetWordCount: customWordCount ? parseInt(customWordCount, 10) : null,
        customKeywords: kwList,
        instructions: instructions.trim() || null,
        provider: selectedProvider,
        llmProvider: activeMeta.supportsBackbone ? llmBackbone : null,
        model: effectiveModel || backboneMeta?.models?.[0] || null,
        apiKey: savedKey,
        verifyZeroGpt,
        maxIterations: untilZero ? 15 : iters,
        targetAiPercent: untilZero ? 0 : target,
        untilZero: Boolean(untilZero),
        stealthTier: activeMeta.supportsStealthControls ? stealthTier : null,
        readability: activeMeta.supportsStealthControls ? readability : null,
        purpose: activeMeta.supportsStealthControls ? purpose : null,
        onProgress: setProgressState,
      });

      const data = res.data;
      const outText = data.humanized || data.humanizedText || '';
      const respVersions = Array.isArray(data.versions) ? data.versions : [];
      const recIdx =
        typeof data.recommended_version_index === 'number'
          ? data.recommended_version_index
          : 0;
      setVersions(respVersions);
      setSelectedVersionIdx(recIdx);
      setRecommendedVersionIdx(recIdx);
      setOutputText(outText);
      setQualityReport(data.qualityReview || null);
      setZeroGptReport(data.zerogpt || null);
      setDetectorMetrics(data.detectorMetrics || null);
      setSurrogateReport(data.surrogateMetrics || null);
      setIterationLog(data.iterationLog || null);
      setMetaInfo({
        provider: data.provider,
        model: data.model,
        processingTime: data.processingTime,
        preservedCount: data.preserved_elements_count || data.preservedTokensCount || 0,
        finalAiPercent: data.finalAiPercent,
        totalIterations: data.totalIterations,
        verified: data.verified,
        fallbackUsed: data.fallbackUsed || false,
        notice: data.notice || null,
      });

      // Automatically open preview modal on the humanized version
      if (outText) {
        setShowPreviewModal(true);
      }
    } catch (err) {
      setErrorMsg(err.response?.data?.detail || err.message || 'Humanization failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleCopy = () => {
    if (!outputText) return;
    navigator.clipboard.writeText(outputText);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const scoreOk = hasScore(zeroGptReport);

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6 sm:py-8">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between pb-6 border-b border-slate-200 gap-4 mb-6">
        <div>
          <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#7A1F2B] block mb-1">
            Editorial Prose Polish
          </span>
          <h1 className="font-editorial text-xl sm:text-2xl lg:text-[28px] font-bold text-[#1C1B18] flex items-center gap-2 leading-snug">
            <Sparkles className="text-indigo-600 shrink-0" size={24} />
            <span>AI Humanization Studio</span>
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-1">
            Rewrite AI drafts into natural prose with varied rhythm while protecting empirical facts and citations.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
            <ShieldCheck size={14} />
            Free-Tier Policy Active
          </span>
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
            <Zap size={14} />
            Local CPU ONNX Surrogate Ensemble
          </span>
        </div>
      </div>

      {/* Control Panel */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm mb-6 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1.5">
              Humanizer Engine
            </label>
            <select
              value={selectedProvider}
              onChange={(e) => {
                const nextId = e.target.value;
                const meta = getHumanizerProviderMeta(nextId);
                setSelectedProvider(nextId);
                setSelectedModel(meta.models?.[0] || '');
              }}
              className="w-full text-xs bg-slate-50 border border-slate-300 rounded-lg p-2.5 font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              {HUMANIZER_PROVIDERS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
            <p className="text-[11px] text-slate-500 mt-1">
              {getHumanizerProviderMeta(selectedProvider).description}
            </p>

            {getHumanizerProviderMeta(selectedProvider).supportsStealthControls && (
              <div className="mt-2.5 p-3 rounded-lg bg-indigo-50/70 border border-indigo-100 space-y-2.5">
                <div>
                  <label className="block text-[10.5px] font-bold text-indigo-900 uppercase tracking-wider mb-1">
                    Stealth Tier
                  </label>
                  <div className="grid grid-cols-3 gap-1.5">
                    {STEALTH_TIERS.map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        title={t.hint}
                        onClick={() => {
                          setStealthTier(t.id);
                          if (llmBackbone === 'auto') {
                            setSelectedModel(`${selectedProvider}-${t.id}`);
                          }
                        }}
                        className={`px-2 py-1.5 rounded-md text-xs font-bold border transition ${
                          stealthTier === t.id
                            ? 'bg-indigo-600 text-white border-indigo-600 shadow-xs'
                            : 'bg-white text-slate-700 border-slate-300 hover:border-indigo-400'
                        }`}
                      >
                        {t.label}
                      </button>
                    ))}
                  </div>
                  <p className="text-[10.5px] text-indigo-800/80 mt-1">
                    {STEALTH_TIERS.find((t) => t.id === stealthTier)?.hint}
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[10.5px] font-semibold text-slate-600 mb-1">
                      Readability
                    </label>
                    <select
                      value={readability}
                      onChange={(e) => setReadability(e.target.value)}
                      className="w-full text-xs bg-white border border-slate-300 rounded-lg p-2 text-slate-800 font-medium"
                    >
                      {STEALTH_READABILITY_OPTIONS.map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-[10.5px] font-semibold text-slate-600 mb-1">
                      Purpose / Genre
                    </label>
                    <select
                      value={purpose}
                      onChange={(e) => setPurpose(e.target.value)}
                      className="w-full text-xs bg-white border border-slate-300 rounded-lg p-2 text-slate-800 font-medium"
                    >
                      {STEALTH_PURPOSE_OPTIONS.map((pOpt) => (
                        <option key={pOpt} value={pOpt}>
                          {pOpt}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </div>
            )}

            {getHumanizerProviderMeta(selectedProvider).supportsWritingStyle && (
              <div className="mt-2.5">
                <label className="block text-[10.5px] font-semibold text-slate-600 mb-1">
                  Writing Style (Clever AI)
                </label>
                <select
                  value={cleverWritingStyle}
                  onChange={(e) => setCleverWritingStyle(e.target.value)}
                  className="w-full text-xs bg-white border border-slate-300 rounded-lg p-2 text-slate-800 font-medium"
                >
                  {CLEVER_WRITING_STYLES.map((st) => (
                    <option key={st.id} value={st.id}>
                      {st.label}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Cloud LLM Backbone / Model selector */}
            {getHumanizerProviderMeta(selectedProvider).supportsBackbone ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mt-2.5">
                <div>
                  <label className="block text-[10.5px] font-semibold text-slate-600 mb-1">
                    Cloud LLM Backbone
                  </label>
                  <select
                    value={llmBackbone}
                    onChange={(e) => {
                      const bb = e.target.value;
                      setLlmBackbone(bb);
                      if (bb !== 'auto') {
                        const bbMeta = LLM_PROVIDERS.find((p) => p.id === bb);
                        setSelectedModel(bbMeta?.models?.[0] || '');
                      } else {
                        setSelectedModel(getHumanizerProviderMeta(selectedProvider).models?.[0] || '');
                      }
                    }}
                    className="w-full text-xs bg-white border border-slate-300 rounded-lg p-2 text-slate-800"
                  >
                    {CLOUD_BACKBONE_OPTIONS.map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
                <BackboneModelSelect
                  backbone={llmBackbone}
                  model={selectedModel}
                  onChange={setSelectedModel}
                  label="Backbone Model"
                />
              </div>
            ) : (
              (getHumanizerProviderMeta(selectedProvider).models?.length || 0) > 1 && (
                <div className="mt-2.5">
                  <label className="block text-[10.5px] font-semibold text-slate-600 mb-1">
                    Model
                  </label>
                  <select
                    value={selectedModel}
                    onChange={(e) => setSelectedModel(e.target.value)}
                    className="w-full text-xs bg-white border border-slate-300 rounded-lg p-2 text-slate-800 font-mono"
                  >
                    {(getHumanizerProviderMeta(selectedProvider).models || []).map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                </div>
              )
            )}
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider">
                Keywords to Protect
              </label>
              <span className="text-[10px] text-emerald-600 font-semibold">Citations Automatically Protected</span>
            </div>
            <input
              type="text"
              placeholder="e.g. neural network, ANOVA, p < 0.05, 94.2%"
              value={customKeywords}
              onChange={(e) => setCustomKeywords(e.target.value)}
              className="w-full text-xs bg-slate-50 border border-slate-300 rounded-lg p-2.5 text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />
            <p className="text-[11px] text-slate-400 mt-1">
              In-text citations like (Smith et al., 2021) and listed keywords are shielded from alteration.
            </p>
          </div>
        </div>

        <div>
          <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1.5">
            Extra Instructions (optional)
          </label>
          <input
            type="text"
            maxLength={2000}
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
            placeholder="e.g. Keep British spelling; use the discipline's standard terminology"
            className="w-full text-xs bg-slate-50 border border-slate-300 rounded-lg p-2.5 text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
        </div>

        {/* Loop settings */}
        {(selectedProvider === 'stealth' || selectedProvider === 'kiwix' || selectedProvider === 'zerogpt_loop') && (
          <div className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 max-w-md">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Max refinement passes (0-15)</label>
                <input
                  type="number"
                  min={0}
                  max={15}
                  value={untilZero ? 50 : maxIterations}
                  disabled={untilZero}
                  onChange={(e) => setMaxIterations(e.target.value)}
                  className="w-full text-xs bg-slate-50 border border-slate-300 rounded-lg p-2 focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:opacity-60"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Target AI % (stop at or below)</label>
                <input
                  type="number"
                  min={0}
                  max={100}
                  step={1}
                  value={untilZero ? 0 : targetAiPercent}
                  disabled={untilZero}
                  onChange={(e) => setTargetAiPercent(e.target.value)}
                  className="w-full text-xs bg-slate-50 border border-slate-300 rounded-lg p-2 focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:opacity-60"
                />
              </div>
            </div>

            <label className="inline-flex items-center gap-2 text-xs font-medium text-emerald-950 bg-emerald-50/80 border border-emerald-200 rounded-lg px-3 py-2 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={untilZero}
                onChange={(e) => {
                  const checked = e.target.checked;
                  setUntilZero(checked);
                  if (checked) setVerifyZeroGpt(true);
                }}
                className="w-4 h-4 rounded text-emerald-600 focus:ring-emerald-500 border-slate-300"
              />
              <div>
                <span className="font-bold block">Do not stop until 0% AI is achieved</span>
                <span className="text-[11px] text-emerald-700 block">
                  Continuously reiterates ZeroGPT surgery passes (up to 50 passes) until 0% AI or manual Stop &amp; Keep Best
                </span>
              </div>
            </label>
          </div>
        )}

        <div className="pt-3 border-t border-slate-100 flex flex-wrap items-center justify-between gap-4">
          <label className="flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={untilZero ? true : verifyZeroGpt}
              disabled={untilZero}
              onChange={(e) => setVerifyZeroGpt(e.target.checked)}
              className="w-4 h-4 rounded text-indigo-600 focus:ring-indigo-500 border-slate-300"
            />
            <div>
              <span className="font-bold text-slate-800 block">Verify with live ZeroGPT detector</span>
              <span className="text-[11px] text-slate-400 block">
                Scores are a single-run snapshot from one detector, not a guarantee
              </span>
            </div>
          </label>

          <div className="flex flex-wrap items-center gap-2.5 sm:gap-3">
            <button
              type="button"
              onClick={handleLoadSample}
              className="text-xs text-indigo-600 hover:text-indigo-800 font-semibold underline underline-offset-2"
            >
              Insert AI Sample
            </button>
            <button
              type="button"
              onClick={handleSurrogateScan}
              disabled={scanningSurrogate || (!inputText.trim() && !outputText.trim())}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-indigo-200 hover:border-indigo-400 text-xs font-semibold text-indigo-700 bg-indigo-50/70 transition shadow-sm disabled:opacity-50"
              title="Score locally on CPU using Fakespot RoBERTa, RAID TMR, E5-Small, GPT-2 Fast-DetectGPT, and MiniLM"
            >
              <Activity size={14} className={scanningSurrogate ? 'animate-spin' : ''} />
              <span>{scanningSurrogate ? 'Scanning CPU...' : 'Local CPU Detector Scan'}</span>
            </button>
            <button
              type="button"
              onClick={handleCheckScore}
              disabled={checking}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 hover:border-indigo-400 text-xs font-semibold text-slate-700 bg-white transition shadow-sm disabled:opacity-50"
            >
              <ShieldCheck size={14} className="text-indigo-600" />
              <span>{checking ? 'Checking...' : 'Check ZeroGPT Score'}</span>
            </button>
          </div>
        </div>
      </div>

      {/* Disclosure note */}
      <div className="mb-6 flex items-start gap-2 text-[11px] text-slate-500 bg-slate-50 border border-slate-200 rounded-lg p-3">
        <Info size={14} className="shrink-0 mt-0.5 text-slate-400" />
        <span>
          Detector results vary between runs and text lengths and often differ across detectors (ZeroGPT, GPTZero, Turnitin).
          Many schools and journals require disclosure of AI assistance; follow the policy that applies to your work.
        </span>
      </div>

      {metaInfo?.notice && (
        <div className="mb-6 bg-amber-50 border border-amber-200 text-amber-800 text-xs rounded-xl p-3.5 flex items-center gap-2">
          <Info size={16} className="shrink-0" />
          <span>{metaInfo.notice}</span>
        </div>
      )}

      {errorMsg && (
        <div className="mb-6 bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl p-4 flex items-center gap-2">
          <AlertTriangle size={16} className="shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Editors */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-8">
        <div className="flex flex-col bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
          <div className="flex items-center justify-between px-4 py-3 bg-slate-50 border-b border-slate-200">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-600 flex items-center gap-1.5">
              <FileText size={14} />
              Original Text
            </span>
            <span className="text-xs font-medium text-slate-500">
              {inputWordCount} {inputWordCount === 1 ? 'word' : 'words'}
            </span>
          </div>

          <textarea
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            maxLength={30000}
            placeholder="Paste your draft text here..."
            className="flex-1 min-h-[340px] p-4 text-sm text-slate-800 resize-none focus:outline-none leading-relaxed font-sans"
          />

          <div className="px-4 py-3 bg-slate-50 border-t border-slate-200 flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <button
                onClick={handleAnalyzeOnly}
                disabled={analyzing || !inputText.trim()}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 disabled:opacity-50 transition-colors shadow-sm"
              >
                <Activity size={14} className={analyzing ? 'animate-spin' : ''} />
                {analyzing ? 'Analyzing...' : 'Analyze Writing Quality'}
              </button>

              <button
                onClick={() => handleCheckGrammar(inputText)}
                disabled={checkingGrammar || !inputText.trim()}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 disabled:opacity-50 transition-colors shadow-sm"
                title="Check input text for grammar and spelling errors"
              >
                {checkingGrammar ? <Activity size={14} className="animate-spin text-indigo-600" /> : <BookCheck size={14} className="text-indigo-600" />}
                <span>{checkingGrammar ? 'Checking...' : 'Check Grammar'}</span>
              </button>
            </div>

            <button
              onClick={handleHumanize}
              disabled={loading || !inputText.trim()}
              className="flex items-center gap-2 px-5 py-2 text-xs font-bold text-white bg-indigo-600 hover:bg-indigo-500 rounded-lg disabled:opacity-50 transition-colors shadow"
            >
              <Sparkles size={14} className={loading ? 'animate-spin' : ''} />
              {loading ? 'Humanizing...' : 'Humanize Text'}
            </button>
          </div>
        </div>

        <div className="flex flex-col bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
          <div className="flex items-center justify-between px-4 py-3 bg-slate-50 border-b border-slate-200">
            <div className="flex items-center gap-2">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-600 flex items-center gap-1.5">
                <Sparkles size={14} className="text-indigo-600" />
                Humanized Output
              </span>
              {metaInfo && (
                <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-indigo-100/70 text-indigo-700 font-medium">
                  {metaInfo.provider} ({metaInfo.processingTime}s)
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2.5 sm:gap-3">
              <span className="text-xs font-medium text-slate-500">
                {outputWordCount} words
                {inputWordCount > 0 && outputWordCount > 0 && (
                  <span className="ml-1 text-[11px]">({wordDiff >= 0 ? `+${wordDiff}` : wordDiff})</span>
                )}
              </span>
              <button
                onClick={() => setShowPreviewModal(true)}
                disabled={!outputText}
                className="flex items-center gap-1 text-xs text-purple-600 hover:text-purple-800 font-medium disabled:opacity-40"
                title="Preview and verify humanized output in modal"
              >
                <Sparkles size={14} />
                <span>Preview & Verify</span>
              </button>
              <button
                onClick={handleCopy}
                disabled={!outputText}
                className="flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900 font-medium disabled:opacity-40"
              >
                {copied ? <Check size={14} className="text-emerald-600" /> : <Copy size={14} />}
                {copied ? 'Copied' : 'Copy'}
              </button>
              <button
                onClick={async () => {
                  const curr = outputText || inputText;
                  if (!curr.trim()) return;
                  let fixed = '';
                  try {
                    const r = await repairTablesAndFigures(curr, inputText || curr);
                    fixed = r.data?.repaired || '';
                  } catch {
                    fixed = '';
                  }
                  if (!fixed.trim()) fixed = restoreAndRepairTables(inputText || curr, curr);
                  if (outputText) setOutputText(fixed);
                  else setInputText(fixed);
                }}
                disabled={!outputText && !inputText.trim()}
                className="flex items-center gap-1 text-xs text-slate-700 hover:text-slate-900 font-medium disabled:opacity-40"
                title="Fix scattered tables and figures"
              >
                <FileText size={14} />
                <span>Fix tables and figures</span>
              </button>
              <button
                onClick={() => handleCheckGrammar(outputText)}
                disabled={checkingGrammar || !outputText}
                className="flex items-center gap-1 text-xs text-indigo-600 hover:text-indigo-800 font-medium disabled:opacity-40"
                title="Check output text for grammar and spelling"
              >
                <BookCheck size={14} />
                <span>Check Grammar</span>
              </button>
            </div>
          </div>

          <div className="flex-1 min-h-[340px] p-4 text-sm text-slate-800 leading-relaxed font-sans overflow-y-auto whitespace-pre-wrap bg-slate-50/30 space-y-4">
            {(loading || cleverRunning) && (
              <HumanizeProgressBar
                active={loading || cleverRunning}
                progress={progressState}
                verifyZeroGpt={loading ? verifyZeroGpt : true}
                onCancel={(jid) => cancelHumanizeJob(jid).catch(() => {})}
              />
            )}
            {outputText ? (
              <div>{outputText}</div>
            ) : !(loading || cleverRunning) ? (
              <span className="text-slate-400 italic">
                Humanized text will appear here with varied cadence and intact citations.
              </span>
            ) : null}
          </div>

          {zeroGptReport && (
            <div className="border-t border-slate-200 bg-slate-50/80 px-4 py-3 space-y-2.5">
              <div className="flex items-center justify-between text-xs">
                <div className="flex items-center gap-2">
                  <ShieldCheck
                    size={16}
                    className={!scoreOk ? 'text-slate-400' : zeroGptReport.fake_percentage < 20 ? 'text-emerald-600' : 'text-amber-600'}
                  />
                  <span className="font-bold text-slate-800">ZeroGPT check (this run only):</span>
                  <span className="text-[11px] text-slate-500 italic">
                    {scoreOk ? zeroGptReport.feedback : zeroGptReport.error ? `Unverified: ${zeroGptReport.error}` : 'Unverified'}
                  </span>
                </div>
                <span
                  className={`font-black px-2.5 py-1 rounded-full text-xs ${
                    !scoreOk
                      ? 'bg-slate-100 text-slate-600 border border-slate-300'
                      : zeroGptReport.fake_percentage === 0
                      ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                      : zeroGptReport.fake_percentage < 25
                      ? 'bg-amber-100 text-amber-800 border border-amber-300'
                      : 'bg-red-100 text-red-800 border border-red-300'
                  }`}
                >
                  {scoreOk ? `${zeroGptReport.fake_percentage}% AI` : 'Unverified'}
                </span>
              </div>

              {iterationLog && iterationLog.length > 0 && (
                <div className="bg-white border border-slate-200 rounded-lg p-2.5 text-xs">
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-indigo-700 flex items-center gap-1">
                      <Zap size={12} />
                      Loop Timeline ({iterationLog.length} {iterationLog.length === 1 ? 'pass' : 'passes'})
                    </span>
                    <span className="text-[11px] font-medium text-slate-400">Target: &le; {targetAiPercent}% AI</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {iterationLog.map((step, idx) => {
                      const known = step.ai_percent !== null && step.ai_percent !== undefined;
                      return (
                        <div
                          key={idx}
                          title={step.error || step.feedback || ''}
                          className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-medium border ${
                            !known
                              ? 'bg-slate-50 text-slate-500 border-slate-200'
                              : step.ai_percent === 0
                              ? 'bg-emerald-50 text-emerald-700 border-emerald-200 font-bold'
                              : step.ai_percent <= 20
                              ? 'bg-blue-50 text-blue-700 border-blue-200'
                              : 'bg-slate-100 text-slate-600 border-slate-200'
                          } ${step.accepted === false ? 'opacity-60' : ''}`}
                        >
                          <span className="font-bold text-[10px] uppercase opacity-75">Pass {idx + 1}:</span>
                          <span>{known ? `${step.ai_percent}% AI` : 'unverified'}</span>
                          {step.flagged_count > 0 && (
                            <span className="text-[10px] text-slate-400">({step.flagged_count} flagged)</span>
                          )}
                          {step.accepted === false && <span className="text-[10px] text-slate-400">discarded</span>}
                          {known && step.ai_percent === 0 && <Check size={12} className="text-emerald-600" />}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {versions.length > 0 && (
                <VersionSelectorPanel
                  versions={versions}
                  selectedIndex={selectedVersionIdx}
                  onSelectVersion={(ver, idx) => {
                    setSelectedVersionIdx(idx);
                    if (ver?.text) setOutputText(ver.text);
                    if (ver?.zerogpt) setZeroGptReport(ver.zerogpt);
                  }}
                  onVersionsUpdated={(next) => setVersions(next)}
                  compact
                />
              )}

              <UndetectableWidget textToCopy={outputText || inputText} />
            </div>
          )}

          {versions.length > 0 && !zeroGptReport && (
            <div className="border-t border-slate-200 bg-slate-50/80 px-4 py-3 space-y-3">
              <VersionSelectorPanel
                versions={versions}
                selectedIndex={selectedVersionIdx}
                onSelectVersion={(ver, idx) => {
                  setSelectedVersionIdx(idx);
                  if (ver?.text) setOutputText(ver.text);
                  if (ver?.zerogpt) setZeroGptReport(ver.zerogpt);
                }}
                onVersionsUpdated={(next) => setVersions(next)}
                compact
              />
              <UndetectableWidget textToCopy={outputText || inputText} />
            </div>
          )}

          {!zeroGptReport && versions.length === 0 && outputText && (
            <div className="border-t border-slate-200 bg-slate-50/80 px-4 py-3">
              <UndetectableWidget textToCopy={outputText} />
            </div>
          )}

          {scoreOk && zeroGptReport.fake_percentage > 0 && (
            <div className="border-t border-slate-200 p-4 bg-[#FAF8F4] flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs text-[#1C1B18]">
                <span className="font-semibold">{zeroGptReport.fake_percentage}% AI detected</span> — choose writing style and click to humanize directly &amp; recheck ZeroGPT.
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={cleverWritingStyle}
                  onChange={(e) => setCleverWritingStyle(e.target.value)}
                  className="bg-white border border-[#D8D3C8] rounded-md px-2 py-1 text-xs font-medium text-[#1C1B18]"
                >
                  {CLEVER_WRITING_STYLES.map((st) => (
                    <option key={st.id} value={st.id}>
                      {st.label}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={cleverRunning}
                  onClick={async () => {
                    const sourceTxt = outputText || inputText;
                    if (!sourceTxt.trim()) return;
                    setCleverRunning(true);
                    setProgressState(null);
                    setErrorMsg('');
                    try {
                      const bb = llmBackbone || 'auto';
                      const key = bb !== 'auto' ? localStorage.getItem(`articleaid_key_${bb}`) || null : null;
                      const r = await humanizeText({
                        text: sourceTxt,
                        provider: 'clever',
                        llmProvider: bb,
                        style: cleverWritingStyle,
                        tone: cleverWritingStyle,
                        apiKey: key,
                        verifyZeroGpt: false,
                        onProgress: setProgressState,
                      });
                      const out = r.data?.humanized || r.data?.humanizedText || sourceTxt;
                      const fixed = restoreAndRepairTables(inputText || sourceTxt, out);
                      setOutputText(fixed);
                      await handleCheckScore(fixed);
                    } catch (err) {
                      setErrorMsg('Clever AI humanization failed: ' + (err?.response?.data?.detail || err.message));
                    } finally {
                      setCleverRunning(false);
                    }
                  }}
                  className="px-3 py-1.5 rounded-md text-xs font-semibold bg-[#7A1F2B] hover:bg-[#611722] disabled:opacity-50 text-white transition"
                >
                  {cleverRunning ? 'Humanizing & Rechecking...' : 'Humanize with Clever AI'}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Local CPU Surrogate Ensemble Metrics (Stealth Mode) */}
      {surrogateReport?.after && (
        <div className="bg-slate-900 text-white border border-slate-800 rounded-2xl p-6 shadow-md mb-8 space-y-4">
          <div className="flex flex-col md:flex-row md:items-center justify-between pb-3 border-b border-slate-800 gap-3">
            <div>
              <h2 className="text-base font-bold text-white flex items-center gap-2">
                <ShieldCheck className="text-emerald-400" size={18} />
                Local CPU ONNX Surrogate Ensemble · Multi-Detector Audit
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Real quantized ONNX inference on CPU (Fakespot RoBERTa + RAID TMR + E5-Small + GPT-2 Fast-DetectGPT + MiniLM Semantic Guard).
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              {surrogateReport.before?.stealth_risk_percent !== undefined && surrogateReport.before?.stealth_risk_percent !== null && (
                <span className="text-xs font-mono px-3 py-1 rounded-full bg-slate-800 text-slate-300 border border-slate-700">
                  Before: {surrogateReport.before.stealth_risk_percent}% AI
                </span>
              )}
              <span
                className={`text-xs font-bold px-3 py-1 rounded-full border ${
                  (surrogateReport.after.stealth_risk_percent ?? 100) <= 25
                    ? 'bg-emerald-950 text-emerald-300 border-emerald-700'
                    : (surrogateReport.after.stealth_risk_percent ?? 100) <= 50
                    ? 'bg-amber-950 text-amber-300 border-amber-700'
                    : 'bg-red-950 text-red-300 border-red-700'
                }`}
              >
                After: {surrogateReport.after.stealth_risk_percent ?? 'N/A'}% Stealth Risk
                {surrogateReport.risk_reduction_points > 0 ? ` (-${surrogateReport.risk_reduction_points} pts)` : ''}
              </span>
            </div>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <div className="bg-slate-800/80 border border-slate-700/80 p-3.5 rounded-xl">
              <span className="text-slate-400 text-xs block mb-1">Fakespot RoBERTa</span>
              <div className="text-xl font-bold font-mono text-emerald-400">
                {surrogateReport.after.classifiers?.fakespot !== undefined ? `${surrogateReport.after.classifiers.fakespot}%` : 'N/A'}
              </div>
              <span className="text-[10.5px] text-slate-400 block mt-1">AI probability</span>
            </div>
            <div className="bg-slate-800/80 border border-slate-700/80 p-3.5 rounded-xl">
              <span className="text-slate-400 text-xs block mb-1">RAID TMR RoBERTa</span>
              <div className="text-xl font-bold font-mono text-emerald-400">
                {surrogateReport.after.classifiers?.tmr !== undefined ? `${surrogateReport.after.classifiers.tmr}%` : 'N/A'}
              </div>
              <span className="text-[10.5px] text-slate-400 block mt-1">AI probability</span>
            </div>
            <div className="bg-slate-800/80 border border-slate-700/80 p-3.5 rounded-xl">
              <span className="text-slate-400 text-xs block mb-1">E5-Small LoRA</span>
              <div className="text-xl font-bold font-mono text-indigo-300">
                {surrogateReport.after.classifiers?.e5_small !== undefined ? `${surrogateReport.after.classifiers.e5_small}%` : 'N/A'}
              </div>
              <span className="text-[10.5px] text-slate-400 block mt-1">AI probability</span>
            </div>
            <div className="bg-slate-800/80 border border-slate-700/80 p-3.5 rounded-xl">
              <span className="text-slate-400 text-xs block mb-1">Fast-DetectGPT (GPT-2)</span>
              <div className="text-xl font-bold font-mono text-indigo-300">
                {surrogateReport.after.fast_detect_ai_percent !== null && surrogateReport.after.fast_detect_ai_percent !== undefined
                  ? `${surrogateReport.after.fast_detect_ai_percent}%`
                  : 'N/A'}
              </div>
              <span className="text-[10.5px] text-slate-400 block mt-1">
                z={surrogateReport.after.fast_detect_curvature ?? '—'} · ppl={surrogateReport.after.gpt2_perplexity ?? '—'}
              </span>
            </div>
            <div className="bg-slate-800/80 border border-slate-700/80 p-3.5 rounded-xl">
              <span className="text-slate-400 text-xs block mb-1">MiniLM Meaning Lock</span>
              <div className="text-xl font-bold font-mono text-emerald-300">
                {surrogateReport.after.semantic_similarity !== null && surrogateReport.after.semantic_similarity !== undefined
                  ? `${Math.round(surrogateReport.after.semantic_similarity * 100)}%`
                  : '—'}
              </div>
              <span className="text-[10.5px] text-slate-400 block mt-1">Cosine similarity vs source</span>
            </div>
          </div>

          {surrogateReport.after.flagged_sentences?.length > 0 && (
            <div className="bg-slate-800/60 border border-slate-700 rounded-xl p-3 space-y-1.5">
              <div className="text-xs font-bold text-amber-300">
                Remaining High-Risk Sentences Flagged Locally ({surrogateReport.after.flagged_sentences.length}):
              </div>
              <ul className="space-y-1 text-xs text-slate-300">
                {surrogateReport.after.flagged_sentences.slice(0, 4).map((fs, i) => (
                  <li key={i} className="flex items-start justify-between gap-2 bg-slate-900/60 px-2.5 py-1.5 rounded-lg">
                    <span className="line-clamp-2">{fs.sentence}</span>
                    <span className="font-mono text-[11px] font-bold text-amber-400 shrink-0">{fs.ai_percent}%</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {/* Detector metrics panel (Kiwix) */}
      {detectorMetrics && Object.keys(detectorMetrics).length > 0 && (
        <div className="bg-slate-900 text-white border border-slate-800 rounded-2xl p-6 shadow-md mb-8 space-y-4">
          <div className="flex flex-col md:flex-row md:items-center justify-between pb-3 border-b border-slate-800 gap-3">
            <div>
              <h2 className="text-base font-bold text-white flex items-center gap-2">
                <Sparkles className="text-indigo-400" size={18} />
                Kiwix Engine · Distributional Alignment Metrics
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Internal heuristic estimates, not measurements from third-party detectors.
              </p>
            </div>
            {detectorMetrics.anti_bypasser_compliance && (
              <span className="text-xs font-semibold px-3 py-1 rounded-full bg-emerald-950 text-emerald-300 border border-emerald-700 shrink-0">
                Anti-Bypasser Risk: {detectorMetrics.anti_bypasser_compliance}
              </span>
            )}
          </div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="bg-slate-800/80 border border-slate-700/80 p-3.5 rounded-xl">
              <span className="text-slate-400 text-xs block mb-1">Binoculars Ratio B(S)</span>
              <div className="text-xl font-bold font-mono text-emerald-400">{detectorMetrics.binoculars_ratio}</div>
              <span className="text-[10.5px] text-slate-400 block mt-1">{detectorMetrics.binoculars_status}</span>
            </div>
            <div className="bg-slate-800/80 border border-slate-700/80 p-3.5 rounded-xl">
              <span className="text-slate-400 text-xs block mb-1">DetectGPT Curvature d(x)</span>
              <div className="text-xl font-bold font-mono text-emerald-400">{detectorMetrics.detectgpt_curvature}</div>
              <span className="text-[10.5px] text-slate-400 block mt-1">{detectorMetrics.detectgpt_status}</span>
            </div>
            <div className="bg-slate-800/80 border border-slate-700/80 p-3.5 rounded-xl">
              <span className="text-slate-400 text-xs block mb-1">Bigram Novelty</span>
              <div className="text-xl font-bold font-mono text-indigo-300">{detectorMetrics.bigram_novelty_percent}%</div>
            </div>
            <div className="bg-slate-800/80 border border-slate-700/80 p-3.5 rounded-xl">
              <span className="text-slate-400 text-xs block mb-1">Total Variation Distance &Delta;</span>
              <div className="text-xl font-bold font-mono text-indigo-300">{detectorMetrics.total_variation_reduction}%</div>
            </div>
          </div>
        </div>
      )}

      {/* Quality report */}
      {qualityReport && (
        <div className="bg-white border border-slate-200 rounded-xl p-6 shadow-sm mb-8">
          <div className="flex flex-col md:flex-row md:items-center justify-between pb-4 border-b border-slate-200 gap-4 mb-6">
            <div>
              <h2 className="text-lg font-bold text-slate-800 flex items-center gap-2">
                <Activity className="text-indigo-600" size={20} />
                Writing Quality &amp; Style Review
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                10-dimensional evaluation of sentence rhythm, lexical diversity, and stock-phrasing.
              </p>
            </div>
            <div className="text-right">
              <span className="text-xs text-slate-500 block">Overall Quality Score</span>
              <span className="text-2xl font-black text-indigo-700">
                {qualityReport.overall_score}
                <span className="text-sm font-medium text-slate-400">/100</span>
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4 mb-6">
            {Object.entries(qualityReport.dimensions || {}).map(([key, dim]) => {
              const score = dim.score;
              const barColor = score >= 80 ? 'bg-emerald-500' : score >= 60 ? 'bg-indigo-500' : 'bg-amber-500';
              return (
                <div key={key} className="bg-slate-50 border border-slate-200 rounded-lg p-3">
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="font-semibold text-slate-700 truncate pr-1" title={dim.label}>{dim.label}</span>
                    <span className="font-bold text-slate-800">{score}</span>
                  </div>
                  <div className="w-full bg-slate-200 h-1.5 rounded-full overflow-hidden">
                    <div
                      className={`h-full ${barColor} transition-all duration-500`}
                      style={{ width: `${Math.min(100, Math.max(0, score))}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>

          {qualityReport.recommendations && qualityReport.recommendations.length > 0 && (
            <div className="bg-indigo-50/60 border border-indigo-100 rounded-xl p-4 mb-4">
              <h3 className="text-xs font-bold uppercase tracking-wider text-indigo-900 mb-2">Editorial Recommendations</h3>
              <ul className="text-xs text-indigo-950 space-y-1.5 list-disc list-inside">
                {qualityReport.recommendations.map((rec, i) => (
                  <li key={i}>{rec}</li>
                ))}
              </ul>
            </div>
          )}

          <p className="text-[11px] text-slate-400 italic">{qualityReport.disclaimer}</p>
        </div>
      )}

      {/* Grammar Check & Auto-Correction Modal */}
      <GrammarCheckModal
        isOpen={showGrammarModal}
        onClose={() => setShowGrammarModal(false)}
        originalText={outputText || inputText}
        grammarReport={grammarReport}
        onApplyCorrection={handleApplyGrammarCorrection}
      />

      {/* Humanized Text Preview, ZeroGPT & Grammar Verification Modal */}
      <HumanizedPreviewModal
        isOpen={showPreviewModal}
        onClose={() => setShowPreviewModal(false)}
        title="Humanized Draft Preview & Verification"
        originalText={inputText}
        humanizedText={outputText}
        initialZeroGptReport={zeroGptReport}
        iterationLog={iterationLog}
        metaInfo={metaInfo}
        versions={versions}
        recommendedVersionIndex={recommendedVersionIdx}
        onSelectVersionText={(txt, ver, idx) => {
          setOutputText(txt);
          if (typeof idx === 'number') setSelectedVersionIdx(idx);
          if (ver?.zerogpt) setZeroGptReport(ver.zerogpt);
        }}
        onApply={(updatedText) => setOutputText(updatedText)}
      />
    </div>
  );
}
