import React, { useEffect, useMemo, useState } from 'react';
import {
  Search,
  Award,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  ExternalLink,
  SlidersHorizontal,
  Sparkles,
  Loader2,
  Bot,
  DollarSign,
  Zap,
} from 'lucide-react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { getProjects, updateProject, createProject } from '../api/projects';
import { recommendJournals, assessJournalFit, syncJournalSections } from '../api/journal';

function getImmediacyGuidance(indexVal) {
  const v = Number(indexVal || 0);
  if (v >= 2.0) return 'Very Fast (≥2.0): High-velocity journal; typical first decision ~2–4 weeks.';
  if (v >= 1.0) return 'Moderate–Fast (1.0–1.9): Active readership; typical first decision ~4–8 weeks.';
  if (v >= 0.5) return 'Standard (0.5–0.9): Steady review pace; typical first decision ~8–14 weeks.';
  return 'Slower (<0.5): Niche/archival pace; typical first decision ~3–6 months.';
}

export default function JournalFinder() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const qProjectId = searchParams.get('projectId') || '';
  const qTitle = searchParams.get('title') || '';

  const [projects, setProjects] = useState([]);
  const [selectedProjectId, setSelectedProjectId] = useState(qProjectId);
  const [customTitle, setCustomTitle] = useState(qTitle);

  const [journals, setJournals] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedJournal, setSelectedJournal] = useState(null);
  const [fitReport, setFitReport] = useState(null);
  const [fitLoading, setFitLoading] = useState(false);
  const [appliedMsg, setAppliedMsg] = useState('');

  // Real-time filters
  const [costFilter, setCostFilter] = useState('all'); // 'all' | 'free' | 'paid'
  const [quartileFilter, setQuartileFilter] = useState('all'); // 'all' | 'Q1' | 'Q2' | 'Q3' | 'Q4'
  const [minImmediacy, setMinImmediacy] = useState(0);
  const [aiPolicyFilter, setAiPolicyFilter] = useState('all');

  useEffect(() => {
    getProjects()
      .then((res) => {
        const list = res.data || [];
        setProjects(list);
        if (qProjectId) {
          setSelectedProjectId(qProjectId);
          const match = list.find((x) => String(x.id) === String(qProjectId));
          if (match && !qTitle) setCustomTitle(match.title);
        } else if (!qTitle && list.length > 0) {
          setSelectedProjectId(String(list[0].id));
          setCustomTitle(list[0].title);
        }
      })
      .catch(() => {});
  }, [qProjectId, qTitle]);

  useEffect(() => {
    if (qTitle && qTitle.trim()) {
      setLoading(true);
      recommendJournals({ title: qTitle.trim(), project_id: qProjectId ? Number(qProjectId) : null })
        .then((res) => setJournals(res.data?.journals || []))
        .catch(() => {})
        .finally(() => setLoading(false));
    }
  }, [qTitle, qProjectId]);

  const handleFindJournals = async (e) => {
    e?.preventDefault();
    if (!customTitle.trim()) return;
    setLoading(true);
    setSelectedJournal(null);
    setFitReport(null);
    try {
      const res = await recommendJournals({
        title: customTitle.trim(),
        project_id: selectedProjectId ? Number(selectedProjectId) : null,
      });
      setJournals(res.data?.journals || []);
    } catch (err) {
      alert('Journal search failed: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setLoading(false);
    }
  };

  // Real-time filtering
  const filteredJournals = useMemo(() => {
    return journals.filter((j) => {
      if (costFilter === 'free' && !j.is_free) return false;
      if (costFilter === 'paid' && j.is_free) return false;
      if (quartileFilter !== 'all' && j.quartile !== quartileFilter) return false;
      if ((j.immediacy_index || 0) < minImmediacy) return false;
      if (aiPolicyFilter !== 'all' && j.ai_policy !== aiPolicyFilter) return false;
      return true;
    });
  }, [journals, costFilter, quartileFilter, minImmediacy, aiPolicyFilter]);

  // Real-time feedback summary
  const filterFeedback = useMemo(() => {
    if (journals.length === 0) return null;
    const active = [];
    if (costFilter === 'free') active.push('Free (No APC)');
    if (costFilter === 'paid') active.push('Paid (APC)');
    if (quartileFilter !== 'all') active.push(quartileFilter);
    if (minImmediacy > 0) active.push(`Immediacy ≥ ${minImmediacy.toFixed(1)}`);
    if (aiPolicyFilter !== 'all') active.push(`AI: ${aiPolicyFilter}`);

    if (filteredJournals.length === 0) {
      return {
        tone: 'warn',
        text: `0 of ${journals.length} journals match (${active.join(', ')}). Try lowering Immediacy Index or resetting a filter.`,
      };
    }
    return {
      tone: 'ok',
      text: `Showing ${filteredJournals.length} of ${journals.length} matching journals${active.length ? ` · Active filters: ${active.join(', ')}` : ''}.`,
    };
  }, [journals.length, filteredJournals.length, costFilter, quartileFilter, minImmediacy, aiPolicyFilter]);

  const handleSelectJournal = async (journal) => {
    setSelectedJournal(journal);
    setAppliedMsg('');
    setFitReport(null);
    if (selectedProjectId) {
      setFitLoading(true);
      try {
        const res = await assessJournalFit({
          project_id: Number(selectedProjectId),
          journal,
        });
        setFitReport(res.data);
      } catch {
        setFitReport(null);
      } finally {
        setFitLoading(false);
      }
    }
  };

  const handleApplyToProject = async (andGoToEditor = false) => {
    if (!selectedJournal) return;
    try {
      const reqSections = selectedJournal.required_sections || [];
      const profileJson = JSON.stringify({
        journal_name: selectedJournal.journal_name,
        citation_style: selectedJournal.citation_style || 'APA',
        sections: reqSections,
        word_limits: { default: selectedJournal.word_limit || 8000, Abstract: selectedJournal.abstract_limit || 250 },
        notes: selectedJournal.notes || '',
      });

      let targetPid = selectedProjectId ? Number(selectedProjectId) : null;
      if (!targetPid) {
        const created = await createProject({
          title: customTitle.trim() || 'Untitled Manuscript',
          journal_name: selectedJournal.journal_name,
          journal_url: selectedJournal.url || null,
          journal_profile_json: profileJson,
        });
        targetPid = created.data.id;
        setSelectedProjectId(String(targetPid));
      } else {
        await updateProject(targetPid, {
          journal_name: selectedJournal.journal_name,
          journal_url: selectedJournal.url || null,
          journal_profile_json: profileJson,
        });
      }

      if (reqSections.length > 0) {
        await syncJournalSections(targetPid, reqSections);
      }
      if (andGoToEditor) {
        navigate(`/projects/${targetPid}/editor`);
        return;
      }
      setAppliedMsg(`Applied "${selectedJournal.journal_name}" & synced ${reqSections.length} section headings!`);
    } catch (err) {
      alert('Failed to apply journal: ' + (err?.response?.data?.detail || err.message));
    }
  };

  return (
    <div className="max-w-6xl mx-auto p-4 sm:p-6 md:p-8 space-y-6">
      <div>
        <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#7A1F2B] block mb-1">
          Publication Targeting &amp; Fit
        </span>
        <h1 className="font-editorial text-xl sm:text-2xl lg:text-[28px] font-bold text-[#1C1B18] flex items-center gap-2.5 leading-snug">
          <Award className="text-indigo-600 shrink-0" size={24} />
          <span>Journal Finder &amp; Acceptance Fit</span>
        </h1>
        <p className="text-xs sm:text-sm text-gray-600 mt-1">
          Discover matching journals by article title, filter in real time by cost (Free/Paid), Quartile (Q1–Q4),
          Immediacy Index, and AI policy, and check your manuscript&apos;s acceptance fit.
        </p>
      </div>

      {/* Search Bar */}
      <form onSubmit={handleFindJournals} className="bg-white border border-gray-200 rounded-2xl p-4 sm:p-5 shadow-xs space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div>
            <label className="block text-xs font-bold text-gray-700 mb-1">Select Existing Article</label>
            <select
              value={selectedProjectId}
              onChange={(e) => {
                setSelectedProjectId(e.target.value);
                const p = projects.find((x) => String(x.id) === e.target.value);
                if (p) setCustomTitle(p.title);
              }}
              className="w-full border border-gray-300 rounded-xl px-3 py-2 text-xs bg-white"
            >
              <option value="">-- Custom Title Only --</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title}
                </option>
              ))}
            </select>
          </div>
          <div className="md:col-span-2">
            <label className="block text-xs font-bold text-gray-700 mb-1">Article Title / Topic</label>
            <div className="flex flex-col sm:flex-row gap-2">
              <input
                type="text"
                value={customTitle}
                onChange={(e) => setCustomTitle(e.target.value)}
                placeholder="Enter article title..."
                className="flex-1 min-w-0 border border-gray-300 rounded-xl px-3.5 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <button
                type="submit"
                disabled={loading || !customTitle.trim()}
                className="flex items-center justify-center gap-1.5 bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold px-4 py-2 rounded-xl shadow-xs disabled:opacity-50 shrink-0"
              >
                {loading ? <Loader2 size={14} className="animate-spin" /> : <Search size={14} />}
                <span>Find Journals</span>
              </button>
            </div>
          </div>
        </div>

        {/* Real-time Filters */}
        <div className="pt-3 border-t border-gray-100 grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
          <div>
            <label className="block text-[11px] font-bold text-gray-600 mb-1 flex items-center gap-1">
              <DollarSign size={12} /> Cost Model
            </label>
            <select
              value={costFilter}
              onChange={(e) => setCostFilter(e.target.value)}
              className="w-full border border-gray-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="all">All (Free &amp; Paid)</option>
              <option value="free">Free (No APC)</option>
              <option value="paid">Paid (Open Access APC)</option>
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-bold text-gray-600 mb-1 flex items-center gap-1">
              <SlidersHorizontal size={12} /> Quartile
            </label>
            <select
              value={quartileFilter}
              onChange={(e) => setQuartileFilter(e.target.value)}
              className="w-full border border-gray-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="all">All Quartiles</option>
              <option value="Q1">Q1</option>
              <option value="Q2">Q2</option>
              <option value="Q3">Q3</option>
              <option value="Q4">Q4</option>
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-bold text-gray-600 mb-1 flex items-center gap-1">
              <Zap size={12} /> Min Immediacy Index: {minImmediacy.toFixed(1)}
            </label>
            <input
              type="range"
              min="0"
              max="3.0"
              step="0.2"
              value={minImmediacy}
              onChange={(e) => setMinImmediacy(parseFloat(e.target.value))}
              className="w-full accent-indigo-600"
            />
            <p className="text-[10px] text-gray-500 mt-0.5 leading-tight">
              {getImmediacyGuidance(minImmediacy)}
            </p>
          </div>

          <div>
            <label className="block text-[11px] font-bold text-gray-600 mb-1 flex items-center gap-1">
              <Bot size={12} /> AI Usage Policy
            </label>
            <select
              value={aiPolicyFilter}
              onChange={(e) => setAiPolicyFilter(e.target.value)}
              className="w-full border border-gray-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="all">All AI Policies</option>
              <option value="Allowed with disclosure">Allowed with disclosure</option>
              <option value="Grammar/editing only">Grammar/editing only</option>
              <option value="Strict / Prohibited">Strict / Prohibited</option>
            </select>
          </div>
        </div>

        {/* Real-time Filter Feedback */}
        {filterFeedback && (
          <div
            className={`px-3.5 py-2 rounded-xl text-xs font-medium border ${
              filterFeedback.tone === 'warn'
                ? 'bg-amber-50 border-amber-200 text-amber-800'
                : 'bg-emerald-50 border-emerald-200 text-emerald-800'
            }`}
          >
            {filterFeedback.text}
          </div>
        )}
      </form>

      {/* Results & Requirements Split View */}
      {journals.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Left: Filtered Journal List */}
          <div className="lg:col-span-6 space-y-2.5 lg:max-h-[65vh] lg:overflow-y-auto lg:pr-1">
            {filteredJournals.map((j, idx) => {
              const isSelected = selectedJournal?.journal_name === j.journal_name;
              return (
                <button
                  key={idx}
                  type="button"
                  onClick={() => handleSelectJournal(j)}
                  className={`w-full text-left p-4 rounded-xl border transition ${
                    isSelected
                      ? 'border-indigo-500 bg-indigo-50/60 ring-1 ring-indigo-500'
                      : 'border-gray-200 bg-white hover:border-gray-300'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-bold text-gray-900">{j.journal_name}</h3>
                      <p className="text-[11px] text-gray-500">{j.publisher}</p>
                    </div>
                    <span className="shrink-0 text-[11px] font-bold px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-800">
                      {j.relevance_score}% Match
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5 mt-2.5 text-[10px] font-semibold">
                    <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">{j.quartile}</span>
                    <span className={`px-2 py-0.5 rounded-full ${j.is_free ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'}`}>
                      {j.is_free ? 'Free (No APC)' : `Paid ($${j.apc_usd})`}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-blue-50 text-blue-700">
                      Immediacy: {j.immediacy_index}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-purple-50 text-purple-700">
                      AI: {j.ai_policy}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Right: Selected Journal Requirements & Acceptance Fit */}
          <div className="lg:col-span-6">
            {!selectedJournal ? (
              <div className="bg-slate-50 border border-dashed border-gray-300 rounded-2xl p-10 text-center text-xs text-gray-500">
                Select a journal on the left to inspect its submission requirements, AI policy, and your article&apos;s acceptance fit.
              </div>
            ) : (
              <div className="bg-white border border-gray-200 rounded-2xl p-5 shadow-xs space-y-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 className="text-base font-bold text-gray-900">{selectedJournal.journal_name}</h2>
                    <p className="text-xs text-gray-500">
                      {selectedJournal.publisher} · {selectedJournal.quartile} · IF {selectedJournal.impact_factor} · Immediacy {selectedJournal.immediacy_index}
                    </p>
                  </div>
                  {selectedJournal.url && (
                    <a
                      href={selectedJournal.url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-xs text-indigo-600 hover:underline flex items-center gap-1 shrink-0"
                    >
                      <span>Guidelines</span>
                      <ExternalLink size={12} />
                    </a>
                  )}
                </div>

                {/* Requirements */}
                <div className="bg-slate-50 border border-slate-200 rounded-xl p-3.5 space-y-2 text-xs">
                  <div className="font-bold text-slate-800">Submission Requirements</div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px]">
                    <div><span className="text-slate-500">Citation Style:</span> <strong>{selectedJournal.citation_style}</strong></div>
                    <div><span className="text-slate-500">Word Limit:</span> <strong>{selectedJournal.word_limit?.toLocaleString()} words</strong></div>
                    <div><span className="text-slate-500">Abstract Limit:</span> <strong>{selectedJournal.abstract_limit} words</strong></div>
                    <div><span className="text-slate-500">Cost:</span> <strong>{selectedJournal.is_free ? 'Free (No APC)' : `$${selectedJournal.apc_usd} APC`}</strong></div>
                  </div>
                  <div className="text-[11px] text-slate-700">
                    <span className="text-slate-500">Required Sections:</span> {(selectedJournal.required_sections || []).join(', ')}
                  </div>
                  <div className="text-[11px] text-indigo-800 bg-indigo-50/70 border border-indigo-100 rounded-lg px-2.5 py-1.5">
                    <span className="font-semibold">Immediacy Index ({selectedJournal.immediacy_index}):</span>{' '}
                    {getImmediacyGuidance(selectedJournal.immediacy_index)}
                  </div>
                </div>

                {/* AI Policy */}
                <div className="bg-purple-50/60 border border-purple-200 rounded-xl p-3.5 space-y-1 text-xs">
                  <div className="font-bold text-purple-900 flex items-center gap-1.5">
                    <Bot size={14} /> AI Usage Policy: {selectedJournal.ai_policy}
                  </div>
                  <p className="text-[11px] text-purple-800">{selectedJournal.ai_policy_detail}</p>
                </div>

                {/* Acceptance Fit */}
                {selectedProjectId && (
                  <div className="border border-gray-200 rounded-xl p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-gray-800 flex items-center gap-1.5">
                        <Sparkles size={14} className="text-indigo-600" />
                        Acceptance Fit for Current Article
                      </span>
                      {fitReport && (
                        <span
                          className={`text-xs font-bold px-2.5 py-0.5 rounded-full ${
                            fitReport.fit_score >= 75
                              ? 'bg-emerald-100 text-emerald-800'
                              : fitReport.fit_score >= 50
                              ? 'bg-amber-100 text-amber-800'
                              : 'bg-red-100 text-red-800'
                          }`}
                        >
                          {fitReport.fit_score}% · {fitReport.verdict}
                        </span>
                      )}
                    </div>

                    {fitLoading ? (
                      <div className="text-xs text-gray-500 flex items-center gap-2">
                        <Loader2 size={13} className="animate-spin" /> Evaluating manuscript fit...
                      </div>
                    ) : fitReport ? (
                      <div className="space-y-1.5">
                        {(fitReport.checks || []).map((c, cIdx) => (
                          <div key={cIdx} className="flex items-start gap-2 text-[11px]">
                            {c.status === 'pass' ? (
                              <CheckCircle2 size={13} className="text-emerald-600 shrink-0 mt-0.5" />
                            ) : c.status === 'warn' ? (
                              <AlertTriangle size={13} className="text-amber-600 shrink-0 mt-0.5" />
                            ) : (
                              <XCircle size={13} className="text-red-600 shrink-0 mt-0.5" />
                            )}
                            <div>
                              <span className="font-semibold text-gray-800">{c.label}:</span>{' '}
                              <span className="text-gray-600">{c.detail}</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : null}
                  </div>
                )}

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
                    <span className="text-xs text-emerald-800 font-medium">{appliedMsg}</span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleApplyToProject(false)}
                        className="border border-[#D8D3C8] bg-white hover:bg-[#F3F0EA] text-[#1C1B18] text-xs font-medium px-3.5 py-2 rounded-md"
                      >
                        Apply Journal &amp; Headings
                      </button>
                      <button
                        type="button"
                        onClick={() => handleApplyToProject(true)}
                        className="bg-[#7A1F2B] hover:bg-[#611722] text-white text-xs font-medium px-4 py-2 rounded-md"
                      >
                        Choose Journal &amp; Open Headings →
                      </button>
                    </div>
                  </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
