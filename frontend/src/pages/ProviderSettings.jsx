import React, { useEffect, useState } from 'react';
import { Shield, CheckCircle2, XCircle, Zap, Cpu, Sparkles, RefreshCw, AlertCircle } from 'lucide-react';
import { getProviders, getUsage } from '../api/humanize';

export default function ProviderSettings() {
  const [providers, setProviders] = useState([]);
  const [usage, setUsage] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const fetchData = async () => {
    try {
      const [provRes, usageRes] = await Promise.all([getProviders(), getUsage()]);
      setProviders(provRes.data?.providers || []);
      setUsage(usageRes.data || null);
    } catch (err) {
      console.error('Failed to load settings:', err);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  const handleRefresh = () => {
    setRefreshing(true);
    fetchData();
  };

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-6 sm:py-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-6 border-b border-slate-200 gap-4 mb-8">
        <div>
          <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#7A1F2B] block mb-1">
            Engine Configuration
          </span>
          <h1 className="font-editorial text-xl sm:text-2xl lg:text-[28px] font-bold text-[#1C1B18] flex items-center gap-2 leading-snug">
            <Cpu className="text-indigo-600 shrink-0" size={24} />
            <span>AI Provider &amp; Free-Tier Settings</span>
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-1">
            Manage multi-provider routing, check credential status, and monitor free-tier usage.
          </p>
        </div>
        <button
          onClick={handleRefresh}
          disabled={refreshing}
          className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 text-xs sm:text-sm font-medium text-slate-600 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors shadow-sm shrink-0 self-start sm:self-auto"
        >
          <RefreshCw size={14} className={refreshing ? 'animate-spin' : ''} />
          Refresh Status
        </button>
      </div>

      {/* Free Tier Policy Banner */}
      <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-5 mb-8 flex items-start gap-3">
        <Shield className="text-emerald-600 shrink-0 mt-0.5" size={20} />
        <div className="text-sm">
          <h3 className="font-semibold text-emerald-900">Zero-Cost Free-Only Policy Active</h3>
          <p className="text-emerald-700 mt-0.5">
            The application is locked in <strong>free-only mode</strong> (<code className="text-xs bg-emerald-100 px-1 py-0.5 rounded font-mono">HUMANIZER_FREE_ONLY=true</code>).
            It will never trigger paid upgrades or unexpected billing. Free routing prioritizes Groq, Google AI Studio (Gemini Flash &amp; Gemma 3 27B), NVIDIA NIM, OpenRouter, Cloudflare Workers AI, and the free <code className="text-xs bg-emerald-100 px-1 py-0.5 rounded font-mono">jialinyyzz/humanizer</code> ZeroGPU Space with automatic failover.
          </p>
          {usage && (
            <div className="mt-3 flex flex-wrap gap-4 text-xs font-medium text-emerald-800">
              <span className="bg-emerald-100/70 px-2.5 py-1 rounded-md">
                Words Processed Today: {usage.total_words_out?.toLocaleString() || 0} / {usage.daily_word_limit?.toLocaleString()}
              </span>
              <span className="bg-emerald-100/70 px-2.5 py-1 rounded-md">
                Words Remaining: {usage.words_remaining?.toLocaleString() || 0}
              </span>
              <span className="bg-emerald-100/70 px-2.5 py-1 rounded-md">
                Requests Logged: {usage.total_requests || 0}
              </span>
            </div>
          )}
        </div>
      </div>

      {/* Providers Grid */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-8">
        {providers.map((p) => {
          const isPrimary = p.is_primary;
          const isConf = p.configured;

          return (
            <div
              key={p.id}
              className={`rounded-xl border p-5 bg-white shadow-sm flex flex-col justify-between transition-all ${
                isConf ? 'border-slate-300 ring-1 ring-slate-200' : 'border-slate-200 bg-slate-50/50'
              }`}
            >
              <div>
                <div className="flex items-center justify-between mb-3">
                  <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    {p.id}
                  </span>
                  {isConf ? (
                    <span className="inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                      <CheckCircle2 size={12} />
                      Configured
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full bg-slate-200 text-slate-600">
                      <XCircle size={12} />
                      Unconfigured
                    </span>
                  )}
                </div>

                <h3 className="font-bold text-slate-800 text-base mb-1">{p.name}</h3>
                <p className="text-xs text-slate-500 mb-3">
                  Default Model: <code className="font-mono text-slate-700">{p.default_model}</code>
                </p>

                {isPrimary && (
                  <div className="mb-3">
                    <span className="inline-flex items-center gap-1 text-xs font-medium px-2 py-1 rounded bg-indigo-50 text-indigo-700 border border-indigo-200">
                      <Zap size={12} />
                      Primary Engine (Default)
                    </span>
                  </div>
                )}
              </div>

              <div className="pt-4 border-t border-slate-100 text-xs text-slate-500">
                {p.id === 'groq' && (
                  <p>Reusing your active Groq API key and existing model configuration.</p>
                )}
                {p.id === 'gemini' && (
                  <p>
                    {isConf
                      ? 'Active (Google AI Studio: Gemini Flash & Gemma 3 27B IT up to 14.4K RPD). Available for primary/backbone selection and automatic failover.'
                      : 'Free cardless tier (Gemini 2.5 Flash + Gemma 3 27B IT up to 14.4K RPD). Add GEMINI_API_KEY in backend/.env or top-bar Key modal to activate.'}
                  </p>
                )}
                {p.id === 'nvidia' && (
                  <p>
                    {isConf
                      ? 'Active (NVIDIA NIM Build API: Nemotron 3.5 Lightning, Gemma 3 12B, Mistral Large 4). Available for primary/backbone selection and failover.'
                      : 'Free cardless prototyping tier from build.nvidia.com. Add NVIDIA_API_KEY in backend/.env or top-bar Key modal to activate.'}
                  </p>
                )}
                {p.id === 'jialinyyzz' && (
                  <p>
                    Free 12B Gemma 4 humanizer hosted on HuggingFace ZeroGPU Space (~700w chunks). Add optional HUGGINGFACE_API_KEY to raise daily ZeroGPU quota; falls back automatically to free cloud LLMs if quota hits.
                  </p>
                )}
                {p.id === 'cloudflare' && (
                  <p>
                    {isConf
                      ? 'Active. Uses Cloudflare free 10k daily neurons allocation.'
                      : 'Optional free tier. Add CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in backend/.env to activate.'}
                  </p>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Configuration Guide */}
      <div className="bg-white border border-slate-200 rounded-xl p-6 shadow-sm">
        <h2 className="text-lg font-bold text-slate-800 mb-2 flex items-center gap-2">
          <Sparkles className="text-indigo-600" size={18} />
          Backend Environment Configuration Reference
        </h2>
        <p className="text-xs text-slate-500 mb-4">
          All API credentials remain securely locked on your backend inside <code className="font-mono text-slate-700 bg-slate-100 px-1 py-0.5 rounded">backend/.env</code>. Keys are never transmitted to or exposed in the frontend.
        </p>

        <div className="bg-slate-900 text-slate-200 p-4 rounded-lg font-mono text-xs overflow-x-auto leading-relaxed">
          <p className="text-slate-400"># Primary Engine (Already active)</p>
          <p>GROQ_API_KEY=gsk_***</p>
          <br />
          <p className="text-slate-400"># Google AI Studio (Free Cardless Tier: Gemini 2.5 Flash + Gemma 3 27B IT @ 14.4K RPD)</p>
          <p>GEMINI_API_KEY=</p>
          <p>GEMINI_MODEL=gemini-2.5-flash</p>
          <br />
          <p className="text-slate-400"># NVIDIA NIM (Free Cardless Prototyping API via build.nvidia.com)</p>
          <p>NVIDIA_API_KEY=</p>
          <p>NVIDIA_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b</p>
          <br />
          <p className="text-slate-400"># jialinyyzz/humanizer HF ZeroGPU Space (No key required; HF token boosts daily quota)</p>
          <p>HUGGINGFACE_API_KEY=</p>
          <p>JIALINYYZZ_SPACE_URL=https://jialinyyzz-humanizer.hf.space</p>
          <br />
          <p className="text-slate-400"># Cloudflare Workers AI (Optional Free Tier: 10k neurons/day)</p>
          <p>CLOUDFLARE_ACCOUNT_ID=</p>
          <p>CLOUDFLARE_API_TOKEN=</p>
          <p>CLOUDFLARE_MODEL=@cf/meta/llama-3.1-8b-instruct</p>
          <br />
          <p className="text-slate-400"># Free-Only Policy Enforcement</p>
          <p>HUMANIZER_FREE_ONLY=true</p>
          <p>HUMANIZER_DAILY_LIMIT=25000</p>
          <br />
          <p className="text-slate-400"># Optional Undetectable AI Multi-Detector (ai-detect.undetectable.ai)</p>
          <p>UNDETECTABLE_API_KEY=</p>
        </div>
      </div>
    </div>
  );
}
