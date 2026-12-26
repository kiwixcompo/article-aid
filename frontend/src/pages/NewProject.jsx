import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import {
  Search,
  Loader2,
  Plus,
  ChevronDown,
  ChevronUp,
  BookOpen,
  ExternalLink,
  CheckCircle2,
  Sparkles,
  ArrowRight,
  Lightbulb,
  Tags,
  Users,
  GraduationCap,
  Building,
  Mail,
  Wrench,
  FlaskConical,
  Binary,
  Layers,
  HeartHandshake,
  Target,
  Bookmark,
  BookmarkCheck,
  TrendingUp,
  Globe,
  AlertTriangle,
  ShieldCheck,
  FileSearch,
  Scale,
} from 'lucide-react';
import { createProject } from '../api/projects';
import { lookupJournal } from '../api/journal';
import {
  suggestTitles,
  suggestKeywords,
  getGoogleTrends,
  getTrendResearchIdeas,
  buildGapTopics,
} from '../api/research';
import { saveTopic, updateSavedTopic } from '../api/topics';
import ProviderSelector from '../components/ProviderSelector';
import JournalProfileCard from '../components/JournalProfileCard';
import { JOURNAL_CATEGORIES } from '../data/journalCatalog';
import { RESEARCHGATE_PROFILE, isResearchGateTarget } from '../data/researchGateFormat';

const DEFAULT_SECTIONS = [
  { name: 'Abstract', word_limit: 250 },
  { name: 'Introduction', word_limit: 800 },
  { name: 'Literature Review', word_limit: 1200 },
  { name: 'Methodology', word_limit: 1000 },
  { name: 'Results and Analysis', word_limit: 1200 },
  { name: 'Discussion', word_limit: 1200 },
  { name: 'Conclusion', word_limit: 500 },
  { name: 'References', word_limit: 0 },
];

export default function NewProject() {
  const navigate = useNavigate();
  const location = useLocation();

  // Form State
  const [form, setForm] = useState({
    title: '',
    journal_url: '',
    journal_name: '',
    author_name: '',
    author_affiliation: '',
    author_institution: '',
    author_email: '',
    keywords: '',
  });

  const [llm, setLlm] = useState({ provider: 'groq', model: 'openai/gpt-oss-120b' });
  const [journalProfile, setJournalProfile] = useState(null);
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupError, setLookupError] = useState('');
  const [customSections, setCustomSections] = useState(DEFAULT_SECTIONS);
  const [error, setError] = useState('');

  // Publication Target Chooser: '' (choose first) | 'journal' | 'researchgate'
  const [publicationTarget, setPublicationTarget] = useState('');

  // Keyword-to-Title Idea State
  const [keywordInput, setKeywordInput] = useState('');
  const [topicType, setTopicType] = useState('applied_solution'); // 'applied_solution' | 'empirical' | 'methodological' | 'comparative' | 'all' | 'system_development'
  const [targetFocus, setTargetFocus] = useState('');
  const [suggestingTitles, setSuggestingTitles] = useState(false);
  const [titleSuggestions, setTitleSuggestions] = useState([]);
  const [suggestError, setSuggestError] = useState('');
  const [showKeywordIdeas, setShowKeywordIdeas] = useState(true);

  // Saved Topics & Related Trending Keywords State
  const [loadedTopicId, setLoadedTopicId] = useState(null);
  const [savedTitlesMap, setSavedTitlesMap] = useState({});
  const [suggestingKeywords, setSuggestingKeywords] = useState(false);
  const [relatedKeywords, setRelatedKeywords] = useState([]);
  const [keywordSuggestError, setKeywordSuggestError] = useState('');

  // Google Trends Explorer State
  const [showTrendsPanel, setShowTrendsPanel] = useState(false);
  const [trendsGeo, setTrendsGeo] = useState('US');
  const [trendsDomain, setTrendsDomain] = useState('');
  const [loadingTrends, setLoadingTrends] = useState(false);
  const [liveTrends, setLiveTrends] = useState([]);
  const [loadingTrendIdeas, setLoadingTrendIdeas] = useState(false);
  const [trendIdeas, setTrendIdeas] = useState([]);
  const [trendsError, setTrendsError] = useState('');

  // Great Topic Criteria & Literature Gap-to-Topic State
  const [showTopicCriteria, setShowTopicCriteria] = useState(false);
  const [gapYearFrom, setGapYearFrom] = useState(String(new Date().getFullYear() - 3));
  const [gapPaperLimit, setGapPaperLimit] = useState(12);
  const [buildingGapTopics, setBuildingGapTopics] = useState(false);
  const [gapTopicsResult, setGapTopicsResult] = useState(null);
  const [gapTopicsError, setGapTopicsError] = useState('');
  const [showGapArticles, setShowGapArticles] = useState(false);

  // Pre-fill from Saved Topics if navigated with state
  useEffect(() => {
    const st = location.state?.savedTopic;
    if (st) {
      setLoadedTopicId(st.id);
      setForm((f) => ({
        ...f,
        title: st.title || f.title,
        keywords: st.keywords || f.keywords,
      }));
      if (st.keywords) setKeywordInput(st.keywords);
      if (st.target_focus) setTargetFocus(st.target_focus);
      if (st.topic_type) setTopicType(st.topic_type);
    }
  }, [location.state]);

  // Research State
  const [step, setStep] = useState('input'); // 'input' | 'researching' | 'completed'
  const [researching, setResearching] = useState(false);
  const [researchStatus, setResearchStatus] = useState('');
  const [createdProjectId, setCreatedProjectId] = useState(null);
  const [discoveredPapers, setDiscoveredPapers] = useState([]);

  // Editable Title State in Research Room
  const [isEditingCreatedTitle, setIsEditingCreatedTitle] = useState(false);
  const [createdTitleDraft, setCreatedTitleDraft] = useState('');
  const [savingCreatedTitle, setSavingCreatedTitle] = useState(false);

  // Journal Niche / Category Browser State
  const [selectedJournalCategory, setSelectedJournalCategory] = useState('');
  const [selectedJournalSubcategory, setSelectedJournalSubcategory] = useState('');
  const [selectedJournalId, setSelectedJournalId] = useState('');

  const handleSelectCatalogJournal = (journal) => {
    if (!journal) return;
    setForm((f) => ({
      ...f,
      journal_name: journal.name,
      journal_url: journal.url || f.journal_url,
    }));
    setSelectedJournalId(journal.name);

    // Populate journal profile directly
    const profile = {
      journal_name: journal.name,
      citation_style: journal.citation_style,
      sections: journal.sections,
      word_limits: (journal.sections || []).reduce((acc, s) => {
        if (s.name && s.word_limit != null) acc[s.name] = s.word_limit;
        return acc;
      }, {}),
      abstract_type: journal.abstract_type,
      notes: journal.notes,
    };
    setJournalProfile(profile);

    // Optionally set custom sections if journal provides them
    if (journal.sections && journal.sections.length > 0) {
      setCustomSections(
        journal.sections.map((s) => ({
          name: s.name,
          word_limit: s.word_limit || 0,
        }))
      );
    }
  };

  const chooseTarget = (target) => {
    setPublicationTarget(target);
    setLookupError('');
    if (target === 'researchgate') {
      setForm((f) => ({
        ...f,
        journal_name: RESEARCHGATE_PROFILE.journal_name,
        journal_url: RESEARCHGATE_PROFILE.journal_url,
      }));
      setSelectedJournalCategory('');
      setSelectedJournalSubcategory('');
      setSelectedJournalId('');
      setJournalProfile(RESEARCHGATE_PROFILE);
      setCustomSections(
        RESEARCHGATE_PROFILE.sections.map((s) => ({
          name: s.name,
          word_limit: s.word_limit || 0,
        }))
      );
    } else {
      setForm((f) => ({ ...f, journal_name: '', journal_url: '' }));
      setJournalProfile(null);
      setCustomSections(DEFAULT_SECTIONS);
    }
  };

  const handleChange = (e) => {
    setForm((f) => ({ ...f, [e.target.name]: e.target.value }));
  };

  const handleLookup = async () => {
    if (!form.journal_url && !form.journal_name) {
      setLookupError('Enter a journal URL or name first.');
      return;
    }
    setLookupError('');
    setLookupLoading(true);
    try {
      const payload = {};
      if (form.journal_url) payload.url = form.journal_url;
      if (form.journal_name) payload.name = form.journal_name;
      const res = await lookupJournal(payload);
      setJournalProfile(res.data);
    } catch {
      setLookupError('Could not fetch journal profile. You can set format manually.');
    } finally {
      setLookupLoading(false);
    }
  };

  const handleGenerateTitleIdeas = async () => {
    if (!keywordInput.trim()) {
      setSuggestError('Please enter at least one keyword (e.g. genomic privacy, federated learning).');
      return;
    }
    setSuggestError('');
    setSuggestingTitles(true);
    try {
      const res = await suggestTitles(
        keywordInput.trim(),
        topicType,
        targetFocus.trim(),
        llm.provider,
        llm.model
      );
      setTitleSuggestions(res.data.suggestions || []);
    } catch (err) {
      setSuggestError('Failed to generate titles: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setSuggestingTitles(false);
    }
  };

  const handleSelectSuggestedTitle = (suggestedTitle, goChooseJournal = false) => {
    setForm((f) => ({ ...f, title: suggestedTitle }));
    if (goChooseJournal) {
      const el = document.getElementById('journal-target-section');
      el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  const handleAppendKeyword = (kw) => {
    const clean = (kw || '').trim();
    if (!clean) return;
    const existing = keywordInput
      .split(',')
      .map((k) => k.trim())
      .filter(Boolean);
    if (!existing.some((e) => e.toLowerCase() === clean.toLowerCase())) {
      setKeywordInput([...existing, clean].join(', '));
    }
  };

  const handleSuggestRelatedKeywords = async () => {
    const parts = keywordInput
      .split(',')
      .map((k) => k.trim())
      .filter(Boolean);
    const seed = parts[0] || '';
    if (!seed) {
      setKeywordSuggestError('Enter your first keyword above so the AI can find related trending keywords.');
      return;
    }
    setKeywordSuggestError('');
    setSuggestingKeywords(true);
    try {
      const res = await suggestKeywords(
        seed,
        parts,
        targetFocus.trim(),
        trendsGeo,
        llm.provider,
        llm.model
      );
      setRelatedKeywords(res.data?.keywords || []);
    } catch (err) {
      setKeywordSuggestError(
        'Could not fetch related keywords: ' + (err?.response?.data?.detail || err.message)
      );
    } finally {
      setSuggestingKeywords(false);
    }
  };

  const handleFetchTrends = async () => {
    setTrendsError('');
    setLoadingTrends(true);
    try {
      const res = await getGoogleTrends(trendsGeo, trendsDomain.trim(), 18);
      setLiveTrends(res.data?.trends || []);
      if ((res.data?.trends || []).length === 0 && res.data?.errors?.length) {
        setTrendsError(res.data.errors[0]);
      }
    } catch (err) {
      setTrendsError('Failed to load Google Trends: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setLoadingTrends(false);
    }
  };

  const handleGenerateTrendIdeas = async () => {
    setTrendsError('');
    setLoadingTrendIdeas(true);
    try {
      const res = await getTrendResearchIdeas(
        trendsGeo,
        trendsDomain.trim(),
        topicType,
        llm.provider,
        llm.model,
        12
      );
      if (res.data?.trends?.length) setLiveTrends(res.data.trends);
      setTrendIdeas(res.data?.ideas || []);
    } catch (err) {
      setTrendsError('Failed to generate trend ideas: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setLoadingTrendIdeas(false);
    }
  };

  const handleBookmarkTopic = async ({
    title,
    keywords = null,
    archetype = null,
    benefit_summary = null,
    trend_source = 'llm_keywords',
  }) => {
    const cleanTitle = (title || '').trim();
    if (!cleanTitle) return;
    try {
      await saveTopic({
        title: cleanTitle,
        keywords: keywords || keywordInput.trim() || form.keywords.trim() || null,
        topic_type: topicType,
        target_focus: targetFocus.trim() || null,
        archetype,
        benefit_summary,
        trend_source,
      });
      setSavedTitlesMap((prev) => ({ ...prev, [cleanTitle]: true }));
    } catch {
      // ignore
    }
  };

  const handleBuildGapTopics = async () => {
    if (!keywordInput.trim()) {
      setGapTopicsError('Enter at least one keyword above to source recent articles and extract research gaps.');
      return;
    }
    setGapTopicsError('');
    setBuildingGapTopics(true);
    try {
      const res = await buildGapTopics(
        keywordInput.trim(),
        gapYearFrom,
        gapPaperLimit,
        topicType === 'all' ? 'gap_driven' : topicType,
        targetFocus.trim(),
        llm.provider,
        llm.model
      );
      setGapTopicsResult(res.data);
    } catch (err) {
      setGapTopicsError(
        'Failed to source recent articles and extract gaps: ' + (err?.response?.data?.detail || err.message)
      );
    } finally {
      setBuildingGapTopics(false);
    }
  };

  const handleStartResearchAndCreate = async (e, overrideTitle = null) => {
    if (e && e.preventDefault) e.preventDefault();
    const targetTitle = (overrideTitle || form.title).trim();

    if (!targetTitle) {
      setError('Article title is required to begin research.');
      return;
    }
    setError('');
    setStep('researching');
    setResearching(true);
    setResearchStatus('Setting up manuscript project workspace...');

    try {
      const sections = journalProfile?.sections?.length
        ? journalProfile.sections.map((s) => ({
            name: s.name || s,
            word_limit: journalProfile.word_limits?.[s.name || s] || 0,
          }))
        : customSections;

      const profileObj = journalProfile ? { ...journalProfile } : {};
      if (form.author_name || form.author_affiliation) {
        profileObj.authors = [
          {
            name: form.author_name || 'Primary Author',
            department: form.author_affiliation || '',
            institution: form.author_institution || '',
            email: form.author_email || '',
            is_corresponding: true,
          },
        ];
        profileObj.author_name = form.author_name || 'Primary Author';
        profileObj.department = form.author_affiliation || '';
        profileObj.institution = form.author_institution || '';
      }

      const payload = {
        title: targetTitle,
        journal_name: journalProfile?.journal_name || form.journal_name,
        journal_url: form.journal_url,
        journal_profile_json: Object.keys(profileObj).length > 0 ? JSON.stringify(profileObj) : null,
        author_name: form.author_name,
        author_affiliation: form.author_affiliation,
        keywords: form.keywords || keywordInput,
        llm_provider: llm.provider,
        llm_model: llm.model,
        sections,
      };

      const res = await createProject(payload);
      const projectId = res.data.id;
      setCreatedProjectId(projectId);

      if (loadedTopicId) {
        updateSavedTopic(loadedTopicId, { status: 'used', project_id: projectId }).catch(() => {});
      }

      if (journalProfile || form.journal_name) {
        // Flow: Topic found + Journal chosen -> go directly to headings in Editor to search references first before composing
        navigate(`/projects/${projectId}/editor`);
        return;
      }

      // If no journal was chosen yet, take user to Journal Finder so they can pick a target journal and load its headings
      navigate(`/journals?projectId=${projectId}&title=${encodeURIComponent(targetTitle)}`);
    } catch (err) {
      setError('Project setup failed: ' + (err?.response?.data?.detail || err.message));
      setStep('input');
    } finally {
      setResearching(false);
    }
  };

  const handleSaveCreatedTitle = async () => {
    const trimmed = createdTitleDraft.trim();
    if (!trimmed || !createdProjectId || trimmed === form.title) {
      setIsEditingCreatedTitle(false);
      return;
    }
    setSavingCreatedTitle(true);
    try {
      await updateProject(createdProjectId, { title: trimmed });
      setForm((f) => ({ ...f, title: trimmed }));
      setIsEditingCreatedTitle(false);
    } catch {
      alert('Failed to update title.');
    } finally {
      setSavingCreatedTitle(false);
    }
  };

  const handleEnterEditor = () => {
    if (createdProjectId) {
      navigate(`/projects/${createdProjectId}/editor`);
    }
  };

  // If in Researching or Completed mode:
  if (step === 'researching' || step === 'completed') {
    return (
      <div className="p-4 sm:p-6 md:p-8 max-w-4xl mx-auto space-y-6">
        <div className="bg-white border border-gray-200 rounded-2xl p-4 sm:p-6 shadow-sm">
          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 mb-4">
            <div className="flex-1 min-w-0">
              <span className="text-[11px] uppercase tracking-[0.12em] font-semibold text-indigo-600 bg-indigo-50 px-2.5 py-1 rounded-full">
                Autonomous Research Room
              </span>
              {isEditingCreatedTitle ? (
                <div className="flex flex-wrap items-center gap-2 mt-2 max-w-xl">
                  <input
                    type="text"
                    value={createdTitleDraft}
                    onChange={(e) => setCreatedTitleDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') handleSaveCreatedTitle();
                      if (e.key === 'Escape') setIsEditingCreatedTitle(false);
                    }}
                    className="flex-1 min-w-[200px] px-3 py-1.5 border-2 border-indigo-500 rounded-xl text-base font-bold text-gray-900 bg-white focus:outline-none focus:ring-1 focus:ring-indigo-500"
                    autoFocus
                  />
                  <button
                    onClick={handleSaveCreatedTitle}
                    disabled={savingCreatedTitle}
                    className="flex items-center gap-1 bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold px-3 py-2 rounded-xl transition shadow-xs"
                  >
                    {savingCreatedTitle ? <Loader2 size={13} className="animate-spin" /> : <CheckCircle2 size={13} />}
                    <span>Save</span>
                  </button>
                  <button
                    onClick={() => setIsEditingCreatedTitle(false)}
                    className="px-2.5 py-2 text-xs text-gray-600 hover:bg-gray-100 rounded-xl"
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-2 mt-2 group">
                  <h1 className="font-editorial text-xl sm:text-2xl font-bold text-[#1C1B18] leading-snug break-words">
                    {form.title}
                  </h1>
                  <button
                    onClick={() => {
                      setCreatedTitleDraft(form.title);
                      setIsEditingCreatedTitle(true);
                    }}
                    className="p-1 text-gray-400 hover:text-indigo-600 hover:bg-indigo-50 rounded-lg transition text-xs flex items-center gap-1 shrink-0 font-medium"
                    title="Edit article title"
                  >
                    <Sparkles size={12} className="text-indigo-500" />
                    <span>Edit Title</span>
                  </button>
                </div>
              )}
              <p className="text-xs sm:text-sm text-gray-500 mt-0.5">
                Pre-2016 Human Scholarly Voice & Auto-Verified ZeroGPT Drafting
              </p>
            </div>
            {step === 'completed' && (
              <button
                onClick={handleEnterEditor}
                className="flex items-center justify-center gap-2 bg-indigo-600 hover:bg-indigo-500 text-white px-5 py-2.5 rounded-xl font-medium text-sm shadow transition-all shrink-0 self-start sm:self-auto"
              >
                Enter Writing Studio
                <ArrowRight size={16} />
              </button>
            )}
          </div>

          {/* Status banner */}
          <div className="flex items-center gap-3 p-4 bg-gray-50 rounded-xl border border-gray-100 text-sm">
            {researching ? (
              <Loader2 size={18} className="animate-spin text-indigo-600 shrink-0" />
            ) : (
              <CheckCircle2 size={18} className="text-green-600 shrink-0" />
            )}
            <span className="text-gray-700 font-medium">{researchStatus}</span>
          </div>
        </div>

        {/* Literature Discovery Dossier */}
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-gray-800 flex items-center gap-2">
              <BookOpen size={18} className="text-indigo-600" />
              Verified Literature Dossier ({discoveredPapers.length} Peer-Reviewed Works)
            </h2>
            <span className="text-xs text-gray-400">
              Direct access links verified for each entry
            </span>
          </div>

          {discoveredPapers.length === 0 && researching && (
            <div className="p-12 text-center text-gray-400 bg-white border border-gray-100 rounded-xl">
              <Loader2 size={28} className="animate-spin mx-auto mb-3 text-indigo-400" />
              <p className="text-sm">Harvesting peer-reviewed publications across open scholarly registries...</p>
            </div>
          )}

          <div className="grid gap-3">
            {discoveredPapers.map((paper, idx) => (
              <div
                key={idx}
                className="bg-white border border-gray-200 rounded-xl p-4 shadow-sm hover:border-indigo-300 transition-all space-y-2"
              >
                <div className="flex items-start justify-between gap-3">
                  <h3 className="font-semibold text-gray-900 text-sm leading-snug">
                    <span className="text-indigo-600 mr-1.5">[{idx + 1}]</span>
                    {paper.title}
                  </h3>
                  {paper.url && (
                    <a
                      href={paper.url}
                      target="_blank"
                      rel="noreferrer"
                      className="shrink-0 flex items-center gap-1 text-xs text-indigo-600 bg-indigo-50 hover:bg-indigo-100 px-2.5 py-1 rounded-md font-medium transition-colors"
                    >
                      Access Article
                      <ExternalLink size={12} />
                    </a>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2 text-xs text-gray-500">
                  <span className="font-medium text-gray-700">
                    {paper.authors?.slice(0, 3).join(', ')}
                    {paper.authors?.length > 3 ? ' et al.' : ''}
                  </span>
                  <span>•</span>
                  <span>{paper.year || 'n.d.'}</span>
                  {paper.journal && (
                    <>
                      <span>•</span>
                      <span className="italic">{paper.journal}</span>
                    </>
                  )}
                  {paper.doi && (
                    <>
                      <span>•</span>
                      <span className="font-mono text-gray-400">DOI: {paper.doi}</span>
                    </>
                  )}
                </div>

                {paper.abstract && (
                  <p className="text-xs text-gray-600 line-clamp-3 leading-relaxed bg-gray-50 p-2.5 rounded-lg border border-gray-100">
                    {paper.abstract}
                  </p>
                )}
              </div>
            ))}
          </div>

          {step === 'completed' && (
            <div className="pt-4 flex justify-end">
              <button
                onClick={handleEnterEditor}
                className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-500 text-white px-6 py-3 rounded-xl font-medium text-sm shadow-md transition-all"
              >
                Proceed to Manuscript Writing Studio
                <ArrowRight size={16} />
              </button>
            </div>
          )}
        </div>
      </div>
    );
  }

  // Publication Target Chooser — shown first when New Manuscript is clicked
  if (!publicationTarget) {
    return (
      <div className="p-4 sm:p-6 md:p-8 max-w-3xl mx-auto space-y-6">
        <div>
          <span className="inline-flex items-center gap-1.5 text-[11px] uppercase tracking-[0.12em] font-semibold text-indigo-600 bg-indigo-50 px-2.5 py-1 rounded-full mb-2">
            <Sparkles size={12} /> New Manuscript
          </span>
          <h1 className="font-editorial text-xl sm:text-2xl lg:text-[28px] font-bold text-[#1C1B18] leading-snug">
            Where will you publish this manuscript?
          </h1>
          <p className="text-gray-500 text-xs sm:text-sm mt-1">
            Pick the target first. The headings, formatting, and export steps then follow that target.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <button
            type="button"
            onClick={() => chooseTarget('journal')}
            className="p-5 rounded-2xl border border-indigo-200 bg-white hover:border-indigo-400 hover:bg-indigo-50/40 text-left transition shadow-sm space-y-2"
          >
            <div className="flex items-center gap-2 text-indigo-800">
              <BookOpen size={18} className="text-indigo-600" />
              <span className="font-bold text-sm">Academic Journal</span>
            </div>
            <p className="text-xs text-gray-600 leading-relaxed">
              Submit to a peer-reviewed journal. Choose or search the journal, then write under its section headings and citation style.
            </p>
            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-700">
              Choose a journal <ArrowRight size={12} />
            </span>
          </button>

          <button
            type="button"
            onClick={() => chooseTarget('researchgate')}
            className="p-5 rounded-2xl border border-teal-200 bg-white hover:border-teal-400 hover:bg-teal-50/40 text-left transition shadow-sm space-y-2"
          >
            <div className="flex items-center gap-2 text-teal-800">
              <Globe size={18} className="text-teal-600" />
              <span className="font-bold text-sm">ResearchGate</span>
            </div>
            <p className="text-xs text-gray-600 leading-relaxed">
              Post a full-text preprint on ResearchGate. The app applies the ResearchGate upload format: title, authors, one-paragraph abstract, keywords, main sections, and APA references.
            </p>
            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-teal-700">
              Use ResearchGate format <ArrowRight size={12} />
            </span>
          </button>
        </div>
      </div>
    );
  }

  // Initial Input Step
  return (
    <div className="p-4 sm:p-6 md:p-8 max-w-3xl mx-auto space-y-6">
      <div>
        <span className="inline-flex items-center gap-1.5 text-[11px] uppercase tracking-[0.12em] font-semibold text-indigo-600 bg-indigo-50 px-2.5 py-1 rounded-full mb-2">
          <Sparkles size={12} /> Senior Scholar Research Engine
        </span>
        <h1 className="font-editorial text-xl sm:text-2xl lg:text-[28px] font-bold text-[#1C1B18] leading-snug">
          New Journal Article Project
        </h1>
        <p className="text-gray-500 text-xs sm:text-sm mt-1">
          Provide your working title or generate publication-grade titles from keywords. The system will autonomously conduct literature research across open academic registries with direct article links.
        </p>
      </div>

      {/* Chosen publication target */}
      <div className="flex flex-wrap items-center justify-between gap-2 bg-white border border-gray-200 rounded-xl px-4 py-2.5 text-xs">
        <span className="flex items-center gap-2 text-gray-700">
          {publicationTarget === 'researchgate' ? (
            <Globe size={14} className="text-teal-600" />
          ) : (
            <BookOpen size={14} className="text-indigo-600" />
          )}
          <span>
            Publication Target:{' '}
            <strong>
              {publicationTarget === 'researchgate' ? 'ResearchGate Preprint' : 'Academic Journal'}
            </strong>
          </span>
        </span>
        <button
          type="button"
          onClick={() => setPublicationTarget('')}
          className="text-[11px] font-semibold text-indigo-600 hover:text-indigo-800"
        >
          Change target
        </button>
      </div>

      {/* KEYWORD TITLE IDEAS GENERATOR */}
      <div className="bg-gradient-to-br from-indigo-50/70 to-purple-50/50 border border-indigo-100 rounded-2xl p-5 shadow-sm space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Lightbulb size={18} className="text-indigo-600" />
            <h2 className="text-sm font-bold text-gray-900">
              Need Researchable Title Ideas?
            </h2>
          </div>
          <button
            type="button"
            onClick={() => setShowKeywordIdeas(!showKeywordIdeas)}
            className="text-xs text-indigo-600 hover:text-indigo-800 font-medium flex items-center gap-1"
          >
            {showKeywordIdeas ? 'Hide' : 'Show Generator'}
            {showKeywordIdeas ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        </div>

        {showKeywordIdeas && (
          <div className="space-y-4 pt-1">
            <p className="text-xs text-gray-600">
              Enter research keywords and select the desired research direction. You can specify applied solution-building topics designed to directly solve practical challenges and benefit people in your focus area.
            </p>

            {/* Topic Type Selector Tabs / Radio Cards */}
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="text-xs font-semibold text-gray-700 flex items-center gap-1">
                  <span>Select Research / Topic Category:</span>
                </label>
                <button
                  type="button"
                  onClick={() => setShowTopicCriteria((v) => !v)}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-700 hover:text-indigo-900 bg-white/80 border border-indigo-200 px-2.5 py-1 rounded-full transition"
                >
                  <ShieldCheck size={12} />
                  {showTopicCriteria ? 'Hide Topic Quality Criteria' : 'What Makes a Great Topic? (FINER)'}
                </button>
              </div>

              {showTopicCriteria && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 bg-white border border-indigo-200 rounded-xl p-3.5 text-[11px] shadow-xs">
                  <div className="space-y-1">
                    <p className="font-bold text-emerald-800 flex items-center gap-1">
                      <CheckCircle2 size={12} /> What a Great Topic MUST Have (FINER)
                    </p>
                    <ul className="list-disc pl-4 text-gray-600 space-y-0.5">
                      <li><strong>Bounded Scope & Clarity:</strong> Clear variables, domain/population, and measurable outcome.</li>
                      <li><strong>Literature Gap & Novelty:</strong> Resolves an unanswered question or limitation in recent papers.</li>
                      <li><strong>Feasible & Ethical:</strong> Accessible data, realistic methodology, and objective rigor.</li>
                      <li><strong>Relevant Impact:</strong> Advances theory, clinical/field practice, or policy.</li>
                    </ul>
                  </div>
                  <div className="space-y-1">
                    <p className="font-bold text-rose-800 flex items-center gap-1">
                      <AlertTriangle size={12} /> What It MUST NOT Have
                    </p>
                    <ul className="list-disc pl-4 text-gray-600 space-y-0.5">
                      <li><strong>Overly Broad Framing:</strong> e.g., "Impact of AI on Education".</li>
                      <li><strong>Purely Descriptive ("Book Report"):</strong> Summarizing definitions without analysis.</li>
                      <li><strong>Inaccessible / Non-Testable Claims:</strong> Proprietary data or unmeasurable hypotheses.</li>
                      <li><strong>Saturated / Clickbait / Bias:</strong> Exhausted angles or hype ("Revolutionizing").</li>
                    </ul>
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                {/* Applied Practical Solution */}
                <button
                  type="button"
                  onClick={() => setTopicType('applied_solution')}
                  className={`p-2.5 rounded-xl border text-left transition relative flex flex-col justify-between ${
                    topicType === 'applied_solution'
                      ? 'bg-emerald-50 border-emerald-400 text-emerald-950 ring-2 ring-emerald-500/20'
                      : 'bg-white border-gray-200 text-gray-700 hover:border-gray-300'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-emerald-800">
                    <HeartHandshake size={14} className="text-emerald-600 shrink-0" />
                    <span>Applied & Solution-Building</span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1 leading-snug">
                    Builds actionable tools, platforms, field interventions, or systems delivering direct human or community benefits.
                  </p>
                  {topicType === 'applied_solution' && (
                    <span className="mt-1 text-[10px] font-bold text-emerald-700 flex items-center gap-1">
                      <CheckCircle2 size={11} /> Selected for Practical Impact
                    </span>
                  )}
                </button>

                {/* Literature Gap & Limitation Resolution */}
                <button
                  type="button"
                  onClick={() => setTopicType('gap_driven')}
                  className={`p-2.5 rounded-xl border text-left transition flex flex-col justify-between ${
                    topicType === 'gap_driven'
                      ? 'bg-amber-50 border-amber-400 text-amber-950 ring-2 ring-amber-500/20'
                      : 'bg-white border-gray-200 text-gray-700 hover:border-gray-300'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-amber-800">
                    <FileSearch size={14} className="text-amber-600 shrink-0" />
                    <span>Gap & Limitation Resolution</span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1 leading-snug">
                    Directly solves methodological limitations, dataset biases, and blind spots in recent studies.
                  </p>
                </button>

                {/* Empirical & Experimental */}
                <button
                  type="button"
                  onClick={() => setTopicType('empirical')}
                  className={`p-2.5 rounded-xl border text-left transition flex flex-col justify-between ${
                    topicType === 'empirical'
                      ? 'bg-indigo-50 border-indigo-400 text-indigo-950 ring-2 ring-indigo-500/20'
                      : 'bg-white border-gray-200 text-gray-700 hover:border-gray-300'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-indigo-800">
                    <FlaskConical size={14} className="text-indigo-600 shrink-0" />
                    <span>Empirical & Experimental</span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1 leading-snug">
                    Quantitative experiments, controlled trials, field studies, and hypothesis validation.
                  </p>
                </button>

                {/* Methodological / Algorithmic */}
                <button
                  type="button"
                  onClick={() => setTopicType('methodological')}
                  className={`p-2.5 rounded-xl border text-left transition flex flex-col justify-between ${
                    topicType === 'methodological'
                      ? 'bg-indigo-50 border-indigo-400 text-indigo-950 ring-2 ring-indigo-500/20'
                      : 'bg-white border-gray-200 text-gray-700 hover:border-gray-300'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-indigo-800">
                    <Binary size={14} className="text-indigo-600 shrink-0" />
                    <span>Methodological & Algorithmic</span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1 leading-snug">
                    Novel algorithmic models, optimization paradigms, mathematical pipelines, and architectures.
                  </p>
                </button>

                {/* Comparative Benchmark */}
                <button
                  type="button"
                  onClick={() => setTopicType('comparative')}
                  className={`p-2.5 rounded-xl border text-left transition flex flex-col justify-between ${
                    topicType === 'comparative'
                      ? 'bg-indigo-50 border-indigo-400 text-indigo-950 ring-2 ring-indigo-500/20'
                      : 'bg-white border-gray-200 text-gray-700 hover:border-gray-300'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-indigo-800">
                    <Layers size={14} className="text-indigo-600 shrink-0" />
                    <span>Comparative Benchmark</span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1 leading-snug">
                    Head-to-head cross-evaluation, multi-dataset benchmarks, and ablation studies.
                  </p>
                </button>

                {/* Systematic Review & Meta-Analysis */}
                <button
                  type="button"
                  onClick={() => setTopicType('systematic_review')}
                  className={`p-2.5 rounded-xl border text-left transition flex flex-col justify-between ${
                    topicType === 'systematic_review'
                      ? 'bg-indigo-50 border-indigo-400 text-indigo-950 ring-2 ring-indigo-500/20'
                      : 'bg-white border-gray-200 text-gray-700 hover:border-gray-300'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-indigo-800">
                    <BookOpen size={14} className="text-indigo-600 shrink-0" />
                    <span>Systematic Review & Meta</span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1 leading-snug">
                    PRISMA systematic reviews, quantitative meta-analyses, and evidence gap maps.
                  </p>
                </button>

                {/* Policy, Governance & Ethical Impact */}
                <button
                  type="button"
                  onClick={() => setTopicType('policy_ethics')}
                  className={`p-2.5 rounded-xl border text-left transition flex flex-col justify-between ${
                    topicType === 'policy_ethics'
                      ? 'bg-indigo-50 border-indigo-400 text-indigo-950 ring-2 ring-indigo-500/20'
                      : 'bg-white border-gray-200 text-gray-700 hover:border-gray-300'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-indigo-800">
                    <Scale size={14} className="text-indigo-600 shrink-0" />
                    <span>Policy, Governance & Ethics</span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1 leading-snug">
                    Regulatory frameworks, algorithmic fairness audits, privacy compliance, and adoption barriers.
                  </p>
                </button>

                                {/* System Development & Technology Solutions */}
                <button
                  type="button"
                  onClick={() => setTopicType('system_development')}
                  className={`p-2.5 rounded-xl border text-left transition flex flex-col justify-between ${
                    topicType === 'system_development'
                      ? 'bg-indigo-50 border-indigo-400 text-indigo-950 ring-2 ring-indigo-500/20'
                      : 'bg-white border-gray-200 text-gray-700 hover:border-gray-300'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-indigo-800">
                    <Wrench size={14} className="text-indigo-600 shrink-0" />
                    <span>System Development & Technology Solutions</span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1 leading-snug">
                    Designs, builds, and evaluates software systems, tools, and technology solutions for real-world use.
                  </p>
                </button>

                {/* Diverse Scholarly Blend */}
                <button
                  type="button"
                  onClick={() => setTopicType('all')}
                  className={`p-2.5 rounded-xl border text-left transition flex flex-col justify-between sm:col-span-2 ${
                    topicType === 'all'
                      ? 'bg-indigo-50 border-indigo-400 text-indigo-950 ring-2 ring-indigo-500/20'
                      : 'bg-white border-gray-200 text-gray-700 hover:border-gray-300'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-bold text-xs text-indigo-800">
                    <Sparkles size={14} className="text-indigo-600 shrink-0" />
                    <span>Diverse Scholarly Blend</span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1 leading-snug">
                    A balanced mix across applied solutions, gap-driven studies, empirical benchmarks, and systematic reviews.
                  </p>
                </button>
              </div>
            </div>

            {/* Focused Target Area / Beneficiaries Input */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-semibold text-gray-700 flex items-center gap-1 mb-1">
                  <Tags size={13} className="text-gray-400" />
                  <span>Research Keywords (comma-separated):</span>
                </label>
                <input
                  type="text"
                  value={keywordInput}
                  onChange={(e) => setKeywordInput(e.target.value)}
                  placeholder="e.g. computer vision, mobile health, rural clinics, early diagnosis"
                  className="w-full px-3 py-2 text-xs border border-gray-300 rounded-xl bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 shadow-sm"
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleGenerateTitleIdeas();
                    }
                  }}
                />
              </div>

              <div>
                <label className="text-xs font-semibold text-gray-700 flex items-center gap-1 mb-1">
                  <Target size={13} className="text-emerald-600" />
                  <span>Target Domain, Community, or Beneficiaries (Optional):</span>
                </label>
                <input
                  type="text"
                  value={targetFocus}
                  onChange={(e) => setTargetFocus(e.target.value)}
                  placeholder="e.g. underserved rural communities, high school teachers, smallholder farmers"
                  className="w-full px-3 py-2 text-xs border border-gray-300 rounded-xl bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500 shadow-sm"
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleGenerateTitleIdeas();
                    }
                  }}
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <div className="flex items-center gap-2 flex-wrap">
                <button
                  type="button"
                  onClick={handleSuggestRelatedKeywords}
                  disabled={suggestingKeywords}
                  className="inline-flex items-center gap-1.5 bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-200 disabled:opacity-60 text-xs px-3 py-1.5 rounded-lg font-medium transition"
                >
                  {suggestingKeywords ? (
                    <Loader2 size={12} className="animate-spin" />
                  ) : (
                    <TrendingUp size={12} />
                  )}
                  Find Related Trending Keywords (AI)
                </button>
                <span className="text-[11px] text-gray-500">
                  {topicType === 'applied_solution'
                    ? '💡 Uses your 1st keyword + live trends.'
                    : '💡 Generating titles with verified academic research potential.'}
                </span>
              </div>

              <button
                type="button"
                onClick={handleGenerateTitleIdeas}
                disabled={suggestingTitles}
                className="flex items-center gap-1.5 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white text-xs px-5 py-2 rounded-xl font-medium shadow transition-all shrink-0"
              >
                {suggestingTitles ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <Sparkles size={13} />
                )}
                Generate Titles
              </button>
            </div>

          {/* --- Free & quick‑feedback publishing options --- */}
          <div className="bg-gray-50 border border-gray-200 rounded-lg p-4 mt-4 mb-6">
            <h2 className="font-semibold text-gray-800 text-sm mb-3">Free & Quick‑Feedback Publishing Options</h2>
            <ul className="list-disc pl-5 space-y-2 text-sm text-gray-700">
              <li>
                <strong>Google Scholar</strong> – Deposit your accepted manuscript in your institutional repository or via the “My Profile” page. Articles become searchable globally at <a href="https://scholar.google.com" target="_blank" rel="noopener">scholar.google.com</a>.
              </li>
              <li>
                <strong>ResearchGate</strong> – Upload the final version after acceptance; the platform makes it visible to your network and provides stats. Sign up at <a href="https://www.researchgate.net" target="_blank" rel="noopener">researchgate.net</a>.
              </li>
              <li>
                <strong>Free, fast‑turnaround journals from the catalog</strong> (low APC & high immediacy):
              </li>
              <li>• <em>Scientific Reports</em> – Open‑access, APC ~$800, immediacy 1.1, rapid peer review (Nature portfolio).</li>
              <li>• <em>PLOS ONE</em> – Open‑access, APC ~$1,500, immediacy 1.0, wide multidisciplinary scope.</li>
              <li>• <em>International Journal for Research in Applied Science and Engineering Technology (IJRASET)</em> – Low APC, rapid review.</li>
              <li>• <em>International Journal of Innovative Science and Research Technology (IJISRT)</em> – Low APC, rapid review.</li>
              <li>• <em>International Journal For Multidisciplinary Research (IJFMR)</em> – Free to publish, quick turnaround.</li>
            </ul>
            <p className="text-xs text-gray-500 mt-3">
              Tip: After acceptance, also check the journal’s “Open Access” and “Self‑Archiving” policy on Sherpa Romeo &nbsp;(<a href="https://www.sherpa.ac.uk/romeo/" target="_blank" rel="noopener">sherpa.ac.uk/romeo</a>).
            </p>
          </div>

            {keywordSuggestError && <p className="text-red-500 text-xs">{keywordSuggestError}</p>}

            {relatedKeywords.length > 0 && (
              <div className="bg-emerald-50/60 border border-emerald-200 rounded-xl p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold text-emerald-900 flex items-center gap-1.5">
                    <TrendingUp size={12} className="text-emerald-700" />
                    AI Trend-Aligned Related Keywords (click to add):
                  </span>
                  <button
                    type="button"
                    onClick={() => setRelatedKeywords([])}
                    className="text-[10px] text-emerald-700 hover:underline"
                  >
                    Clear
                  </button>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {relatedKeywords.map((rk, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => handleAppendKeyword(rk.keyword)}
                      title={`${rk.category}: ${rk.trend_relevance}`}
                      className="inline-flex items-center gap-1 bg-white hover:bg-emerald-100 border border-emerald-200 text-emerald-900 text-[11px] px-2.5 py-1 rounded-full shadow-xs transition"
                    >
                      <Plus size={10} className="text-emerald-600" />
                      <span className="font-medium">{rk.keyword}</span>
                      {rk.category && (
                        <span className="text-[9px] text-emerald-700 bg-emerald-50 px-1.5 py-0.2 rounded-full">
                          {rk.category}
                        </span>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {suggestError && <p className="text-red-500 text-xs">{suggestError}</p>}

            {/* Title Suggestions List */}
            {titleSuggestions.length > 0 && (
              <div className="space-y-2 pt-2">
                <p className="text-xs font-semibold text-gray-700">
                  Recommended Scholarly Titles ({titleSuggestions.length}):
                </p>
                <div className="grid gap-2.5">
                  {titleSuggestions.map((item, idx) => (
                    <div
                      key={idx}
                      className={`bg-white border rounded-xl p-3.5 shadow-sm transition-all space-y-1.5 ${
                        item.is_applied_solution
                          ? 'border-emerald-200 hover:border-emerald-400 bg-gradient-to-r from-emerald-50/20 to-white'
                          : 'border-indigo-100 hover:border-indigo-300'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <h4 className="font-semibold text-gray-900 text-xs leading-snug">
                          "{item.title}"
                        </h4>
                        <span
                          className={`shrink-0 text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                            item.is_applied_solution
                              ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                              : 'bg-purple-50 text-purple-700 border-purple-100'
                          }`}
                        >
                          {item.archetype || item.type || 'Applied Solution'}
                        </span>
                      </div>

                      {(item.benefit_summary || item.gap_rationale || item.research_angle) && (
                        <p className="text-[11px] text-gray-600 leading-relaxed">
                          <span className="font-medium text-gray-700">
                            {item.is_applied_solution ? 'Practical Impact & Solution: ' : 'Research Angle: '}
                          </span>
                          {item.benefit_summary || item.gap_rationale || item.research_angle}
                        </p>
                      )}

                      {item.novelty_gap && (
                        <p className="text-[11px] text-amber-900 bg-amber-50/70 border border-amber-100 rounded-lg px-2.5 py-1">
                          <span className="font-semibold">Gap Addressed: </span>
                          {item.novelty_gap}
                        </p>
                      )}

                      {item.feasibility_note && (
                        <p className="text-[11px] text-gray-600">
                          <span className="font-medium text-gray-700">FINER Feasibility: </span>
                          {item.feasibility_note}
                        </p>
                      )}

                      {Array.isArray(item.quality_checks) && item.quality_checks.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-0.5">
                          {item.quality_checks.map((qc, qIdx) => (
                            <span
                              key={qIdx}
                              className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 font-medium"
                            >
                              ✓ {qc}
                            </span>
                          ))}
                        </div>
                      )}

                      <div className="flex items-center justify-between pt-1">
                        <span
                          className={`text-[10px] font-medium px-2 py-0.5 rounded flex items-center gap-1 ${
                            item.is_applied_solution
                              ? 'bg-emerald-100/70 text-emerald-900'
                              : 'bg-indigo-50 text-indigo-700'
                          }`}
                        >
                          {item.is_applied_solution ? '🛠️ Practical Applied Solution' : '✓ Verified Scholarly Feasibility'}
                        </span>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() =>
                              handleBookmarkTopic({
                                title: item.title,
                                archetype: item.archetype || item.type,
                                benefit_summary: item.benefit_summary || item.gap_rationale || item.research_angle,
                                trend_source: 'llm_keywords',
                              })
                            }
                            className={`inline-flex items-center gap-1 text-[11px] px-2 py-1 rounded-lg font-medium transition ${
                              savedTitlesMap[item.title]
                                ? 'bg-amber-50 text-amber-800 border border-amber-200'
                                : 'text-gray-600 hover:text-amber-700 hover:bg-amber-50/60'
                            }`}
                            title="Save topic for later use"
                          >
                            {savedTitlesMap[item.title] ? (
                              <>
                                <BookmarkCheck size={12} />
                                Saved
                              </>
                            ) : (
                              <>
                                <Bookmark size={12} />
                                Save Topic
                              </>
                            )}
                          </button>
                          <button
                            type="button"
                            onClick={() => handleSelectSuggestedTitle(item.title, false)}
                            className="text-[11px] text-gray-600 hover:text-indigo-600 px-2 py-1 font-medium transition"
                          >
                            Use as Title
                          </button>
                          <button
                            type="button"
                            onClick={() => handleSelectSuggestedTitle(item.title, true)}
                            className="flex items-center gap-1 bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] px-3 py-1 rounded-lg font-medium shadow-sm transition"
                          >
                            <Sparkles size={11} />
                            Select & Research Now
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* RECENT LITERATURE GAP-TO-TOPIC BUILDER */}
      <div className="bg-gradient-to-br from-amber-50/60 via-white to-orange-50/30 border border-amber-200 rounded-2xl p-5 shadow-sm space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-amber-100 text-amber-800 flex items-center justify-center shrink-0">
              <FileSearch size={17} />
            </div>
            <div>
              <h2 className="text-sm font-bold text-gray-900">
                Recent Literature Gap-to-Topic Builder
              </h2>
              <p className="text-xs text-gray-500">
                Source recent articles for your keywords, extract their limitations &amp; gaps, and build FINER-compliant topics around them.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <select
              value={gapYearFrom}
              onChange={(e) => setGapYearFrom(e.target.value)}
              className="px-2.5 py-1.5 text-xs border border-amber-200 rounded-lg bg-white text-gray-700 focus:outline-none"
              title="Minimum publication year"
            >
              <option value={String(new Date().getFullYear() - 1)}>Since {new Date().getFullYear() - 1}</option>
              <option value={String(new Date().getFullYear() - 2)}>Since {new Date().getFullYear() - 2}</option>
              <option value={String(new Date().getFullYear() - 3)}>Since {new Date().getFullYear() - 3}</option>
              <option value={String(new Date().getFullYear() - 5)}>Since {new Date().getFullYear() - 5}</option>
            </select>
            <select
              value={gapPaperLimit}
              onChange={(e) => setGapPaperLimit(Number(e.target.value))}
              className="px-2.5 py-1.5 text-xs border border-amber-200 rounded-lg bg-white text-gray-700 focus:outline-none"
              title="Max recent articles to analyze"
            >
              <option value={8}>8 Articles</option>
              <option value={12}>12 Articles</option>
              <option value={15}>15 Articles</option>
            </select>
            <button
              type="button"
              onClick={handleBuildGapTopics}
              disabled={buildingGapTopics}
              className="inline-flex items-center gap-1.5 bg-amber-700 hover:bg-amber-600 disabled:opacity-60 text-white text-xs font-medium px-4 py-1.5 rounded-lg shadow-xs transition"
            >
              {buildingGapTopics ? (
                <Loader2 size={13} className="animate-spin" />
              ) : (
                <FileSearch size={13} />
              )}
              Source Recent Articles &amp; Extract Gaps
            </button>
          </div>
        </div>

        {gapTopicsError && <p className="text-xs text-red-500">{gapTopicsError}</p>}

        {gapTopicsResult && (
          <div className="space-y-4 pt-2 border-t border-amber-100">
            {/* Sourced Articles Toggle */}
            <div className="bg-white border border-amber-100 rounded-xl p-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-gray-800">
                  Sourced Recent Articles ({gapTopicsResult.articles?.length || 0} works, {gapTopicsResult.year_from}–{gapTopicsResult.year_to})
                </span>
                <button
                  type="button"
                  onClick={() => setShowGapArticles((v) => !v)}
                  className="text-[11px] font-medium text-amber-800 hover:underline flex items-center gap-1"
                >
                  {showGapArticles ? 'Hide Articles' : 'Inspect Sourced Articles'}
                  {showGapArticles ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                </button>
              </div>
              {showGapArticles && (
                <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                  {(gapTopicsResult.articles || []).map((a) => (
                    <div key={a.index} className="text-[11px] border-t border-gray-100 pt-2 space-y-0.5">
                      <div className="flex items-start justify-between gap-2">
                        <span className="font-semibold text-gray-900">
                          [{a.index}] {a.title} ({a.year || 'n.d.'})
                        </span>
                        {a.url && (
                          <a
                            href={a.url}
                            target="_blank"
                            rel="noreferrer"
                            className="shrink-0 text-indigo-600 hover:underline inline-flex items-center gap-0.5"
                          >
                            Link <ExternalLink size={10} />
                          </a>
                        )}
                      </div>
                      <p className="text-gray-500">
                        {(a.authors || []).slice(0, 2).join(', ')} {a.journal ? `• ${a.journal}` : ''} • Citations: {a.citation_count || 0}
                      </p>
                      {a.abstract && <p className="text-gray-600 line-clamp-2">{a.abstract}</p>}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Extracted Gaps & Limitations */}
            {gapTopicsResult.extracted_gaps?.length > 0 && (
              <div className="space-y-2">
                <p className="text-xs font-semibold text-gray-800">
                  Extracted Gaps &amp; Limitations ({gapTopicsResult.extracted_gaps.length}):
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {gapTopicsResult.extracted_gaps.map((gap, gIdx) => (
                    <div
                      key={gIdx}
                      className="bg-white border border-amber-200 rounded-xl p-3 space-y-1 shadow-xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-xs font-bold text-amber-950">
                          {gap.gap_id ? `${gap.gap_id}: ` : ''}{gap.gap_title}
                        </span>
                        {gap.severity && (
                          <span className="shrink-0 text-[10px] px-1.5 py-0.5 rounded bg-amber-100 text-amber-900 font-semibold">
                            {gap.severity}
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-gray-600 leading-snug">{gap.limitation_detail}</p>
                      {gap.evidence_papers && (
                        <p className="text-[10px] text-amber-800 font-medium">
                          Observed in sourced articles: {gap.evidence_papers}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Topics Built Around Gaps */}
            {gapTopicsResult.topics?.length > 0 && (
              <div className="space-y-2">
                <p className="text-xs font-semibold text-gray-800">
                  Topics Built Around Extracted Gaps ({gapTopicsResult.topics.length}):
                </p>
                <div className="grid gap-2.5">
                  {gapTopicsResult.topics.map((t, tIdx) => (
                    <div
                      key={tIdx}
                      className="bg-white border border-amber-200 rounded-xl p-3.5 space-y-1.5 shadow-sm"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <h4 className="text-xs font-semibold text-gray-900 leading-snug">
                          "{t.title}"
                        </h4>
                        <span className="shrink-0 text-[10px] font-semibold px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200">
                          {t.archetype || 'Gap-Driven Study'}
                        </span>
                      </div>
                      {t.addressed_gap && (
                        <p className="text-[11px] text-amber-900 bg-amber-50/70 border border-amber-100 rounded-lg px-2.5 py-1">
                          <span className="font-semibold">Addresses Gap: </span>
                          {t.addressed_gap}
                        </p>
                      )}
                      {t.benefit_summary && (
                        <p className="text-[11px] text-gray-600">{t.benefit_summary}</p>
                      )}
                      {t.feasibility_note && (
                        <p className="text-[11px] text-gray-500">
                          <span className="font-medium text-gray-700">Feasibility &amp; Rigor: </span>
                          {t.feasibility_note}
                        </p>
                      )}
                      {Array.isArray(t.quality_checks) && t.quality_checks.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {t.quality_checks.map((qc, qIdx) => (
                            <span
                              key={qIdx}
                              className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 font-medium"
                            >
                              ✓ {qc}
                            </span>
                          ))}
                        </div>
                      )}
                      <div className="flex items-center justify-end gap-2 pt-1">
                        <button
                          type="button"
                          onClick={() =>
                            handleBookmarkTopic({
                              title: t.title,
                              archetype: t.archetype || 'Gap-Driven Study',
                              benefit_summary: `${t.addressed_gap ? `Gap: ${t.addressed_gap}. ` : ''}${t.benefit_summary || ''}`,
                              trend_source: 'literature_gaps',
                            })
                          }
                          className={`inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg font-medium transition ${
                            savedTitlesMap[t.title]
                              ? 'bg-amber-50 text-amber-800 border border-amber-200'
                              : 'text-gray-600 hover:text-amber-700 hover:bg-amber-50'
                          }`}
                        >
                          {savedTitlesMap[t.title] ? (
                            <>
                              <BookmarkCheck size={12} />
                              Saved
                            </>
                          ) : (
                            <>
                              <Bookmark size={12} />
                              Save Topic
                            </>
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleSelectSuggestedTitle(t.title, false)}
                          className="text-[11px] text-gray-600 hover:text-indigo-600 px-2 py-1 font-medium transition"
                        >
                          Use as Title
                        </button>
                        <button
                          type="button"
                          onClick={() => handleSelectSuggestedTitle(t.title, true)}
                          className="flex items-center gap-1 bg-amber-700 hover:bg-amber-600 text-white text-[11px] px-3 py-1 rounded-lg font-medium shadow-sm transition"
                        >
                          <Sparkles size={11} />
                          Select &amp; Research Now
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* GOOGLE TRENDS EXPLORER */}
      <div className="bg-gradient-to-br from-emerald-50/60 via-white to-teal-50/40 border border-emerald-200 rounded-2xl p-5 shadow-sm space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-emerald-100 text-emerald-700 flex items-center justify-center">
              <TrendingUp size={17} />
            </div>
            <div>
              <h2 className="text-sm font-bold text-gray-900">
                Google Trends Research Radar
              </h2>
              <p className="text-xs text-gray-500">
                Discover the most current real-world trends and turn them into publishable research topics.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setShowTrendsPanel(!showTrendsPanel)}
            className="text-xs font-medium text-emerald-700 hover:text-emerald-900 flex items-center gap-1"
          >
            {showTrendsPanel ? 'Hide' : 'Explore Trends'}
            {showTrendsPanel ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        </div>

        {showTrendsPanel && (
          <div className="space-y-3 pt-2 border-t border-emerald-100">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <div>
                <label className="text-[11px] font-semibold text-gray-700 flex items-center gap-1 mb-1">
                  <Globe size={12} className="text-emerald-600" />
                  Region
                </label>
                <select
                  value={trendsGeo}
                  onChange={(e) => setTrendsGeo(e.target.value)}
                  className="w-full px-3 py-1.5 text-xs border border-gray-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500"
                >
                  <option value="US">United States (US)</option>
                  <option value="GB">United Kingdom (GB)</option>
                  <option value="NG">Nigeria (NG)</option>
                  <option value="IN">India (IN)</option>
                  <option value="CA">Canada (CA)</option>
                  <option value="AU">Australia (AU)</option>
                  <option value="DE">Germany (DE)</option>
                </select>
              </div>
              <div className="sm:col-span-2">
                <label className="text-[11px] font-semibold text-gray-700 mb-1 block">
                  Research Domain Filter (Optional)
                </label>
                <input
                  type="text"
                  value={trendsDomain}
                  onChange={(e) => setTrendsDomain(e.target.value)}
                  placeholder="e.g. artificial intelligence, public health, renewable energy, fintech"
                  className="w-full px-3 py-1.5 text-xs border border-gray-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleFetchTrends}
                disabled={loadingTrends}
                className="inline-flex items-center gap-1.5 bg-white hover:bg-emerald-50 text-emerald-800 border border-emerald-300 text-xs font-medium px-3.5 py-1.5 rounded-lg transition disabled:opacity-60"
              >
                {loadingTrends ? <Loader2 size={12} className="animate-spin" /> : <TrendingUp size={12} />}
                Fetch Live Google Trends
              </button>
              <button
                type="button"
                onClick={handleGenerateTrendIdeas}
                disabled={loadingTrendIdeas}
                className="inline-flex items-center gap-1.5 bg-emerald-700 hover:bg-emerald-600 text-white text-xs font-medium px-4 py-1.5 rounded-lg shadow-xs transition disabled:opacity-60"
              >
                {loadingTrendIdeas ? <Loader2 size={12} className="animate-spin" /> : <Sparkles size={12} />}
                Turn Current Trends into Research Ideas (AI)
              </button>
            </div>

            {trendsError && <p className="text-xs text-red-500">{trendsError}</p>}

            {liveTrends.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-[11px] font-semibold text-gray-700">
                  Live Google Trends ({trendsGeo}) — click any trend to add as a keyword:
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {liveTrends.map((t, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => handleAppendKeyword(t.title)}
                      title={t.news_title || `Traffic: ${t.traffic || 'Trending'}`}
                      className="inline-flex items-center gap-1.5 bg-white hover:bg-emerald-50 border border-gray-200 hover:border-emerald-300 text-gray-800 text-[11px] px-2.5 py-1 rounded-full transition"
                    >
                      <Plus size={10} className="text-emerald-600" />
                      <span className="font-medium">{t.title}</span>
                      {t.traffic && (
                        <span className="text-[10px] text-emerald-700 font-semibold">{t.traffic}</span>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {trendIdeas.length > 0 && (
              <div className="space-y-2 pt-1">
                <p className="text-xs font-semibold text-gray-800">
                  AI Research Topics from Current Google Trends ({trendIdeas.length}):
                </p>
                <div className="grid gap-2">
                  {trendIdeas.map((idea, i) => (
                    <div
                      key={i}
                      className="bg-white border border-emerald-200 rounded-xl p-3 space-y-1.5 shadow-xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <h4 className="text-xs font-semibold text-gray-900">"{idea.title}"</h4>
                        {idea.trend_anchor && (
                          <span className="shrink-0 text-[10px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 font-medium">
                            Trend: {idea.trend_anchor}
                          </span>
                        )}
                      </div>
                      {idea.benefit_summary && (
                        <p className="text-[11px] text-gray-600">{idea.benefit_summary}</p>
                      )}
                      {idea.keywords && (
                        <p className="text-[10px] text-gray-500">Keywords: {idea.keywords}</p>
                      )}
                      <div className="flex items-center justify-end gap-2 pt-1">
                        <button
                          type="button"
                          onClick={() =>
                            handleBookmarkTopic({
                              title: idea.title,
                              keywords: idea.keywords,
                              archetype: idea.archetype || 'Trend Research',
                              benefit_summary: idea.benefit_summary,
                              trend_source: 'google_trends',
                            })
                          }
                          className={`inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg font-medium transition ${
                            savedTitlesMap[idea.title]
                              ? 'bg-amber-50 text-amber-800 border border-amber-200'
                              : 'text-gray-600 hover:text-amber-700 hover:bg-amber-50'
                          }`}
                        >
                          {savedTitlesMap[idea.title] ? (
                            <>
                              <BookmarkCheck size={12} />
                              Saved
                            </>
                          ) : (
                            <>
                              <Bookmark size={12} />
                              Save Topic
                            </>
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setForm((f) => ({
                              ...f,
                              title: idea.title,
                              keywords: idea.keywords || f.keywords,
                            }));
                            if (idea.keywords) setKeywordInput(idea.keywords);
                          }}
                          className="text-[11px] bg-emerald-700 hover:bg-emerald-600 text-white px-3 py-1 rounded-lg font-medium transition"
                        >
                          Use as Title
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      <form onSubmit={(e) => handleStartResearchAndCreate(e)} className="space-y-6">
        {/* Article title */}
        <div className="bg-white border border-gray-200 rounded-xl p-5 shadow-sm space-y-2">
          <div className="flex items-center justify-between gap-2">
            <label className="block text-sm font-semibold text-gray-800">
              Article Title <span className="text-red-500">*</span>
            </label>
            {form.title.trim() && (
              <button
                type="button"
                onClick={() =>
                  handleBookmarkTopic({
                    title: form.title,
                    keywords: form.keywords || keywordInput,
                    trend_source: 'manual',
                  })
                }
                className={`inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-lg font-medium transition ${
                  savedTitlesMap[form.title.trim()]
                    ? 'bg-amber-50 text-amber-800 border border-amber-200'
                    : 'bg-gray-50 hover:bg-amber-50 text-gray-700 hover:text-amber-800 border border-gray-200'
                }`}
              >
                {savedTitlesMap[form.title.trim()] ? (
                  <>
                    <BookmarkCheck size={13} />
                    Saved to Topic Bank
                  </>
                ) : (
                  <>
                    <Bookmark size={13} />
                    Save Topic for Later
                  </>
                )}
              </button>
            )}
          </div>
          <input
            type="text"
            name="title"
            value={form.title}
            onChange={handleChange}
            placeholder="e.g., Federated Learning for Genomic Privacy: A Critical Synthesis of Empirical Trade-offs"
            className="w-full border border-gray-300 rounded-lg px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
          <p className="text-xs text-gray-400">
            This title will be used to automatically query OpenAlex, Semantic Scholar, and arXiv for verified peer-reviewed articles.
          </p>
        </div>

        {/* Journal lookup — only for journal target */}
        {publicationTarget === 'journal' && (
        <div id="journal-target-section" className="paper-sheet rounded-lg p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1">
            <div>
              <h2 className="font-semibold text-gray-800 text-sm">Target Journal & Formatting Requirements (Optional)</h2>
              <p className="text-xs text-gray-500">
                Pick from popular niches or type your target journal to auto-apply citation styles and section constraints.
              </p>
            </div>
            {selectedJournalCategory && (
              <button
                type="button"
                onClick={() => {
                  setSelectedJournalCategory('');
                  setSelectedJournalSubcategory('');
                  setSelectedJournalId('');
                }}
                className="text-xs text-indigo-600 hover:text-indigo-800 font-medium self-start sm:self-auto"
              >
                Reset Niche Filter
              </button>
            )}
          </div>

          {/* Niche / Category Browser */}
          <div className="bg-gray-50 border border-gray-200 rounded-lg p-3.5 space-y-3">
            <div className="text-xs font-semibold text-gray-700 flex items-center gap-1.5">
              <BookOpen size={13} className="text-indigo-600" />
              <span>Browse by Category & Sub-category:</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {/* Category Dropdown */}
              <div>
                <label className="block text-[11px] font-medium text-gray-600 mb-1">
                  Niche / Academic Field
                </label>
                <select
                  value={selectedJournalCategory}
                  onChange={(e) => {
                    setSelectedJournalCategory(e.target.value);
                    setSelectedJournalSubcategory('');
                    setSelectedJournalId('');
                  }}
                  className="w-full bg-white border border-gray-300 rounded-lg px-2.5 py-1.5 text-xs text-gray-800 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                >
                  <option value="">Select a Category / Niche...</option>
                  {JOURNAL_CATEGORIES.map((cat) => (
                    <option key={cat.id} value={cat.id}>
                      {cat.name}
                    </option>
                  ))}
                </select>
              </div>

              {/* Sub-category Dropdown (Optional) */}
              <div>
                <label className="block text-[11px] font-medium text-gray-600 mb-1">
                  Sub-Category <span className="text-gray-400 font-normal">(Optional)</span>
                </label>
                <select
                  disabled={!selectedJournalCategory}
                  value={selectedJournalSubcategory}
                  onChange={(e) => {
                    setSelectedJournalSubcategory(e.target.value);
                    setSelectedJournalId('');
                  }}
                  className="w-full bg-white border border-gray-300 rounded-lg px-2.5 py-1.5 text-xs text-gray-800 focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:opacity-50 disabled:bg-gray-100"
                >
                  <option value="">
                    {selectedJournalCategory ? 'All Sub-categories in this Niche' : 'Select a Category first'}
                  </option>
                  {selectedJournalCategory &&
                    JOURNAL_CATEGORIES.find((c) => c.id === selectedJournalCategory)?.subcategories?.map((sub) => (
                      <option key={sub.id} value={sub.id}>
                        {sub.name}
                      </option>
                    ))}
                </select>
              </div>
            </div>

            {/* Curated Journals in Selected Category/Subcategory */}
            {selectedJournalCategory && (() => {
              const currentCat = JOURNAL_CATEGORIES.find((c) => c.id === selectedJournalCategory);
              if (!currentCat) return null;

              let availableJournals = [];
              if (selectedJournalSubcategory) {
                const sub = currentCat.subcategories.find((s) => s.id === selectedJournalSubcategory);
                if (sub) availableJournals = sub.journals || [];
              } else {
                availableJournals = currentCat.subcategories.flatMap((s) => s.journals || []);
              }

              return (
                <div className="pt-2 border-t border-gray-200">
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-[11px] font-semibold text-gray-700">
                      Select Target Journal ({availableJournals.length} available):
                    </span>
                    {selectedJournalId && (
                      <span className="text-[11px] text-emerald-600 font-medium flex items-center gap-1">
                        <CheckCircle2 size={12} /> Format Profile Applied
                      </span>
                    )}
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2 max-h-56 overflow-y-auto pr-1">
                    {availableJournals.map((j) => {
                      const isSelected = selectedJournalId === j.name || form.journal_name === j.name;
                      return (
                        <div
                          key={j.name}
                          onClick={() => handleSelectCatalogJournal(j)}
                          className={`p-2.5 rounded-lg border text-left cursor-pointer transition-all ${
                            isSelected
                              ? 'bg-indigo-50/80 border-indigo-400 ring-1 ring-indigo-400 shadow-xs'
                              : 'bg-white border-gray-200 hover:border-indigo-300 hover:bg-gray-50'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-1">
                            <span className="text-xs font-semibold text-gray-900 leading-snug line-clamp-1">
                              {j.name}
                            </span>
                            <span className="text-[10px] uppercase font-bold px-1.5 py-0.5 rounded bg-gray-100 text-gray-600 shrink-0">
                              {j.citation_style}
                            </span>
                          </div>
                          <div className="flex items-center gap-2 mt-1 text-[11px] text-gray-500">
                            <span>{j.publisher}</span>
                            <span>•</span>
                            <span>{j.sections?.length || 0} sections</span>
                            {j.abstract_type && (
                              <>
                                <span>•</span>
                                <span className="truncate">{j.abstract_type.split(' ')[0]} Abstract</span>
                              </>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })()}
          </div>

          {/* Manual Input Fallback */}
          <div className="space-y-1.5">
            <span className="text-[11px] font-medium text-gray-500 block">
              Or manually enter journal details / paste guideline URL:
            </span>
            <div className="flex flex-col sm:flex-row gap-2">
              <input
                type="text"
                name="journal_name"
                value={form.journal_name}
                onChange={(e) => {
                  handleChange(e);
                  setSelectedJournalId('');
                }}
                placeholder="e.g., Nature Medicine, IEEE Transactions, Lancet"
                className="flex-1 min-w-0 border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <input
                type="url"
                name="journal_url"
                value={form.journal_url}
                onChange={handleChange}
                placeholder="Or paste Journal Guidelines URL"
                className="flex-1 border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <button
                type="button"
                onClick={handleLookup}
                disabled={lookupLoading}
                className="flex items-center gap-1.5 bg-gray-100 hover:bg-gray-200 text-gray-700 text-xs px-3.5 py-2 rounded-lg font-medium transition-colors shrink-0"
              >
                {lookupLoading ? <Loader2 size={13} className="animate-spin" /> : <Search size={13} />}
                Find Format
              </button>
            </div>
          </div>
          {lookupError && <p className="text-amber-600 text-xs">{lookupError}</p>}
          {journalProfile && <JournalProfileCard profile={journalProfile} />}
        </div>
        )}

        {/* ResearchGate upload format — applied automatically */}
        {publicationTarget === 'researchgate' && (
          <div className="paper-sheet rounded-lg p-5 space-y-3">
            <div className="flex items-start gap-2">
              <Globe size={16} className="text-teal-600 mt-0.5 shrink-0" />
              <div>
                <h2 className="font-semibold text-gray-800 text-sm">
                  ResearchGate Upload Format (Applied Automatically)
                </h2>
                <p className="text-xs text-gray-500">
                  These are the fields ResearchGate asks for when you upload a full-text preprint.
                </p>
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px] text-gray-700">
              <div className="bg-gray-50 border border-gray-200 rounded-lg px-3 py-2">
                <strong>Title + Authors:</strong> full names, affiliations, and the email of the corresponding author.
              </div>
              <div className="bg-gray-50 border border-gray-200 rounded-lg px-3 py-2">
                <strong>Abstract:</strong> one paragraph, up to 300 words, no headings.
              </div>
              <div className="bg-gray-50 border border-gray-200 rounded-lg px-3 py-2">
                <strong>Keywords:</strong> 3 to 6 keywords.
              </div>
              <div className="bg-gray-50 border border-gray-200 rounded-lg px-3 py-2">
                <strong>References:</strong> APA 7th style list.
              </div>
            </div>
            <JournalProfileCard profile={journalProfile} />
          </div>
        )}

        {/* Author & Department Information */}
        <div className="bg-white rounded-xl border border-gray-200 p-5 shadow-sm space-y-3">
          <div className="flex items-center gap-2">
            <Users size={16} className="text-indigo-600" />
            <div>
              <h2 className="font-semibold text-gray-800 text-sm">Author & Affiliation Details (Carried onto Exports)</h2>
              <p className="text-xs text-gray-400">
                Specify primary author credentials and department. Additional co-authors can be added in the manuscript studio.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs pt-1">
            <div className="space-y-1">
              <label className="block text-[11px] font-semibold text-gray-700">
                Full Name
              </label>
              <div className="relative">
                <input
                  type="text"
                  name="author_name"
                  value={form.author_name}
                  onChange={handleChange}
                  placeholder="e.g. Dr. Jane Smith, Ph.D."
                  className="w-full border border-gray-300 rounded-lg pl-8 pr-3 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
                <GraduationCap size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400" />
              </div>
            </div>

            <div className="space-y-1">
              <label className="block text-[11px] font-semibold text-gray-700">
                Department
              </label>
              <div className="relative">
                <input
                  type="text"
                  name="author_affiliation"
                  value={form.author_affiliation}
                  onChange={handleChange}
                  placeholder="e.g. Department of Computer Science & Engineering"
                  className="w-full border border-gray-300 rounded-lg pl-8 pr-3 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
                <Building size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400" />
              </div>
            </div>

            <div className="space-y-1">
              <label className="block text-[11px] font-semibold text-gray-700">
                Institution / University
              </label>
              <input
                type="text"
                name="author_institution"
                value={form.author_institution}
                onChange={handleChange}
                placeholder="e.g. Stanford University"
                className="w-full border border-gray-300 rounded-lg px-3 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>

            <div className="space-y-1">
              <label className="block text-[11px] font-semibold text-gray-700">
                Email Address
              </label>
              <div className="relative">
                <input
                  type="email"
                  name="author_email"
                  value={form.author_email}
                  onChange={handleChange}
                  placeholder="e.g. jsmith@stanford.edu"
                  className="w-full border border-gray-300 rounded-lg pl-8 pr-3 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
                <Mail size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400" />
              </div>
            </div>
          </div>
        </div>

        {/* LLM Provider Selection */}
        <div className="bg-white rounded-xl border border-gray-200 p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-semibold text-gray-800 text-sm">Drafting Engine (Free Cloud API / Local)</h2>
              <p className="text-xs text-gray-400">Choose between cloud free-tier (Groq, Gemini) or local offline (Ollama)</p>
            </div>
            <ProviderSelector value={llm} onChange={setLlm} />
          </div>
        </div>

        {error && <p className="text-red-500 text-sm font-medium">{error}</p>}

        {/* Submit */}
        <button
          type="submit"
          className="w-full flex items-center justify-center gap-2 bg-[#7A1F2B] hover:bg-[#611722] text-white font-medium py-3 rounded-lg transition-all text-sm"
        >
          <ArrowRight size={16} />
          {isResearchGateTarget(form.journal_name)
            ? 'Open ResearchGate Headings & Collect References →'
            : journalProfile || form.journal_name
            ? 'Open Journal Headings & Collect References →'
            : 'Next: Choose Target Journal →'}
        </button>
      </form>
    </div>
  );
}
