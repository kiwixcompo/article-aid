import React, { useEffect, useRef, useState } from 'react';
import { Sparkles, Copy, Check, RefreshCw, ArrowDownToLine, Wand2 } from 'lucide-react';
import { restoreAndRepairTables } from '../utils/tableFormat';

const WIDGET_ID = 'ef45e3e930b2430597734e7fe1cf2ebf';
const WIDGET_SCRIPT_SRC = 'https://widgets.cleverhumanizer.ai/widget.js';

/**
 * Seamless Clever Humanizer embed component.
 * Automatically mounts the official Clever Humanizer widget whenever a section
 * scores above 0% AI (not 100% human written), pre-syncs protected prose, and
 * repairs/restores any table structure when applying the humanized output back.
 */
export default function CleverHumanizerWidget({
  text = '',
  aiPercent = null,
  onApply,
  compact = false,
}) {
  const hostRef = useRef(null);
  const [copied, setCopied] = useState(false);
  const [syncedToWidget, setSyncedToWidget] = useState(false);
  const [capturedOutput, setCapturedOutput] = useState('');
  const [manualOutput, setManualOutput] = useState('');

  // Ensure the Clever Humanizer widget script executes/hydrates when mounted dynamically
  const hydrateWidgetScript = () => {
    const existing = document.querySelector(`script[src="${WIDGET_SCRIPT_SRC}"]`);
    if (existing) {
      // Remove and re-append a fresh script tag so newly mounted [data-clever-widget] divs initialize
      const parent = existing.parentNode;
      if (parent) {
        parent.removeChild(existing);
      }
    }
    const script = document.createElement('script');
    script.src = WIDGET_SCRIPT_SRC;
    script.async = true;
    document.body.appendChild(script);
  };

  useEffect(() => {
    hydrateWidgetScript();
  }, []);

  // Push current section text into any same-origin textarea/contenteditable rendered by the widget,
  // and postMessage any rendered widget iframe.
  const pushTextToWidget = () => {
    if (!text || !hostRef.current) return false;
    let pushed = false;

    const inputEl = hostRef.current.querySelector('textarea, [contenteditable="true"], input[type="text"]');
    if (inputEl) {
      if (inputEl.tagName === 'TEXTAREA' || inputEl.tagName === 'INPUT') {
        const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
        if (setter && inputEl.tagName === 'TEXTAREA') {
          setter.call(inputEl, text);
        } else {
          inputEl.value = text;
        }
        inputEl.dispatchEvent(new Event('input', { bubbles: true }));
        inputEl.dispatchEvent(new Event('change', { bubbles: true }));
      } else {
        inputEl.textContent = text;
        inputEl.dispatchEvent(new Event('input', { bubbles: true }));
      }
      pushed = true;
    }

    const iframe = hostRef.current.querySelector('iframe');
    if (iframe?.contentWindow) {
      try {
        iframe.contentWindow.postMessage(
          { type: 'clever-humanizer-set-text', widgetId: WIDGET_ID, text },
          '*'
        );
      } catch {
        // Ignore cross-origin postMessage restrictions
      }
    }

    if (pushed) setSyncedToWidget(true);
    return pushed;
  };

  useEffect(() => {
    if (!text) return;
    const t1 = setTimeout(() => pushTextToWidget(), 600);
    const t2 = setTimeout(() => pushTextToWidget(), 1800);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
    };
  }, [text]);

  // Listen for widget postMessage outputs or hydrated DOM output updates
  useEffect(() => {
    const onMessage = (event) => {
      const payload = event?.data;
      if (!payload || typeof payload !== 'object') return;
      if (
        String(event.origin || '').includes('cleverhumanizer') ||
        payload.widgetId === WIDGET_ID ||
        payload.type?.toString().toLowerCase().includes('clever')
      ) {
        const out = payload.humanizedText || payload.output || payload.result || payload.text;
        if (typeof out === 'string' && out.trim() && out.trim() !== text.trim()) {
          const repaired = restoreAndRepairTables(text, out);
          setCapturedOutput(repaired);
          setManualOutput(repaired);
        }
      }
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, [text]);

  useEffect(() => {
    if (!hostRef.current) return undefined;
    const observer = new MutationObserver(() => {
      pushTextToWidget();
      const textareas = hostRef.current?.querySelectorAll('textarea') || [];
      if (textareas.length >= 2) {
        const outVal = (textareas[1]?.value || '').trim();
        if (outVal && outVal !== text.trim()) {
          const repaired = restoreAndRepairTables(text, outVal);
          setCapturedOutput(repaired);
          setManualOutput(repaired);
        }
      }
    });
    observer.observe(hostRef.current, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [text]);

  const handleCopySource = async () => {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard failures
    }
    pushTextToWidget();
  };

  const handleApplyToSection = (rawOut) => {
    const chosen = (rawOut || capturedOutput || manualOutput || '').trim();
    if (!chosen) return;
    const fixed = restoreAndRepairTables(text, chosen);
    onApply?.(fixed);
  };

  return (
    <div className="rounded-xl border border-[#D8D3C8] bg-[#FCFBF8] shadow-xs overflow-hidden">
      <div className="px-3.5 py-2.5 bg-[#F3F0EA] border-b border-[#E6E2D8] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-lg bg-[#7A1F2B] text-white">
            <Wand2 size={13} />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-[#1C1B18]">
                Clever Humanizer Auto-Shield
              </span>
              {aiPercent !== null && aiPercent !== undefined && (
                <span className="text-[10.5px] font-semibold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 border border-amber-200">
                  {aiPercent}% AI detected — Needs humanization
                </span>
              )}
              {syncedToWidget && (
                <span className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                  Synced
                </span>
              )}
            </div>
            <p className="text-[11px] text-[#5C574D]">
              Activated automatically because draft has not achieved 100% human-written status. Tables are preserved &amp; repaired on apply.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={handleCopySource}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium bg-white border border-[#D8D3C8] text-[#1C1B18] hover:bg-[#FAF8F4] transition cursor-pointer"
            title="Copy current section text (with intact Markdown tables) and sync to widget"
          >
            {copied ? <Check size={12} className="text-emerald-600" /> : <Copy size={12} />}
            <span>{copied ? 'Copied & Synced' : 'Copy Section Text'}</span>
          </button>
          <button
            type="button"
            onClick={hydrateWidgetScript}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-medium bg-white border border-[#D8D3C8] text-[#5C574D] hover:text-[#1C1B18] transition cursor-pointer"
            title="Reload Clever Humanizer Widget"
          >
            <RefreshCw size={11} />
          </button>
        </div>
      </div>

      <div className={`p-3 space-y-3 ${compact ? 'max-h-[420px] overflow-y-auto' : ''}`}>
        {/* Official Clever Humanizer Embed */}
        <div
          ref={hostRef}
          className="rounded-lg border border-[#E6E2D8] bg-white p-2 min-h-[120px]"
        >
          <div
            data-clever-widget={WIDGET_ID}
            data-theme="light"
          />
        </div>

        {/* Apply / Output bridge (works both automatically on postMessage/DOM capture and via quick paste) */}
        {onApply && (
          <div className="rounded-lg border border-[#E6E2D8] bg-white p-2.5 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-semibold text-[#1C1B18] flex items-center gap-1.5">
                <Sparkles size={12} className="text-[#7A1F2B]" />
                <span>Apply Clever Humanizer Output to Section (auto-repairs tables)</span>
              </span>
              {capturedOutput && (
                <button
                  type="button"
                  onClick={() => handleApplyToSection(capturedOutput)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-semibold bg-[#7A1F2B] hover:bg-[#611722] text-white transition cursor-pointer"
                >
                  <ArrowDownToLine size={11} />
                  <span>Apply Captured Output</span>
                </button>
              )}
            </div>
            <div className="flex gap-2 items-start">
              <textarea
                rows={2}
                value={manualOutput}
                onChange={(e) => setManualOutput(e.target.value)}
                placeholder="Humanized output from Clever Humanizer (auto-captured if supported by widget, or paste here)..."
                className="flex-1 text-xs border border-[#D8D3C8] rounded-md p-2 bg-[#FAF8F4] text-[#1C1B18] focus:outline-none focus:ring-1 focus:ring-[#7A1F2B]"
              />
              <button
                type="button"
                disabled={!manualOutput.trim()}
                onClick={() => handleApplyToSection(manualOutput)}
                className="px-3 py-2 rounded-md text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-white transition shrink-0 cursor-pointer"
              >
                Apply &amp; Fix Tables
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
