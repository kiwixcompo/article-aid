"""
services/stealth_surrogate.py — Local CPU Multi-Detector Surrogate Ensemble & Semantic Guard.

Implements the training-free Adversarial Paraphrasing (arXiv:2506.07001) and StealthRL
(arXiv:2602.08934) surrogate evaluation layer using quantized ONNX models on CPU:
  1. `hbhanushali/fakespot-ai-detector-onnx` (RoBERTa AI-text classifier; low academic FP)
  2. `onnx-community/tmr-ai-text-detector-ONNX` (Target-Mining RoBERTa trained on RAID)
  3. `onnx-community/e5-small-lora-ai-generated-detector-ONNX` (fast E5-small LoRA detector)
  4. `Xenova/gpt2` (quantized causal LM for analytic Fast-DetectGPT curvature & perplexity)
  5. `Xenova/all-MiniLM-L6-v2` (quantized semantic similarity guard)

Runs purely via `onnxruntime` + `tokenizers` + `numpy` (no PyTorch runtime DLLs required),
with `enable_cpu_mem_arena=False` and graceful low-memory recovery so it executes cleanly
on 8-12 GB CPU machines.
"""
from __future__ import annotations

import gc
import json
import logging
import math
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

logger = logging.getLogger(__name__)

# Calibrated classifier weights favoring lowest false-positive bias on scholarly prose
CLASSIFIER_SPECS: Tuple[Dict[str, Any], ...] = (
    {
        "key": "fakespot",
        "label": "Fakespot RoBERTa",
        "repo": "hbhanushali/fakespot-ai-detector-onnx",
        "onnx_file": "onnx/model_quantized.onnx",
        "max_length": 512,
        "pad_id": 1,
        "ai_index": 1,
        "weight": 0.45,
    },
    {
        "key": "tmr",
        "label": "RAID TMR RoBERTa",
        "repo": "onnx-community/tmr-ai-text-detector-ONNX",
        "onnx_file": "onnx/model_quantized.onnx",
        "max_length": 512,
        "pad_id": 1,
        "ai_index": 1,
        "weight": 0.30,
    },
    {
        "key": "e5_small",
        "label": "E5-Small LoRA Detector",
        "repo": "onnx-community/e5-small-lora-ai-generated-detector-ONNX",
        "onnx_file": "onnx/model_quantized.onnx",
        "max_length": 512,
        "pad_id": 0,
        "ai_index": 1,
        "weight": 0.25,
    },
)

GPT2_SPEC = {
    "key": "gpt2",
    "label": "Fast-DetectGPT (GPT-2)",
    "repo": "Xenova/gpt2",
    "onnx_file": "onnx/decoder_model_quantized.onnx",
    "max_length": 512,
}

EMBED_SPEC = {
    "key": "minilm",
    "label": "MiniLM-L6-v2 Semantic Guard",
    "repo": "Xenova/all-MiniLM-L6-v2",
    "onnx_file": "onnx/model_quantized.onnx",
    "max_length": 256,
    "pad_id": 0,
}

# Fast-DetectGPT analytic discrepancy calibration (verified empirically on academic text)
FAST_DETECT_MIDPOINT = 0.65
FAST_DETECT_SCALE = 0.55

# Minimum and maximum GPT-2 perplexity bounds for fluency protection
FLUENCY_PPL_FLOOR = 14.0
FLUENCY_PPL_CEIL = 260.0


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exps = np.exp(shifted)
    return exps / np.maximum(exps.sum(axis=-1, keepdims=True), 1e-12)


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def _hf_download(repo: str, filename: str) -> str:
    from huggingface_hub import hf_hub_download

    try:
        return hf_hub_download(repo, filename, local_files_only=True)
    except Exception:
        return hf_hub_download(repo, filename)


def _split_word_windows(text: str, window_words: int = 260) -> List[str]:
    """Split long passages into sentence-aligned windows under model token ceilings."""
    clean = (text or "").strip()
    if not clean:
        return []
    words = clean.split()
    if len(words) <= window_words:
        return [clean]

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean) if s.strip()]
    if len(sentences) <= 1:
        return [" ".join(words[i : i + window_words]) for i in range(0, len(words), window_words)]

    windows: List[str] = []
    cur: List[str] = []
    cur_wc = 0
    for sent in sentences:
        swc = len(sent.split())
        if cur and cur_wc + swc > window_words:
            windows.append(" ".join(cur))
            cur = [sent]
            cur_wc = swc
        else:
            cur.append(sent)
            cur_wc += swc
    if cur:
        windows.append(" ".join(cur))
    return windows


def _strip_tokens_for_semantic(text: str) -> str:
    cleaned = re.sub(r"__AID_TOKEN_\d+__|__CORE_TOKEN_\d+__|\[\[TABLE_BLOCK_\d+\]\]", " ", text or "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _available_commit_mb() -> Optional[int]:
    """Return available OS commit / pagefile headroom in MB (Windows), or None if unknown."""
    if os.name != "nt":
        return None
    try:
        import ctypes

        class _MEMSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        st = _MEMSTATUSEX()
        st.dwLength = ctypes.sizeof(_MEMSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return int(st.ullAvailPageFile // (1024 * 1024))
    except Exception:
        return None
    return None


@dataclass
class _OnnxBundle:
    session: Any
    tokenizer: Any
    config: Dict[str, Any]
    input_names: List[str]
    output_names: List[str]


class _OnnxModelPool:
    """Thread-safe lazy ONNX Runtime session cache with low-memory fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: Dict[str, _OnnxBundle] = {}

    @staticmethod
    def _build_session(model_path: str):
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(4, max(1, os.cpu_count() or 2))
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = False
        opts.enable_mem_pattern = False
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
        return ort.InferenceSession(model_path, sess_options=opts, providers=["CPUExecutionProvider"])

    def get(
        self,
        key: str,
        repo: str,
        onnx_file: str,
        max_length: int = 512,
        pad_id: Optional[int] = None,
        enable_padding: bool = True,
    ) -> _OnnxBundle:
        with self._lock:
            if key in self._cache:
                return self._cache[key]

            avail_mb = _available_commit_mb()
            # Keep the lightweight classifiers + MiniLM warm in RAM unless commit is critically low (< 900 MB)
            # or we are loading GPT-2 (whose 50K-vocab LM head needs extra dequantize workspace).
            if avail_mb is not None and ((avail_mb < 900) or (key == "gpt2" and avail_mb < 1600)) and self._cache:
                self._evict_except_set(set())

            from tokenizers import Tokenizer

            cfg_path = _hf_download(repo, "config.json")
            tok_path = _hf_download(repo, "tokenizer.json")
            model_path = _hf_download(repo, onnx_file)

            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)

            tok = Tokenizer.from_file(tok_path)
            tok.enable_truncation(max_length=max_length)
            if enable_padding:
                resolved_pad = cfg.get("pad_token_id", 0) if pad_id is None else pad_id
                tok.enable_padding(pad_id=int(resolved_pad))

            try:
                sess = self._build_session(model_path)
            except Exception as exc:
                # Reclaim non-target cached sessions if commit space is tight on Windows CPU
                if "alloc" in str(exc).lower() or "memory" in str(exc).lower() or "paging" in str(exc).lower():
                    self._evict_except(keep_key=key)
                    sess = self._build_session(model_path)
                else:
                    raise

            bundle = _OnnxBundle(
                session=sess,
                tokenizer=tok,
                config=cfg,
                input_names=[i.name for i in sess.get_inputs()],
                output_names=[o.name for o in sess.get_outputs()],
            )
            self._cache[key] = bundle
            return bundle

    def evict_all(self, keep_keys: Optional[set[str]] = None) -> None:
        with self._lock:
            self._evict_except_set(keep_keys or set())

    def _evict_except(self, keep_key: str) -> None:
        self._evict_except_set({keep_key})

    def _evict_except_set(self, keep_keys: set[str]) -> None:
        drop = [k for k in self._cache if k not in keep_keys]
        for k in drop:
            del self._cache[k]
        if drop:
            gc.collect()


_GLOBAL_POOL = _OnnxModelPool()


class StealthSurrogateEnsemble:
    """
    Multi-detector local CPU surrogate ensemble + MiniLM semantic similarity guard.

    All scoring methods accept batches of texts so Best-of-N candidate evaluation
    runs in ~1-2 seconds on standard 4-core CPUs.
    """

    def __init__(
        self,
        pool: Optional[_OnnxModelPool] = None,
        classifier_specs: Tuple[Dict[str, Any], ...] = CLASSIFIER_SPECS,
        custom_classifier_fn: Optional[Callable[[str, List[str]], List[float]]] = None,
        custom_curvature_fn: Optional[Callable[[str], Tuple[float, float]]] = None,
        custom_similarity_fn: Optional[Callable[[str, List[str]], List[float]]] = None,
    ) -> None:
        self._pool = pool or _GLOBAL_POOL
        self._classifier_specs = classifier_specs
        self._custom_classifier_fn = custom_classifier_fn
        self._custom_curvature_fn = custom_curvature_fn
        self._custom_similarity_fn = custom_similarity_fn

    def _run_classifier_batch(self, spec: Dict[str, Any], texts: List[str]) -> List[float]:
        if self._custom_classifier_fn is not None:
            return self._custom_classifier_fn(spec["key"], texts)

        bundle = self._pool.get(
            key=spec["key"],
            repo=spec["repo"],
            onnx_file=spec["onnx_file"],
            max_length=spec["max_length"],
            pad_id=spec["pad_id"],
            enable_padding=True,
        )
        encs = bundle.tokenizer.encode_batch(texts)
        input_ids = np.array([e.ids for e in encs], dtype=np.int64)
        attention_mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        feed: Dict[str, Any] = {"input_ids": input_ids, "attention_mask": attention_mask}
        if "token_type_ids" in bundle.input_names:
            feed["token_type_ids"] = np.zeros_like(input_ids)

        out_name = "logits" if "logits" in bundle.output_names else bundle.output_names[0]
        logits = bundle.session.run([out_name], feed)[0]
        probs = _softmax(logits)
        ai_idx = int(spec.get("ai_index", 1))
        return [float(row[ai_idx]) for row in probs]

    def score_classifiers_batch(self, texts: List[str]) -> Dict[str, List[float]]:
        """
        Score a batch of texts across all enabled neural classifier surrogates.
        Long texts are automatically windowed and length-weighted.
        Returns {classifier_key: [ai_prob_for_text_i, ...]}.
        """
        if not texts:
            return {spec["key"]: [] for spec in self._classifier_specs}

        # Flatten into windows so arbitrary-length sections are scored completely
        all_windows: List[str] = []
        slices: List[Tuple[int, int, List[int]]] = []
        for t in texts:
            wins = _split_word_windows(t, window_words=260) or [t or " "]
            start = len(all_windows)
            all_windows.extend(wins)
            weights = [max(1, len(w.split())) for w in wins]
            slices.append((start, start + len(wins), weights))

        results: Dict[str, List[float]] = {}
        for spec in self._classifier_specs:
            try:
                win_scores = self._run_classifier_batch(spec, all_windows)
                agg: List[float] = []
                for start, end, wts in slices:
                    sub = win_scores[start:end]
                    total_w = max(1, sum(wts))
                    agg.append(sum(s * w for s, w in zip(sub, wts)) / total_w)
                results[spec["key"]] = agg
            except Exception as exc:
                logger.warning("Surrogate classifier '%s' skipped: %s", spec["key"], exc)
        return results

    def compute_fast_detect_gpt(self, text: str) -> Tuple[float, float]:
        """
        Compute exact Fast-DetectGPT analytic sampling discrepancy d(x) and GPT-2 perplexity
        in a single forward pass without sampling loops.

        Returns (discrepancy_z, perplexity).
        """
        if self._custom_curvature_fn is not None:
            return self._custom_curvature_fn(text)

        windows = _split_word_windows(text, window_words=280)
        if not windows:
            return 0.0, 50.0

        bundle = self._pool.get(
            key=GPT2_SPEC["key"],
            repo=GPT2_SPEC["repo"],
            onnx_file=GPT2_SPEC["onnx_file"],
            max_length=GPT2_SPEC["max_length"],
            enable_padding=False,
        )

        discs: List[float] = []
        ppls: List[float] = []
        weights: List[int] = []

        for win in windows:
            enc = bundle.tokenizer.encode(win)
            if len(enc.ids) < 6:
                continue
            ids = np.array([enc.ids[:512]], dtype=np.int64)
            mask = np.array([enc.attention_mask[:512]], dtype=np.int64)
            feed: Dict[str, Any] = {"input_ids": ids, "attention_mask": mask}
            if "position_ids" in bundle.input_names:
                feed["position_ids"] = np.arange(ids.shape[1], dtype=np.int64)[None, :]

            try:
                logits = bundle.session.run(["logits"], feed)[0][0, :-1, :]
            except Exception as exc:
                if "alloc" in str(exc).lower() or "memory" in str(exc).lower():
                    self._pool.evict_all(keep_keys={GPT2_SPEC["key"]})
                    logits = bundle.session.run(["logits"], feed)[0][0, :-1, :]
                else:
                    raise

            labels = ids[0, 1:]
            chosen_vals: List[float] = []
            mu_vals: List[float] = []
            var_vals: List[float] = []

            # Compute row-by-row log-softmax to avoid huge (T, V) float32 allocations
            for i in range(logits.shape[0]):
                row = logits[i]
                row_max = float(row.max())
                exps = np.exp(row - row_max)
                sum_exps = float(exps.sum())
                log_z = row_max + math.log(max(sum_exps, 1e-12))
                lprobs = row - log_z
                probs = exps / max(sum_exps, 1e-12)
                chosen_vals.append(float(lprobs[labels[i]]))
                mu = float((probs * lprobs).sum())
                var = max(0.0, float((probs * (lprobs * lprobs)).sum()) - mu * mu)
                mu_vals.append(mu)
                var_vals.append(var)

            chosen_arr = np.array(chosen_vals, dtype=np.float64)
            mu_arr = np.array(mu_vals, dtype=np.float64)
            denom = math.sqrt(max(sum(var_vals), 1e-6))
            disc = float((chosen_arr - mu_arr).sum() / denom)
            ppl = float(math.exp(min(20.0, max(-20.0, -float(chosen_arr.mean())))))
            discs.append(disc)
            ppls.append(ppl)
            weights.append(len(enc.ids))

        if not discs:
            return 0.0, 50.0
        total_w = max(1, sum(weights))
        avg_disc = sum(d * w for d, w in zip(discs, weights)) / total_w
        avg_ppl = sum(p * w for p, w in zip(ppls, weights)) / total_w
        return avg_disc, avg_ppl

    @staticmethod
    def discrepancy_to_ai_prob(discrepancy: float, perplexity: float) -> float:
        """Convert Fast-DetectGPT discrepancy z-score + perplexity into calibrated P(AI) in [0, 1]."""
        p_curv = _sigmoid((discrepancy - FAST_DETECT_MIDPOINT) / FAST_DETECT_SCALE)
        # Very low perplexity (<45) reinforces predictability; high perplexity lowers it modestly
        if perplexity < 42.0:
            ppl_adj = min(0.12, (42.0 - perplexity) / 200.0)
        elif perplexity > 95.0:
            ppl_adj = -min(0.10, (perplexity - 95.0) / 800.0)
        else:
            ppl_adj = 0.0
        return max(0.0, min(1.0, p_curv + ppl_adj))

    def compute_similarities(self, reference_text: str, candidates: List[str]) -> List[float]:
        """Compute MiniLM cosine similarity between `reference_text` and each candidate."""
        if not candidates:
            return []
        if self._custom_similarity_fn is not None:
            return self._custom_similarity_fn(reference_text, candidates)

        try:
            bundle = self._pool.get(
                key=EMBED_SPEC["key"],
                repo=EMBED_SPEC["repo"],
                onnx_file=EMBED_SPEC["onnx_file"],
                max_length=EMBED_SPEC["max_length"],
                pad_id=EMBED_SPEC["pad_id"],
                enable_padding=True,
            )
            cleaned_ref = _strip_tokens_for_semantic(reference_text) or reference_text
            cleaned_cands = [_strip_tokens_for_semantic(c) or c for c in candidates]
            all_texts = [cleaned_ref, *cleaned_cands]
            encs = bundle.tokenizer.encode_batch(all_texts)
            ids = np.array([e.ids for e in encs], dtype=np.int64)
            mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
            feed: Dict[str, Any] = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in bundle.input_names:
                feed["token_type_ids"] = np.zeros_like(ids)

            hidden = bundle.session.run(None, feed)[0]
            mask_exp = mask[:, :, None].astype(np.float32)
            pooled = (hidden * mask_exp).sum(axis=1) / np.maximum(mask_exp.sum(axis=1), 1e-9)
            norms = np.linalg.norm(pooled, axis=-1, keepdims=True)
            embs = pooled / np.maximum(norms, 1e-9)
            ref_vec = embs[0]
            sims = [float(np.clip(np.dot(ref_vec, embs[i + 1]), 0.0, 1.0)) for i in range(len(candidates))]
            return sims
        except Exception as exc:
            logger.warning("MiniLM semantic guard fallback to lexical overlap: %s", exc)
            ref_words = set(re.findall(r"\b\w+\b", reference_text.lower()))
            fallback_sims: List[float] = []
            for cand in candidates:
                c_words = set(re.findall(r"\b\w+\b", cand.lower()))
                if not ref_words or not c_words:
                    fallback_sims.append(0.0)
                else:
                    fallback_sims.append(len(ref_words & c_words) / max(1, len(ref_words | c_words)))
            return fallback_sims

    def evaluate_batch(
        self,
        texts: List[str],
        reference_text: Optional[str] = None,
        include_gpt2: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Evaluate a batch of candidate texts across neural classifiers, Fast-DetectGPT curvature,
        and semantic similarity against `reference_text`.
        """
        if not texts:
            return []

        clf_scores = self.score_classifiers_batch(texts)

        sims: List[Optional[float]]
        if reference_text and reference_text.strip():
            sims = [round(s, 4) for s in self.compute_similarities(reference_text, texts)]
        else:
            sims = [None] * len(texts)

        out: List[Dict[str, Any]] = []
        for idx, txt in enumerate(texts):
            per_clf: Dict[str, float] = {}
            weighted_sum = 0.0
            weight_total = 0.0
            for spec in self._classifier_specs:
                key = spec["key"]
                if key in clf_scores and idx < len(clf_scores[key]):
                    p = clf_scores[key][idx]
                    per_clf[key] = round(p * 100.0, 1)
                    weighted_sum += p * float(spec["weight"])
                    weight_total += float(spec["weight"])

            neural_prob = (weighted_sum / weight_total) if weight_total > 0 else 0.5

            disc = None
            ppl = None
            fd_prob = None
            if include_gpt2:
                try:
                    disc_val, ppl_val = self.compute_fast_detect_gpt(txt)
                    disc = round(disc_val, 3)
                    ppl = round(ppl_val, 2)
                    fd_prob = self.discrepancy_to_ai_prob(disc_val, ppl_val)
                except Exception as exc:
                    logger.warning("Fast-DetectGPT scoring skipped: %s", exc)

            if fd_prob is not None:
                combined_prob = 0.68 * neural_prob + 0.32 * fd_prob
            else:
                combined_prob = neural_prob

            # Fluency guardrail against high-perplexity garbled outputs
            fluency_penalty = 0.0
            if ppl is not None and ppl > FLUENCY_PPL_CEIL:
                fluency_penalty = min(25.0, (ppl - FLUENCY_PPL_CEIL) / 20.0)

            risk_pct = round(min(100.0, max(0.0, combined_prob * 100.0 + fluency_penalty)), 1)

            out.append({
                "stealth_risk_percent": risk_pct,
                "human_confidence_percent": round(100.0 - risk_pct, 1),
                "neural_ensemble_ai_percent": round(neural_prob * 100.0, 1),
                "classifiers": per_clf,
                "fast_detect_curvature": disc,
                "fast_detect_ai_percent": round(fd_prob * 100.0, 1) if fd_prob is not None else None,
                "gpt2_perplexity": ppl,
                "semantic_similarity": sims[idx],
            })
        return out

    def evaluate_text(
        self,
        text: str,
        reference_text: Optional[str] = None,
        include_gpt2: bool = True,
        include_sentences: bool = True,
        sentence_threshold: float = 0.55,
    ) -> Dict[str, Any]:
        """Full local CPU surrogate audit on a single passage, with optional sentence attribution."""
        t0 = time.time()
        clean = (text or "").strip()
        if not clean:
            return {
                "ok": False,
                "error": "Input text cannot be empty.",
                "stealth_risk_percent": None,
                "human_confidence_percent": None,
            }

        res = self.evaluate_batch([clean], reference_text=reference_text, include_gpt2=include_gpt2)[0]
        flagged_sentences: List[Dict[str, Any]] = []
        if include_sentences:
            flagged_sentences = self.find_flagged_sentences(clean, threshold=sentence_threshold, max_sentences=10)

        return {
            "ok": True,
            **res,
            "flagged_sentences": flagged_sentences,
            "flagged_count": len(flagged_sentences),
            "models_active": list(res["classifiers"].keys()) + (["gpt2_fast_detect"] if res["fast_detect_curvature"] is not None else []),
            "elapsed_sec": round(time.time() - t0, 2),
        }

    def find_flagged_sentences(
        self,
        text: str,
        threshold: float = 0.55,
        max_sentences: int = 8,
    ) -> List[Dict[str, Any]]:
        """
        Identify individual sentences scoring highest on the local neural classifiers.
        Short sentences (< 10 words) are evaluated with a neighbor-context window so
        RoBERTa classifiers receive sufficient syntactic context.
        """
        paras = [p.strip() for p in re.split(r"\n{2,}", text or "") if p.strip()]
        flat_items: List[Tuple[int, int, str, str]] = []  # (para_idx, sent_idx, sent, eval_window)
        for pi, p in enumerate(paras):
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", p) if s.strip()]
            for si, s in enumerate(sents):
                if len(s.split()) < 4:
                    continue
                window = s
                if len(s.split()) < 12 and len(sents) > 1:
                    prev_s = sents[si - 1] if si > 0 else ""
                    next_s = sents[si + 1] if si + 1 < len(sents) else ""
                    window = " ".join(x for x in (prev_s, s, next_s) if x).strip()
                flat_items.append((pi, si, s, window))

        if not flat_items:
            return []

        windows = [item[3] for item in flat_items]
        clf_scores = self.score_classifiers_batch(windows)
        flagged: List[Dict[str, Any]] = []

        for idx, (pi, si, sent, _) in enumerate(flat_items):
            w_sum = 0.0
            w_tot = 0.0
            for spec in self._classifier_specs:
                k = spec["key"]
                if k in clf_scores and idx < len(clf_scores[k]):
                    w_sum += clf_scores[k][idx] * float(spec["weight"])
                    w_tot += float(spec["weight"])
            prob = (w_sum / w_tot) if w_tot > 0 else 0.0
            if prob >= threshold:
                flagged.append({
                    "para_index": pi,
                    "sent_index": si,
                    "sentence": sent,
                    "ai_percent": round(prob * 100.0, 1),
                })

        flagged.sort(key=lambda item: item["ai_percent"], reverse=True)
        return flagged[:max_sentences]


_DEFAULT_SURROGATE: Optional[StealthSurrogateEnsemble] = None
_SURROGATE_LOCK = threading.Lock()


def get_stealth_surrogate() -> StealthSurrogateEnsemble:
    global _DEFAULT_SURROGATE
    with _SURROGATE_LOCK:
        if _DEFAULT_SURROGATE is None:
            _DEFAULT_SURROGATE = StealthSurrogateEnsemble()
        return _DEFAULT_SURROGATE
