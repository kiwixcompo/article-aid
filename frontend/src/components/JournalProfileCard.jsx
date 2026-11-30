import React from 'react';
import { BookOpen, AlertCircle } from 'lucide-react';

export default function JournalProfileCard({ profile }) {
  if (!profile) {
    return (
      <div className="rounded-lg border border-dashed border-gray-300 p-4 text-center text-sm text-gray-400">
        No journal profile loaded yet.
      </div>
    );
  }

  const { journal_name, citation_style, sections = [], word_limits = {}, abstract_type, notes } = profile;

  return (
    <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
      {/* Header */}
      <div className="bg-indigo-50 border-b border-indigo-100 px-4 py-3 flex items-center gap-2">
        <BookOpen size={16} className="text-indigo-600" />
        <span className="font-semibold text-indigo-800 text-sm truncate">{journal_name || 'Journal Profile'}</span>
      </div>

      <div className="p-4 space-y-3 text-sm">
        {citation_style && (
          <div className="flex items-center gap-2">
            <span className="text-gray-500 w-32 shrink-0">Citation style:</span>
            <span className="font-medium text-gray-800">{citation_style}</span>
          </div>
        )}
        {abstract_type && (
          <div className="flex items-center gap-2">
            <span className="text-gray-500 w-32 shrink-0">Abstract type:</span>
            <span className="font-medium text-gray-800">{abstract_type}</span>
          </div>
        )}

        {/* Sections */}
        {sections.length > 0 && (
          <div>
            <p className="text-gray-500 mb-1">Sections:</p>
            <ul className="space-y-1">
              {sections.map((sec, i) => (
                <li key={i} className="flex items-center justify-between bg-gray-50 rounded px-3 py-1">
                  <span className="text-gray-700">{sec.name || sec}</span>
                  {word_limits[sec.name || sec] && (
                    <span className="text-indigo-600 text-xs">{word_limits[sec.name || sec]} words</span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

        {notes && (
          <div className="flex gap-2 bg-amber-50 border border-amber-100 rounded p-2">
            <AlertCircle size={14} className="text-amber-500 mt-0.5 shrink-0" />
            <span className="text-amber-700 text-xs">{notes}</span>
          </div>
        )}
      </div>
    </div>
  );
}
