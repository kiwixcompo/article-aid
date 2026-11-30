// Shared provider definitions for Drafting/Review (LLM_PROVIDERS)
// and Humanization Studio / Modals (HUMANIZER_PROVIDERS + CLOUD_BACKBONES).

export const LLM_PROVIDERS = [
  {
    id: 'groq',
    label: 'Groq',
    tag: '(Recommended / Free Tier)',
    models: ['openai/gpt-oss-120b', 'openai/gpt-oss-20b', 'qwen/qwen3.8-27b'],
    keyUrl: 'https://console.groq.com/keys',
    keyName: 'Groq API Key',
    keyPlaceholder: 'gsk_...',
    recommendation: {
      bestFor: 'Fast academic drafting, rapid section iteration, and strict instruction following',
      recommendedModels: ['openai/gpt-oss-120b', 'qwen/qwen3.8-27b'],
      why: '120B/27B reasoning weights follow complex pre-AI house-style rules and inline citation constraints without drifting, while Groq LPU inference returns full sections in seconds.',
    },
  },
  {
    id: 'gemini',
    label: 'Google AI Studio (Gemini & Gemma)',
    tag: '(Free · Up to 14.4K RPD)',
    models: ['gemini-3.5-flash', 'gemini-3.5-flash-lite', 'gemini-2.5-flash', 'gemini-2.5-pro'],
    keyUrl: 'https://aistudio.google.com/app/apikey',
    keyName: 'Google AI Studio API Key',
    keyPlaceholder: 'AIza...',
    recommendation: {
      bestFor: 'Long-context literature synthesis, thesis-to-article extraction, and high daily quota',
      recommendedModels: ['gemini-3.5-flash', 'gemini-3.5-flash-lite', 'gemini-2.5-flash'],
      why: 'Large context windows hold dozens of reference abstracts/PDFs at once for accurate citation grounding, while current 3.5/2.5 Flash models balance speed, scholarly coherence, and free RPD.',
    },
  },
  {
    id: 'nvidia',
    label: 'NVIDIA NIM',
    tag: '(Free Prototyping · No Card)',
    models: [
      'meta/llama-3.3-70b-instruct',
      'nvidia/llama-3.1-nemotron-70b-instruct',
      'mistralai/mistral-large-2-instruct',
      'google/gemma-2-27b-it',
    ],
    keyUrl: 'https://build.nvidia.com/explore/discover',
    keyName: 'NVIDIA Build API Key',
    keyPlaceholder: 'nvapi-...',
    recommendation: {
      bestFor: 'Technical/computational papers, Methods sections, and structured prose without a card',
      recommendedModels: ['meta/llama-3.3-70b-instruct', 'nvidia/llama-3.1-nemotron-70b-instruct'],
      why: 'Llama 3.3 70B and Nemotron 70B excel at precise technical vocabulary, parameter tables, and formal passive/declarative academic phrasing.',
    },
  },
  {
    id: 'openrouter',
    label: 'OpenRouter',
    tag: '(Free Tier)',
    models: [
      'openrouter/free',
      'meta-llama/llama-3.3-70b-instruct:free',
      'qwen/qwen3-32b:free',
      'meta-llama/llama-3.3-70b-instruct',
      'meta-llama/llama-3.1-8b-instruct',
    ],
    keyUrl: 'https://openrouter.ai/keys',
    keyName: 'OpenRouter API Key',
    keyPlaceholder: 'sk-or-...',
    recommendation: {
      bestFor: 'Comparing multiple models or switching seamlessly between :free and paid flagship LLMs',
      recommendedModels: ['openrouter/free', 'meta-llama/llama-3.3-70b-instruct'],
      why: 'openrouter/free automatically routes to a live working free model without stale slug 404s, while Llama 3.3 70B produces natural, non-repetitive scholarly prose with strong citation fidelity.',
    },
  },
  {
    id: 'mistral',
    label: 'Mistral',
    tag: '(API Key)',
    models: ['mistral-small-latest', 'open-mistral-7b', 'mistral-large-latest'],
    keyUrl: 'https://console.mistral.ai/api-keys',
    keyName: 'Mistral API Key',
    keyPlaceholder: '...',
    recommendation: {
      bestFor: 'Concise European/international journal prose and multilingual scholarly editing',
      recommendedModels: ['mistral-large-latest', 'mistral-small-latest'],
      why: 'Mistral models avoid overly ornate LLM clichés and maintain tight, formal paragraph structure suited to European clinical and technical journals.',
    },
  },
  {
    id: 'cohere',
    label: 'Cohere',
    tag: '(Trial Key)',
    models: ['command-r-plus', 'command-r'],
    keyUrl: 'https://dashboard.cohere.com/api-keys',
    keyName: 'Cohere API Key',
    keyPlaceholder: '...',
    recommendation: {
      bestFor: 'Source-grounded writing and strict adherence to supplied reference notes',
      recommendedModels: ['command-r-plus', 'command-r'],
      why: 'Command R+ is specifically tuned for retrieval-augmented synthesis, keeping claims anchored to your verified references rather than hallucinating facts.',
    },
  },
  {
    id: 'together',
    label: 'Together AI',
    tag: '(API Key)',
    models: ['meta-llama/Llama-3-70b-chat-hf', 'mistralai/Mixtral-8x7B-Instruct-v0.1'],
    keyUrl: 'https://api.together.xyz/settings/api-keys',
    keyName: 'Together AI API Key',
    keyPlaceholder: '...',
    recommendation: {
      bestFor: 'Open-weight 70B+ drafting with consistent academic tone across long sections',
      recommendedModels: ['meta-llama/Llama-3-70b-chat-hf'],
      why: '70B open-weight Llama models deliver steady, predictable academic cadence and handle multi-paragraph methods and discussion sections reliably.',
    },
  },
  {
    id: 'huggingface',
    label: 'HuggingFace Token',
    tag: '(ZeroGPU Quota / Router)',
    models: ['meta-llama/Llama-3.3-70B-Instruct', 'Qwen/Qwen2.5-72B-Instruct', 'meta-llama/Llama-3.1-8B-Instruct'],
    keyUrl: 'https://huggingface.co/settings/tokens',
    keyName: 'HuggingFace User Token (also boosts jialinyyzz Space quota)',
    keyPlaceholder: 'hf_...',
    recommendation: {
      bestFor: 'Inference Providers Router chat models and boosting ZeroGPU humanizer quota',
      recommendedModels: ['meta-llama/Llama-3.3-70B-Instruct', 'Qwen/Qwen2.5-72B-Instruct'],
      why: 'Routes through HuggingFace Inference Providers (v1/chat/completions) for reliable 70B+ scholarly drafting while also boosting ZeroGPU Space limits.',
    },
  },
  {
    id: 'ollama',
    label: 'Ollama',
    tag: '(Optional Local Service)',
    models: ['llama3', 'mistral', 'phi3', 'gemma'],
    keyUrl: null,
    keyName: 'Local Ollama Service',
    recommendation: {
      bestFor: '100% private local drafting on unpublished thesis data or sensitive clinical datasets',
      recommendedModels: ['llama3', 'mistral'],
      why: 'Runs completely offline on your machine so sensitive manuscripts and thesis PDFs never leave localhost.',
    },
  },
  {
    id: 'offline',
    label: 'Offline Algorithmic Humanizer',
    tag: '(Zero-Dependency / No Key Needed)',
    models: ['heuristic-rule-engine-v2'],
    keyUrl: null,
    keyName: 'Built-in Local Offline Engine',
    recommendation: {
      bestFor: 'Instant zero-dependency cleanup when no API key or internet is available',
      recommendedModels: ['heuristic-rule-engine-v2'],
      why: 'Applies deterministic academic style rules offline in milliseconds without external model calls.',
    },
  },
];

export const CLOUD_BACKBONE_OPTIONS = [
  { id: 'auto', label: 'Auto (Groq → Google AI Studio → NVIDIA NIM → OpenRouter)' },
  { id: 'groq', label: 'Groq (Free Tier — Primary)' },
  { id: 'gemini', label: 'Google AI Studio (Gemini Flash / Gemma 3 27B IT)' },
  { id: 'nvidia', label: 'NVIDIA NIM (Free Prototyping API)' },
  { id: 'openrouter', label: 'OpenRouter (:free)' },
  { id: 'cloudflare', label: 'Cloudflare Workers AI (10K Neurons/day)' },
];

export const CLEVER_WRITING_STYLES = [
  { id: 'normal', label: 'Normal' },
  { id: 'clear_structured', label: 'Clear & Structured' },
];

export const STEALTH_TIERS = [
  {
    id: 'basic',
    label: 'Basic',
    hint: 'Fast single-pass structural rewrite + local CPU surrogate audit',
  },
  {
    id: 'stealth',
    label: 'Stealth',
    hint: 'Best-of-3 cross-family rewrite + blind re-authoring + sentence surgery',
  },
  {
    id: 'undetectable',
    label: 'Undetectable',
    hint: 'Best-of-4 multi-family ensemble + blind distill-compose + 3 surgical passes',
  },
];

export const STEALTH_READABILITY_OPTIONS = [
  'High School',
  'University',
  'Doctorate',
  'Journalist',
  'Marketing',
];

export const STEALTH_PURPOSE_OPTIONS = [
  'Academic Paper',
  'Essay',
  'Article',
  'General Writing',
  'Report',
  'Marketing Material',
  'Story',
  'Cover Letter',
  'Business Material',
  'Legal Material',
];

export const HUMANIZER_PROVIDERS = [
  {
    id: 'kiwix',
    label: 'Kiwix Humanizer (Human Discourse + Stealth Ensemble + ZeroGPT Loop) — RECOMMENDED',
    models: ['kiwix-stealth', 'kiwix-undetectable', 'kiwix-basic'],
    supportsBackbone: true,
    supportsStealthControls: true,
    description:
      'Kiwix v3 multi-stage engine: proposition distillation, pre-AI human discourse scaffolds, empirical scholarly syntax, local CPU ONNX surrogate ranking (Fakespot/TMR/E5/MiniLM), and closed-loop live ZeroGPT sentence surgery.',
  },
  {
    id: 'stealth',
    label: 'Stealth Mode (Cloud + Local CPU Surrogate Ensemble)',
    models: ['stealth-stealth', 'stealth-undetectable', 'stealth-basic'],
    supportsBackbone: true,
    supportsStealthControls: true,
    description:
      'Adversarial Best-of-N engine using cross-family free cloud LLMs guided locally on CPU by Fakespot RoBERTa, RAID TMR, E5-Small LoRA, GPT-2 Fast-DetectGPT curvature, and MiniLM semantic similarity.',
  },
  {
    id: 'clever',
    label: 'Clever AI Style Humanizer (Normal / Clear & Structured)',
    models: ['clever-normal', 'clever-clear-structured'],
    supportsBackbone: true,
    supportsWritingStyle: true,
    description:
      'Rewrites prose using your configured LLM backbone in Clever AI’s Normal or Clear & Structured mode, automatically replacing section text and re-checking ZeroGPT.',
  },
];

export function getHumanizerProviderMeta(id) {
  return HUMANIZER_PROVIDERS.find((p) => p.id === id) || HUMANIZER_PROVIDERS[0];
}
