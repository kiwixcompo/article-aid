import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Bookmark,
  Trash2,
  ArrowRight,
  Search,
  Plus,
  Loader2,
  Tags,
  TrendingUp,
  Edit3,
  Check,
  X,
} from 'lucide-react';
import {
  getSavedTopics,
  saveTopic,
  updateSavedTopic,
  deleteSavedTopic,
} from '../api/topics';

const STATUS_BADGES = {
  saved: 'bg-amber-50 text-amber-800 border-amber-200',
  in_progress: 'bg-indigo-50 text-indigo-800 border-indigo-200',
  used: 'bg-emerald-50 text-emerald-800 border-emerald-200',
};

export default function SavedTopics() {
  const navigate = useNavigate();
  const [topics, setTopics] = useState([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');

  // Quick add form
  const [showAddForm, setShowAddForm] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newKeywords, setNewKeywords] = useState('');
  const [newNotes, setNewNotes] = useState('');
  const [savingNew, setSavingNew] = useState(false);

  // Inline note editing
  const [editingNoteId, setEditingNoteId] = useState(null);
  const [noteDraft, setNoteDraft] = useState('');

  const loadTopics = async () => {
    setLoading(true);
    try {
      const res = await getSavedTopics();
      setTopics(res.data || []);
    } catch {
      setTopics([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTopics();
  }, []);

  const handleAddTopic = async (e) => {
    e.preventDefault();
    if (!newTitle.trim()) return;
    setSavingNew(true);
    try {
      const res = await saveTopic({
        title: newTitle.trim(),
        keywords: newKeywords.trim() || null,
        notes: newNotes.trim() || null,
        trend_source: 'manual',
      });
      setTopics((prev) => [res.data, ...prev.filter((t) => t.id !== res.data.id)]);
      setNewTitle('');
      setNewKeywords('');
      setNewNotes('');
      setShowAddForm(false);
    } finally {
      setSavingNew(false);
    }
  };

  const handleDelete = async (id) => {
    try {
      await deleteSavedTopic(id);
      setTopics((prev) => prev.filter((t) => t.id !== id));
    } catch {
      // ignore
    }
  };

  const handleSaveNote = async (id) => {
    try {
      const res = await updateSavedTopic(id, { notes: noteDraft });
      setTopics((prev) => prev.map((t) => (t.id === id ? res.data : t)));
      setEditingNoteId(null);
    } catch {
      // ignore
    }
  };

  const handleStatusChange = async (id, status) => {
    try {
      const res = await updateSavedTopic(id, { status });
      setTopics((prev) => prev.map((t) => (t.id === id ? res.data : t)));
    } catch {
      // ignore
    }
  };

  const handleUseInManuscript = (topic) => {
    navigate('/projects/new', {
      state: {
        savedTopic: topic,
      },
    });
  };

  const filtered = topics.filter((t) => {
    const matchesStatus = statusFilter === 'all' || t.status === statusFilter;
    const q = searchTerm.trim().toLowerCase();
    const matchesSearch =
      !q ||
      t.title.toLowerCase().includes(q) ||
      (t.keywords || '').toLowerCase().includes(q) ||
      (t.notes || '').toLowerCase().includes(q);
    return matchesStatus && matchesSearch;
  });

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-6 sm:py-8 space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 text-[#7A1F2B]">
            <Bookmark size={18} />
            <span className="text-[11px] font-semibold uppercase tracking-[0.14em]">Topic Bank</span>
          </div>
          <h1 className="font-editorial text-xl sm:text-2xl lg:text-[28px] font-bold text-[#1C1B18] mt-1 leading-snug">
            Saved Research Topics
          </h1>
          <p className="text-xs text-[#6B6860] mt-1">
            Bookmark promising article titles, trending keywords, and research angles for later manuscripts.
          </p>
        </div>

        <button
          onClick={() => setShowAddForm((v) => !v)}
          className="inline-flex items-center justify-center gap-1.5 bg-[#7A1F2B] hover:bg-[#611722] text-white text-xs font-medium px-4 py-2.5 rounded-lg shadow-sm transition shrink-0"
        >
          <Plus size={14} />
          Save New Topic
        </button>
      </div>

      {/* Quick Add Form */}
      {showAddForm && (
        <form
          onSubmit={handleAddTopic}
          className="bg-white border border-[#E6E2D8] rounded-xl p-4 shadow-sm space-y-3"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold text-[#1C1B18]">Add Topic to Bank</h2>
            <button
              type="button"
              onClick={() => setShowAddForm(false)}
              className="text-[#6B6860] hover:text-[#1C1B18]"
            >
              <X size={14} />
            </button>
          </div>
          <input
            type="text"
            required
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            placeholder="Working article title..."
            className="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#7A1F2B]/30"
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              type="text"
              value={newKeywords}
              onChange={(e) => setNewKeywords(e.target.value)}
              placeholder="Keywords (comma-separated)"
              className="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#7A1F2B]/30"
            />
            <input
              type="text"
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
              placeholder="Notes or target journal idea (optional)"
              className="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#7A1F2B]/30"
            />
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingNew}
              className="inline-flex items-center gap-1.5 bg-[#7A1F2B] hover:bg-[#611722] disabled:opacity-60 text-white text-xs font-medium px-4 py-1.5 rounded-lg"
            >
              {savingNew ? <Loader2 size={13} className="animate-spin" /> : <Bookmark size={13} />}
              Save Topic
            </button>
          </div>
        </form>
      )}

      {/* Search & Filter */}
      <div className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-center justify-between bg-white border border-[#E6E2D8] rounded-xl p-3">
        <div className="relative flex-1">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#6B6860]" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search saved titles, keywords, or notes..."
            className="w-full pl-8 pr-3 py-1.5 text-xs border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#7A1F2B]/25"
          />
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {['all', 'saved', 'in_progress', 'used'].map((st) => (
            <button
              key={st}
              onClick={() => setStatusFilter(st)}
              className={`px-2.5 py-1 rounded-md text-[11px] font-medium capitalize transition ${
                statusFilter === st
                  ? 'bg-[#7A1F2B] text-white'
                  : 'bg-[#F3F0EA] text-[#545149] hover:bg-[#E6E2D8]'
              }`}
            >
              {st.replace('_', ' ')}
            </button>
          ))}
        </div>
      </div>

      {/* Topic Cards */}
      {loading ? (
        <div className="flex items-center justify-center py-16 text-[#6B6860] text-xs gap-2">
          <Loader2 size={16} className="animate-spin" />
          Loading saved topics...
        </div>
      ) : filtered.length === 0 ? (
        <div className="bg-white border border-dashed border-[#D8D2C5] rounded-xl p-10 text-center space-y-2">
          <Bookmark size={28} className="mx-auto text-[#B5AFA2]" />
          <p className="text-sm font-medium text-[#1C1B18]">No saved topics yet</p>
          <p className="text-xs text-[#6B6860] max-w-md mx-auto">
            Generate title ideas or explore Google Trends in New Manuscript and click "Save Topic" to store them here for later use.
          </p>
          <button
            onClick={() => navigate('/projects/new')}
            className="mt-2 inline-flex items-center gap-1.5 bg-[#7A1F2B] text-white text-xs font-medium px-4 py-2 rounded-lg"
          >
            Explore Topics & Trends
            <ArrowRight size={13} />
          </button>
        </div>
      ) : (
        <div className="grid gap-3">
          {filtered.map((topic) => (
            <div
              key={topic.id}
              className="bg-white border border-[#E6E2D8] rounded-xl p-4 shadow-sm hover:border-[#C9C1B2] transition space-y-2.5"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="space-y-1">
                  <h3 className="text-sm font-semibold text-[#1C1B18] leading-snug">
                    {topic.title}
                  </h3>
                  <div className="flex flex-wrap items-center gap-2 text-[10px]">
                    {topic.archetype && (
                      <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-100 font-medium">
                        {topic.archetype}
                      </span>
                    )}
                    {topic.trend_source && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-100 font-medium">
                        <TrendingUp size={10} />
                        {topic.trend_source.replace('_', ' ')}
                      </span>
                    )}
                    <select
                      value={topic.status}
                      onChange={(e) => handleStatusChange(topic.id, e.target.value)}
                      className={`px-2 py-0.5 rounded-full border font-medium cursor-pointer focus:outline-none ${
                        STATUS_BADGES[topic.status] || STATUS_BADGES.saved
                      }`}
                    >
                      <option value="saved">Saved</option>
                      <option value="in_progress">In Progress</option>
                      <option value="used">Used</option>
                    </select>
                  </div>
                </div>

                <button
                  onClick={() => handleDelete(topic.id)}
                  title="Delete saved topic"
                  className="p-1.5 rounded-md text-[#6B6860] hover:text-red-600 hover:bg-red-50 transition shrink-0"
                >
                  <Trash2 size={14} />
                </button>
              </div>

              {topic.benefit_summary && (
                <p className="text-xs text-[#545149] leading-relaxed">{topic.benefit_summary}</p>
              )}

              {topic.keywords && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <Tags size={12} className="text-[#6B6860] shrink-0" />
                  {topic.keywords
                    .split(',')
                    .map((k) => k.trim())
                    .filter(Boolean)
                    .map((kw, i) => (
                      <span
                        key={i}
                        className="text-[11px] px-2 py-0.5 rounded-md bg-[#F3F0EA] text-[#1C1B18]"
                      >
                        {kw}
                      </span>
                    ))}
                </div>
              )}

              {/* Notes */}
              <div className="pt-1 border-t border-[#F3F0EA] flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                {editingNoteId === topic.id ? (
                  <div className="flex items-center gap-1.5 flex-1">
                    <input
                      type="text"
                      value={noteDraft}
                      onChange={(e) => setNoteDraft(e.target.value)}
                      placeholder="Add research notes..."
                      className="flex-1 px-2.5 py-1 text-xs border border-gray-300 rounded-md focus:outline-none"
                    />
                    <button
                      onClick={() => handleSaveNote(topic.id)}
                      className="p-1 text-emerald-700 hover:bg-emerald-50 rounded"
                    >
                      <Check size={14} />
                    </button>
                    <button
                      onClick={() => setEditingNoteId(null)}
                      className="p-1 text-gray-500 hover:bg-gray-100 rounded"
                    >
                      <X size={14} />
                    </button>
                  </div>
                ) : (
                  <button
                    onClick={() => {
                      setEditingNoteId(topic.id);
                      setNoteDraft(topic.notes || '');
                    }}
                    className="inline-flex items-center gap-1 text-[11px] text-[#6B6860] hover:text-[#1C1B18] text-left"
                  >
                    <Edit3 size={11} />
                    <span>{topic.notes ? topic.notes : 'Add research note...'}</span>
                  </button>
                )}

                <button
                  onClick={() => handleUseInManuscript(topic)}
                  className="inline-flex items-center gap-1.5 bg-[#7A1F2B] hover:bg-[#611722] text-white text-xs font-medium px-3 py-1.5 rounded-lg transition shrink-0"
                >
                  Use in Manuscript
                  <ArrowRight size={13} />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
