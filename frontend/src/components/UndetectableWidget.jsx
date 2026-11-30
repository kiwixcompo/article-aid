import React, { useEffect, useState, useCallback } from 'react';
import { ShieldCheck, Copy, Check, RefreshCw, ExternalLink } from 'lucide-react';

const WIDGET_SCRIPT_PREFIX = 'https://widget.undetectable.ai/js/widget-loader.js';
const AFFILIATE_LINK = 'https://undetectable.ai/?_by=hi4km';

/**
 * Mounts the official Undetectable AI embed widget (#uai-widget) and dynamically
 * hydrates its loader script in document.head across React route/modal switches.
 */
export default function UndetectableWidget({
  textToCopy = '',
  variant = 'light',
  title = 'Undetectable AI Multi-Detector Widget',
  subtitle = 'Checks Grammarly, QuillBot, GPTZero, CopyLeaks, ZeroGPT & Originality via official widget',
  className = '',
}) {
  const [copied, setCopied] = useState(false);
  const [reloadNonce, setReloadNonce] = useState(0);

  const loadWidgetScript = useCallback(() => {
    // Remove any previously injected loader scripts so re-mounting re-initializes #uai-widget
    const existing = document.querySelectorAll(`script[src^="${WIDGET_SCRIPT_PREFIX}"]`);
    existing.forEach((node) => node.parentNode?.removeChild(node));

    const container = document.getElementById('uai-widget');
    if (container) {
      container.innerHTML = '';
    }

    const js = document.createElement('script');
    js.async = true;
    js.src = `${WIDGET_SCRIPT_PREFIX}?t=${Date.now()}`;
    document.getElementsByTagName('head')[0].appendChild(js);
    return js;
  }, []);

  useEffect(() => {
    const scriptNode = loadWidgetScript();
    return () => {
      if (scriptNode && scriptNode.parentNode) {
        scriptNode.parentNode.removeChild(scriptNode);
      }
    };
  }, [loadWidgetScript, reloadNonce]);

  const handleCopyText = () => {
    if (!textToCopy?.trim()) return;
    navigator.clipboard.writeText(textToCopy);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const isDark = variant === 'dark';

  return (
    <div
      className={`rounded-xl border overflow-hidden ${
        isDark
          ? 'bg-slate-900/95 border-slate-700/80 text-slate-100'
          : 'bg-white border-indigo-200/80 text-slate-900 shadow-xs'
      } ${className}`}
    >
      <div
        className={`px-3.5 py-2.5 border-b flex flex-wrap items-center justify-between gap-2 ${
          isDark
            ? 'bg-slate-950/70 border-slate-800'
            : 'bg-gradient-to-r from-indigo-50/90 to-emerald-50/70 border-indigo-100'
        }`}
      >
        <div className="flex items-center gap-2 min-w-0">
          <div
            className={`w-7 h-7 rounded-lg flex items-center justify-center shrink-0 ${
              isDark ? 'bg-indigo-500/20 text-indigo-300' : 'bg-indigo-100 text-indigo-700'
            }`}
          >
            <ShieldCheck size={15} />
          </div>
          <div className="min-w-0">
            <h4 className="text-xs font-bold truncate">{title}</h4>
            <p className={`text-[10.5px] truncate ${isDark ? 'text-slate-400' : 'text-slate-600'}`}>
              {subtitle}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {textToCopy?.trim() && (
            <button
              type="button"
              onClick={handleCopyText}
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold transition border ${
                isDark
                  ? 'bg-slate-800 hover:bg-slate-700 text-slate-200 border-slate-700'
                  : 'bg-white hover:bg-indigo-50 text-indigo-700 border-indigo-200'
              }`}
              title="Copy active output text to paste into the Undetectable widget"
            >
              {copied ? <Check size={12} className="text-emerald-500" /> : <Copy size={12} />}
              <span>{copied ? 'Copied Text!' : 'Copy Text for Widget'}</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setReloadNonce((n) => n + 1)}
            className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-medium transition border ${
              isDark
                ? 'bg-slate-800 hover:bg-slate-700 text-slate-300 border-slate-700'
                : 'bg-white hover:bg-slate-50 text-slate-600 border-slate-200'
            }`}
            title="Reload Undetectable AI Widget"
          >
            <RefreshCw size={11} />
            <span>Reload</span>
          </button>
          <a
            href={AFFILIATE_LINK}
            target="_blank"
            rel="noopener noreferrer"
            className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-medium transition border ${
              isDark
                ? 'bg-slate-800 hover:bg-slate-700 text-slate-300 border-slate-700'
                : 'bg-white hover:bg-slate-50 text-slate-600 border-slate-200'
            }`}
            title="Open Undetectable AI"
          >
            <ExternalLink size={11} />
          </a>
        </div>
      </div>

      <div className="p-3 bg-white min-h-[140px]">
        <div
          id="uai-widget"
          data-affiliate-link={AFFILIATE_LINK}
          className="w-full min-h-[120px]"
        />
      </div>
    </div>
  );
}
