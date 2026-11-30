import React, { useState, useEffect } from 'react';
import {
  Users,
  Plus,
  Trash2,
  Check,
  X,
  Mail,
  Building,
  GraduationCap,
  Save,
  ArrowUp,
  ArrowDown,
  Sparkles,
} from 'lucide-react';
import { updateProject } from '../api/projects';

export default function AuthorsModal({
  isOpen,
  onClose,
  project,
  onProjectUpdated,
}) {
  const [authors, setAuthors] = useState([]);
  const [saving, setSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);

  useEffect(() => {
    if (!project) return;
    let profile = {};
    if (project.journal_profile_json) {
      try {
        profile =
          typeof project.journal_profile_json === 'string'
            ? JSON.parse(project.journal_profile_json)
            : project.journal_profile_json;
      } catch {
        profile = {};
      }
    }

    if (profile.authors && Array.isArray(profile.authors) && profile.authors.length > 0) {
      setAuthors(profile.authors);
    } else if (profile.author_name || project.author_name) {
      setAuthors([
        {
          name: profile.author_name || project.author_name || '',
          department: profile.department || profile.author_affiliation || '',
          institution: profile.institution || '',
          email: profile.email || '',
          is_corresponding: true,
        },
      ]);
    } else {
      setAuthors([
        {
          name: '',
          department: '',
          institution: '',
          email: '',
          is_corresponding: true,
        },
      ]);
    }
  }, [project, isOpen]);

  const handleAuthorChange = (index, field, value) => {
    setAuthors((prev) => {
      const updated = [...prev];
      updated[index] = { ...updated[index], [field]: value };
      return updated;
    });
  };

  const handleAddAuthor = () => {
    setAuthors((prev) => [
      ...prev,
      {
        name: '',
        department: '',
        institution: '',
        email: '',
        is_corresponding: prev.length === 0,
      },
    ]);
  };

  const handleRemoveAuthor = (index) => {
    if (authors.length <= 1) {
      setAuthors([
        {
          name: '',
          department: '',
          institution: '',
          email: '',
          is_corresponding: true,
        },
      ]);
      return;
    }
    setAuthors((prev) => prev.filter((_, i) => i !== index));
  };

  const handleMove = (index, direction) => {
    const target = index + direction;
    if (target < 0 || target >= authors.length) return;
    setAuthors((prev) => {
      const copy = [...prev];
      const temp = copy[index];
      copy[index] = copy[target];
      copy[target] = temp;
      return copy;
    });
  };

  const handleSave = async () => {
    if (!project?.id) return;
    setSaving(true);
    try {
      let profile = {};
      if (project.journal_profile_json) {
        try {
          profile =
            typeof project.journal_profile_json === 'string'
              ? JSON.parse(project.journal_profile_json)
              : project.journal_profile_json;
        } catch {
          profile = {};
        }
      }

      // Filter empty names
      const validAuthors = authors.filter((a) => a.name && a.name.trim());
      const finalAuthors =
        validAuthors.length > 0
          ? validAuthors
          : [
              {
                name: 'Primary Investigator',
                department: '',
                institution: '',
                email: '',
                is_corresponding: true,
              },
            ];

      profile.authors = finalAuthors;
      profile.author_name = finalAuthors[0]?.name || '';
      profile.department = finalAuthors[0]?.department || '';
      profile.institution = finalAuthors[0]?.institution || '';

      const updatedPayload = {
        journal_profile_json: JSON.stringify(profile),
      };

      const res = await updateProject(project.id, updatedPayload);
      onProjectUpdated?.(res.data);
      setSaveSuccess(true);
      setTimeout(() => {
        setSaveSuccess(false);
        onClose?.();
      }, 1000);
    } catch {
      alert('Failed to save authors and affiliations.');
    } finally {
      setSaving(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-3 sm:p-5 overflow-y-auto">
      <div className="bg-white rounded-2xl max-w-2xl w-full shadow-2xl border border-gray-200 overflow-hidden animate-in fade-in zoom-in-95 duration-150 flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="px-5 py-4 bg-slate-900 text-white flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-indigo-500/20 text-indigo-400 border border-indigo-400/30">
              <Users size={18} />
            </div>
            <div>
              <h2 className="text-sm sm:text-base font-bold text-white tracking-tight">
                Authors & Affiliations
              </h2>
              <p className="text-xs text-slate-400">
                Carried onto exported Word documents (.docx), PDFs, and journal templates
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

        {/* Body list of authors */}
        <div className="p-5 sm:p-6 overflow-y-auto space-y-4 flex-1 bg-slate-50/50">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-gray-700 uppercase tracking-wider">
              Manuscript Authors ({authors.length})
            </span>
            <button
              type="button"
              onClick={handleAddAuthor}
              className="inline-flex items-center gap-1 text-xs font-semibold bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200/80 px-2.5 py-1 rounded-lg transition"
            >
              <Plus size={13} />
              <span>Add Author / Co-Author</span>
            </button>
          </div>

          {authors.map((author, idx) => (
            <div
              key={idx}
              className="bg-white border border-gray-200 rounded-xl p-4 shadow-2xs space-y-3 relative group"
            >
              <div className="flex items-center justify-between border-b border-gray-100 pb-2">
                <div className="flex items-center gap-2">
                  <span className="w-5 h-5 rounded-full bg-slate-100 text-slate-700 flex items-center justify-center text-[10px] font-bold">
                    {idx + 1}
                  </span>
                  <span className="text-xs font-bold text-gray-800">
                    {idx === 0 ? 'Primary Author / Lead Investigator' : `Co-Author ${idx + 1}`}
                  </span>
                </div>

                <div className="flex items-center gap-1">
                  {idx > 0 && (
                    <button
                      type="button"
                      onClick={() => handleMove(idx, -1)}
                      className="p-1 rounded text-gray-400 hover:text-gray-600 hover:bg-gray-100"
                      title="Move author up"
                    >
                      <ArrowUp size={13} />
                    </button>
                  )}
                  {idx < authors.length - 1 && (
                    <button
                      type="button"
                      onClick={() => handleMove(idx, 1)}
                      className="p-1 rounded text-gray-400 hover:text-gray-600 hover:bg-gray-100"
                      title="Move author down"
                    >
                      <ArrowDown size={13} />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => handleRemoveAuthor(idx)}
                    className="p-1 rounded text-gray-400 hover:text-red-600 hover:bg-red-50"
                    title="Remove author"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              </div>

              {/* Form Grid */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                {/* Full Name */}
                <div className="space-y-1">
                  <label className="block text-[11px] font-semibold text-gray-700">
                    Full Name <span className="text-red-500">*</span>
                  </label>
                  <div className="relative">
                    <input
                      type="text"
                      value={author.name}
                      onChange={(e) => handleAuthorChange(idx, 'name', e.target.value)}
                      placeholder="e.g. Dr. Alex Mercer, Ph.D."
                      className="w-full border border-gray-300 rounded-lg pl-8 pr-2.5 py-1.5 bg-white text-gray-900 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                    />
                    <GraduationCap size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400" />
                  </div>
                </div>

                {/* Department */}
                <div className="space-y-1">
                  <label className="block text-[11px] font-semibold text-gray-700">
                    Department
                  </label>
                  <div className="relative">
                    <input
                      type="text"
                      value={author.department}
                      onChange={(e) => handleAuthorChange(idx, 'department', e.target.value)}
                      placeholder="e.g. Department of Computer Science & AI"
                      className="w-full border border-gray-300 rounded-lg pl-8 pr-2.5 py-1.5 bg-white text-gray-900 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                    />
                    <Building size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400" />
                  </div>
                </div>

                {/* Institution / University */}
                <div className="space-y-1">
                  <label className="block text-[11px] font-semibold text-gray-700">
                    Institution / University
                  </label>
                  <input
                    type="text"
                    value={author.institution}
                    onChange={(e) => handleAuthorChange(idx, 'institution', e.target.value)}
                    placeholder="e.g. Carnegie Mellon University"
                    className="w-full border border-gray-300 rounded-lg px-2.5 py-1.5 bg-white text-gray-900 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  />
                </div>

                {/* Email Address */}
                <div className="space-y-1">
                  <label className="block text-[11px] font-semibold text-gray-700">
                    Email Address (Optional)
                  </label>
                  <div className="relative">
                    <input
                      type="email"
                      value={author.email}
                      onChange={(e) => handleAuthorChange(idx, 'email', e.target.value)}
                      placeholder="e.g. amercer@cmu.edu"
                      className="w-full border border-gray-300 rounded-lg pl-8 pr-2.5 py-1.5 bg-white text-gray-900 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                    />
                    <Mail size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400" />
                  </div>
                </div>
              </div>

              {/* Corresponding Author Checkbox */}
              <div className="pt-1 flex items-center gap-2">
                <input
                  type="checkbox"
                  id={`corresponding-${idx}`}
                  checked={Boolean(author.is_corresponding)}
                  onChange={(e) => handleAuthorChange(idx, 'is_corresponding', e.target.checked)}
                  className="rounded border-gray-300 text-indigo-600 focus:ring-indigo-500"
                />
                <label
                  htmlFor={`corresponding-${idx}`}
                  className="text-[11px] text-gray-600 font-medium cursor-pointer"
                >
                  Mark as Corresponding Author (will include contact email in footnote)
                </label>
              </div>
            </div>
          ))}

          {/* Quick Preview Box */}
          <div className="p-3 bg-indigo-50/70 rounded-xl border border-indigo-100 text-xs space-y-1">
            <span className="font-bold text-indigo-900 text-[11px] flex items-center gap-1.5">
              <Sparkles size={12} className="text-indigo-600" />
              Manuscript Author Citation Preview:
            </span>
            <p className="text-gray-800 text-[11.5px] italic">
              {authors.filter((a) => a.name.trim()).map((a) => a.name.trim()).join(', ') || 'No author name entered'}
            </p>
          </div>
        </div>

        {/* Footer Actions */}
        <div className="px-5 py-3 border-t border-gray-200 bg-white flex items-center justify-between shrink-0">
          <span className="text-[11px] text-gray-500">
            Changes apply across IEEE, Nature, Elsevier, and APA templates immediately.
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-1.5 border border-gray-300 rounded-xl text-xs font-semibold text-gray-700 hover:bg-gray-100 transition"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleSave}
              disabled={saving}
              className="flex items-center gap-1.5 px-4 py-1.5 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white rounded-xl text-xs font-bold shadow-xs transition"
            >
              {saveSuccess ? (
                <>
                  <Check size={14} className="text-emerald-300" />
                  <span>Saved!</span>
                </>
              ) : saving ? (
                <span>Saving…</span>
              ) : (
                <>
                  <Save size={14} />
                  <span>Save Authors</span>
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
