import React, { useState, useMemo, useEffect } from 'react';
import {
  Download,
  FileText,
  FileCode,
  Check,
  X,
  CheckSquare,
  Square,
  BookOpen,
  Sparkles,
  Loader2,
  FileCheck2,
  Layers,
  ArrowRight,
  Printer,
  ChevronRight,
} from 'lucide-react';
import { exportDocx, exportMarkdown, exportPdf } from '../api/export';

function stripHtml(html) {
  if (!html) return '';
  const tmp = document.createElement('div');
  tmp.innerHTML = html;
  return tmp.textContent || tmp.innerText || '';
}

function countWords(str) {
  if (!str) return 0;
  const clean = str.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
  return clean ? clean.split(/\s+/).filter(Boolean).length : 0;
}

const TEMPLATES = [
  { id: 'researchgate', name: 'ResearchGate Preprint', badge: 'Preprint' },
  { id: 'apa', name: 'APA 7th Edition', badge: 'Standard' },
  { id: 'ieee', name: 'IEEE Transactions', badge: '2-Column' },
  { id: 'nature', name: 'Nature / Springer', badge: 'Decimal' },
  { id: 'elsevier', name: 'Elsevier / ScienceDirect', badge: 'Peer-Review' },
  { id: 'acm', name: 'ACM Conference', badge: '2-Column' },
];

export default function ExportModal({
  isOpen,
  onClose,
  project,
  sections = [],
  references = [],
  initialSelectedSectionId = null,
}) {
  const [selectedIds, setSelectedIds] = useState([]);
  const [selectedTemplate, setSelectedTemplate] = useState('apa');
  const [includeReferences, setIncludeReferences] = useState(true);
  const [exportingType, setExportingType] = useState(null); // 'docx' | 'md' | 'pdf' | null
  const [error, setError] = useState('');

  // Calculate words per section
  const sectionWordCounts = useMemo(() => {
    const map = {};
    sections.forEach((sec) => {
      map[sec.id] = countWords(sec.content || '');
    });
    return map;
  }, [sections]);

  // Total words across selected sections
  const selectedWordCount = useMemo(() => {
    return selectedIds.reduce((sum, id) => sum + (sectionWordCounts[id] || 0), 0);
  }, [selectedIds, sectionWordCounts]);

  const totalWords = useMemo(() => {
    return sections.reduce((sum, sec) => sum + (sectionWordCounts[sec.id] || 0), 0);
  }, [sections, sectionWordCounts]);

  // Initialize selection when modal opens
  useEffect(() => {
    if (!isOpen) return;
    if (initialSelectedSectionId && sections.some((s) => s.id === initialSelectedSectionId)) {
      setSelectedIds([initialSelectedSectionId]);
    } else {
      // Default to all sections
      setSelectedIds(sections.map((s) => s.id));
    }
  }, [isOpen, initialSelectedSectionId, sections]);

  // ResearchGate target projects start with the ResearchGate preprint template
  useEffect(() => {
    if (!isOpen) return;
    if (project?.journal_name && /^research ?gate$/i.test(String(project.journal_name).trim())) {
      setSelectedTemplate('researchgate');
    }
  }, [isOpen, project?.journal_name]);

  if (!isOpen) return null;

  const toggleSelect = (id) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const selectAll = () => {
    setSelectedIds(sections.map((s) => s.id));
  };

  const selectCommittedOnly = () => {
    const committed = sections.filter((s) => s.is_committed).map((s) => s.id);
    setSelectedIds(committed.length > 0 ? committed : sections.map((s) => s.id));
  };

  const selectNone = () => {
    setSelectedIds([]);
  };

  const selectOnlySingle = (id) => {
    setSelectedIds([id]);
  };

  const handleDownload = async (type) => {
    if (selectedIds.length === 0) {
      setError('Please select at least one section to export.');
      return;
    }
    setError('');
    setExportingType(type);

    try {
      let res;
      let ext = 'docx';
      if (type === 'docx') {
        res = await exportDocx(project.id, selectedTemplate, selectedIds, includeReferences);
        ext = 'docx';
      } else if (type === 'md') {
        res = await exportMarkdown(project.id, selectedTemplate, selectedIds, includeReferences);
        ext = 'md';
      } else if (type === 'pdf') {
        res = await exportPdf(project.id, selectedTemplate, selectedIds, includeReferences);
        ext = 'pdf';
      }

      // Generate filename based on selection
      let filename = `${project?.title || 'manuscript'}`;
      if (selectedIds.length === 1) {
        const sec = sections.find((s) => s.id === selectedIds[0]);
        filename += `_${sec?.name || 'Section'}`;
      } else if (selectedIds.length < sections.length) {
        filename += `_${selectedIds.length}_Sections`;
      }
      filename = filename.replace(/[^\w\-]/g, '_') + `.${ext}`;

      const blob = new Blob([res.data]);
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', filename);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      console.error(err);
      setError(`Export failed: ${err?.response?.data?.detail || err.message}`);
    } finally {
      setExportingType(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-3 sm:p-5 overflow-y-auto animate-in fade-in duration-150">
      <div className="bg-white rounded-2xl max-w-2xl w-full shadow-2xl border border-gray-200 overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="px-6 py-4 bg-slate-900 text-white flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-indigo-500/20 text-indigo-400 border border-indigo-400/30">
              <Download size={18} />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-tight flex items-center gap-2">
                Export Sections & Manuscript
              </h2>
              <p className="text-xs text-slate-400">
                Select one section, multiple sections, or the full manuscript
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
          >
            <X size={18} />
          </button>
        </div>

        {/* Live Words & Selection Summary Bar */}
        <div className="bg-gradient-to-r from-indigo-50 via-purple-50 to-blue-50 border-b border-indigo-100 px-6 py-3.5 flex flex-wrap items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-3">
            <div className="bg-indigo-600 text-white px-3 py-1 rounded-xl text-xs font-bold shadow-xs flex items-center gap-1.5">
              <Layers size={13} />
              <span>{selectedIds.length} of {sections.length} Sections Selected</span>
            </div>

            <div className="bg-white border border-indigo-200/80 px-3 py-1 rounded-xl text-xs font-bold text-indigo-950 shadow-2xs">
              Chosen: <span className="text-indigo-600 font-extrabold">{selectedWordCount.toLocaleString()} words</span>
              <span className="text-gray-400 font-normal ml-1">
                ({Math.round((selectedWordCount / Math.max(1, totalWords)) * 100)}% of total)
              </span>
            </div>
          </div>

          {/* Quick Filter Buttons */}
          <div className="flex items-center gap-1.5 text-xs">
            <button
              onClick={selectAll}
              className="px-2.5 py-1 rounded-lg bg-white text-gray-700 hover:bg-indigo-50 hover:text-indigo-700 border border-gray-200 text-[11px] font-semibold transition"
            >
              Select All
            </button>
            <button
              onClick={selectCommittedOnly}
              className="px-2.5 py-1 rounded-lg bg-white text-gray-700 hover:bg-emerald-50 hover:text-emerald-700 border border-gray-200 text-[11px] font-semibold transition"
            >
              Committed Only
            </button>
            <button
              onClick={selectNone}
              className="px-2 py-1 rounded-lg text-gray-500 hover:text-gray-700 text-[11px] transition"
            >
              Clear
            </button>
          </div>
        </div>

        {/* Body Section List with Checkboxes and Word Counts */}
        <div className="p-6 overflow-y-auto space-y-2.5 flex-1 bg-slate-50/50">
          <div className="flex items-center justify-between text-xs font-semibold text-gray-500 uppercase tracking-wider mb-1">
            <span>Manuscript Section</span>
            <span>Words Selected</span>
          </div>

          {sections.map((sec, idx) => {
            const isChecked = selectedIds.includes(sec.id);
            const words = sectionWordCounts[sec.id] || 0;

            return (
              <div
                key={sec.id}
                onClick={() => toggleSelect(sec.id)}
                className={`p-3 rounded-xl border transition-all cursor-pointer flex items-center justify-between gap-3 ${
                  isChecked
                    ? 'bg-white border-indigo-400 shadow-xs ring-1 ring-indigo-400/40'
                    : 'bg-white/70 border-gray-200 hover:bg-white hover:border-gray-300'
                }`}
              >
                <div className="flex items-center gap-3 min-w-0">
                  <div
                    className={`w-5 h-5 rounded-md flex items-center justify-center shrink-0 border transition ${
                      isChecked
                        ? 'bg-indigo-600 border-indigo-600 text-white'
                        : 'border-gray-300 bg-white'
                    }`}
                  >
                    {isChecked && <Check size={13} strokeWidth={3} />}
                  </div>

                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-bold text-gray-900 truncate">
                        {idx + 1}. {sec.name}
                      </span>
                      {sec.is_committed ? (
                        <span className="text-[10px] bg-emerald-50 text-emerald-700 border border-emerald-200 px-1.5 py-0.2 rounded font-medium">
                          ✓ Committed
                        </span>
                      ) : (
                        <span className="text-[10px] bg-gray-100 text-gray-500 px-1.5 py-0.2 rounded font-medium">
                          Draft
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  <span
                    className={`font-mono text-xs px-2.5 py-1 rounded-lg border font-semibold ${
                      isChecked
                        ? 'bg-indigo-50 text-indigo-700 border-indigo-200'
                        : 'bg-gray-50 text-gray-500 border-gray-200'
                    }`}
                  >
                    {words.toLocaleString()} words
                  </span>

                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      selectOnlySingle(sec.id);
                    }}
                    className="text-[11px] text-gray-400 hover:text-indigo-600 underline font-medium"
                    title={`Select only ${sec.name} for export`}
                  >
                    Only this
                  </button>
                </div>
              </div>
            );
          })}

          {/* References Option */}
          {references.length > 0 && (
            <div
              onClick={() => setIncludeReferences(!includeReferences)}
              className={`p-3 rounded-xl border transition-all cursor-pointer flex items-center justify-between gap-3 mt-4 ${
                includeReferences
                  ? 'bg-purple-50/70 border-purple-300'
                  : 'bg-gray-50 border-gray-200 opacity-60'
              }`}
            >
              <div className="flex items-center gap-3">
                <div
                  className={`w-5 h-5 rounded-md flex items-center justify-center shrink-0 border transition ${
                    includeReferences
                      ? 'bg-purple-600 border-purple-600 text-white'
                      : 'border-gray-300 bg-white'
                  }`}
                >
                  {includeReferences && <Check size={13} strokeWidth={3} />}
                </div>
                <div>
                  <span className="text-xs font-bold text-gray-900 block">
                    References Appendix
                  </span>
                  <span className="text-[11px] text-gray-500">
                    Include formatted reference citations ledger ({references.length} verified sources)
                  </span>
                </div>
              </div>
              <span className="text-xs font-bold text-purple-700 bg-purple-100/70 px-2 py-0.5 rounded-lg border border-purple-200">
                {references.length} sources
              </span>
            </div>
          )}
        </div>

        {/* Options & Action Footer */}
        <div className="bg-white border-t border-gray-200 p-5 space-y-4 shrink-0">
          {error && (
            <div className="p-2.5 rounded-lg bg-red-50 text-red-700 text-xs border border-red-200">
              {error}
            </div>
          )}

          {/* Journal Template Selector */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold text-gray-700 flex items-center gap-1.5">
              <FileCheck2 size={14} className="text-indigo-600" />
              Journal Style:
            </span>
            <div className="flex flex-wrap gap-1">
              {TEMPLATES.map((tpl) => (
                <button
                  key={tpl.id}
                  onClick={() => setSelectedTemplate(tpl.id)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-semibold border transition ${
                    selectedTemplate === tpl.id
                      ? 'bg-indigo-600 text-white border-indigo-600 shadow-2xs'
                      : 'bg-gray-50 text-gray-600 border-gray-200 hover:bg-gray-100'
                  }`}
                >
                  {tpl.name}
                </button>
              ))}
            </div>
          </div>

          {/* Action Export Buttons */}
          <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-gray-100">
            <div className="text-xs text-gray-500">
              Exporting: <strong className="text-gray-800">{selectedIds.length} sections</strong> ({selectedWordCount.toLocaleString()} words)
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={() => handleDownload('md')}
                disabled={Boolean(exportingType) || selectedIds.length === 0}
                className="px-3.5 py-2 rounded-xl text-xs font-bold bg-gray-100 hover:bg-gray-200 text-gray-700 border border-gray-300 disabled:opacity-50 transition flex items-center gap-1.5"
              >
                {exportingType === 'md' ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <FileCode size={13} />
                )}
                <span>Export Markdown (.md)</span>
              </button>

              <button
                onClick={() => handleDownload('docx')}
                disabled={Boolean(exportingType) || selectedIds.length === 0}
                className="px-4 py-2 rounded-xl text-xs font-bold bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-500 hover:to-purple-500 text-white shadow-md disabled:opacity-50 transition flex items-center gap-1.5"
              >
                {exportingType === 'docx' ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <FileText size={13} />
                )}
                <span>Export Word (.docx)</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
