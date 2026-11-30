import React, { useState, useEffect, useMemo } from 'react';
import {
  Plus,
  Trash2,
  Edit2,
  BookMarked,
  Loader2,
  ExternalLink,
  Search,
  ShieldCheck,
  AlertTriangle,
  CheckCircle2,
  Sparkles,
  RefreshCw,
  X,
  Copy,
  Check,
  ChevronRight,
  PanelRightClose,
  FileText,
  Compass,
  Link as LinkIcon,
  Globe,
} from 'lucide-react';
import {
  getReferences,
  addReference,
  updateReference,
  deleteReference,
  syncInternalReferences,
} from '../api/references';
import { autoResearch, verifyCitations } from '../api/research';

export default function ReferencePanel({
  projectId,
  projectTitle,
  currentEditorText = '',
  onClose,
  onInsertCitation,
  onReferencesChange,
}) {
  const [references, setReferences] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [filterQuery, setFilterQuery] = useState('');
  const [mode, setMode] = useState('list'); // 'list' | 'find' | 'manual' | 'doi'
  const [error, setError] = useState('');
  const [notification, setNotification] = useState(null);
  const [copiedId, setCopiedId] = useState(null);

  // Search & Auto-Research state
  const [searchQuery, setSearchQuery] = useState('');
  const [yearFrom, setYearFrom] = useState('');
  const [yearTo, setYearTo] = useState('');
  const [researchPage, setResearchPage] = useState(1);
  const [researching, setResearching] = useState(false);

  // Manual Add state
  const [manualTitle, setManualTitle] = useState('');
  const [manualAuthors, setManualAuthors] = useState('');
  const [manualYear, setManualYear] = useState('');
  const [manualJournal, setManualJournal] = useState('');
  const [manualDoi, setManualDoi] = useState('');
  const [manualUrl, setManualUrl] = useState('');
  const [addingManual, setAddingManual] = useState(false);

  // DOI Quick Add
  const [quickDoi, setQuickDoi] = useState('');
  const [addingDoi, setAddingDoi] = useState(false);

  // Edit Reference Modal state
  const [editingRef, setEditingRef] = useState(null);
  const [editTitle, setEditTitle] = useState('');
  const [editAuthors, setEditAuthors] = useState('');
  const [editYear, setEditYear] = useState('');
  const [editJournal, setEditJournal] = useState('');
  const [editDoi, setEditDoi] = useState('');
  const [editUrl, setEditUrl] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);

  // In-text citation verification & sync
  const [verifying, setVerifying] = useState(false);
  const [verifyReport, setVerifyReport] = useState(null);
  const [syncingInternal, setSyncingInternal] = useState(false);

  const loadRefs = () => {
    if (!projectId) return;
    getReferences(projectId)
      .then((res) => {
        const data = res.data || [];
        setReferences(data);
        setLoaded(true);
        onReferencesChange?.(data);
      })
      .catch(() => setLoaded(true));
  };

  useEffect(() => {
    loadRefs();
  }, [projectId]);

  // Helper to extract clean direct URL / "Where to find it"
  const getWhereToFind = (ref) => {
    let url = null;
    let sourceLabel = 'Online Article';

    if (ref.metadata_json) {
      try {
        const meta = JSON.parse(ref.metadata_json);
        if (meta.url) url = meta.url;
        if (meta.source) sourceLabel = meta.source;
      } catch {}
    }

    if (!url && ref.doi) {
      const cleanDoi = ref.doi.replace('https://doi.org/', '').replace('http://dx.doi.org/', '');
      url = `https://doi.org/${cleanDoi}`;
      sourceLabel = 'CrossRef DOI';
    }

    if (!url && (ref.raw_text || ref.formatted_apa)) {
      const q = encodeURIComponent(ref.raw_text || ref.formatted_apa.substring(0, 100));
      url = `https://scholar.google.com/scholar?q=${q}`;
      sourceLabel = 'Google Scholar Search';
    }

    return { url, sourceLabel };
  };

  // Helper to extract author-year marker for citation insertion
  const getCitationMarker = (ref) => {
    if (ref.metadata_json) {
      try {
        const meta = JSON.parse(ref.metadata_json);
        const authors = meta.authors || [];
        const year = meta.year || 'n.d.';
        if (authors.length === 1) {
          const name = authors[0].split(',')[0].trim();
          return `(${name}, ${year})`;
        } else if (authors.length === 2) {
          const n1 = authors[0].split(',')[0].trim();
          const n2 = authors[1].split(',')[0].trim();
          return `(${n1} & ${n2}, ${year})`;
        } else if (authors.length > 2) {
          const n1 = authors[0].split(',')[0].trim();
          return `(${n1} et al., ${year})`;
        }
      } catch {}
    }
    if (ref.raw_text) {
      return `(${ref.raw_text.substring(0, 20)}...)`;
    }
    return `[${ref.id}]`;
  };

  // Filtered references
  const filteredReferences = useMemo(() => {
    if (!filterQuery.trim()) return references;
    const q = filterQuery.toLowerCase().trim();
    return references.filter((r) => {
      const text = `${r.formatted_apa || ''} ${r.raw_text || ''} ${r.doi || ''} ${r.metadata_json || ''}`.toLowerCase();
      return text.includes(q);
    });
  }, [references, filterQuery]);

  // Handle Manual Reference Submission
  const handleAddCustomReference = async (e) => {
    e?.preventDefault();
    if (!manualTitle.trim()) {
      setError('Article title is required.');
      return;
    }
    setAddingManual(true);
    setError('');
    setNotification(null);

    try {
      const payload = {
        title: manualTitle.trim(),
        authors: manualAuthors.trim(),
        year: manualYear.trim() || undefined,
        journal: manualJournal.trim() || undefined,
        doi: manualDoi.trim() || undefined,
        url: manualUrl.trim() || undefined,
      };

      const res = await addReference(projectId, payload);
      setReferences((prev) => [res.data, ...prev]);
      setManualTitle('');
      setManualAuthors('');
      setManualYear('');
      setManualJournal('');
      setManualDoi('');
      setManualUrl('');
      setMode('list');
      setNotification({
        type: 'success',
        text: 'Reference added with verified "Where to find it" link.',
      });
    } catch {
      setError('Failed to add reference. Please check the inputs.');
    } finally {
      setAddingManual(false);
    }
  };

  // Handle Quick DOI Add
  const handleAddDoi = async () => {
    if (!quickDoi.trim()) return;
    setAddingDoi(true);
    setError('');
    setNotification(null);

    try {
      const res = await addReference(projectId, { doi: quickDoi.trim() });
      setReferences((prev) => [res.data, ...prev]);
      setQuickDoi('');
      setMode('list');
      setNotification({
        type: 'success',
        text: 'DOI resolved and added to manuscript references.',
      });
    } catch {
      setError('Failed to resolve DOI. Ensure the DOI format is correct.');
    } finally {
      setAddingDoi(false);
    }
  };

  // Open Edit Modal
  const handleOpenEdit = (ref) => {
    setEditingRef(ref);
    let meta = {};
    if (ref.metadata_json) {
      try {
        meta = JSON.parse(ref.metadata_json);
      } catch {}
    }
    setEditTitle(meta.title || ref.raw_text || '');
    setEditAuthors(Array.isArray(meta.authors) ? meta.authors.join(', ') : meta.authors || '');
    setEditYear(meta.year || '');
    setEditJournal(meta.journal || '');
    setEditDoi(ref.doi || meta.doi || '');
    setEditUrl(meta.url || '');
  };

  // Save Edit
  const handleSaveEdit = async () => {
    if (!editingRef) return;
    setSavingEdit(true);
    setError('');

    try {
      const payload = {
        title: editTitle.trim(),
        authors: editAuthors.trim(),
        year: editYear.trim() || undefined,
        journal: editJournal.trim() || undefined,
        doi: editDoi.trim() || undefined,
        url: editUrl.trim() || undefined,
      };

      const res = await updateReference(projectId, editingRef.id, payload);
      setReferences((prev) => prev.map((r) => (r.id === editingRef.id ? res.data : r)));
      setEditingRef(null);
      setNotification({ type: 'success', text: 'Reference updated successfully.' });
    } catch {
      setError('Failed to update reference.');
    } finally {
      setSavingEdit(false);
    }
  };

  // Delete Reference
  const handleDelete = async (refId) => {
    if (!window.confirm('Are you sure you want to remove this reference?')) return;
    try {
      await deleteReference(projectId, refId);
      setReferences((prev) => prev.filter((r) => r.id !== refId));
      setNotification({ type: 'info', text: 'Reference removed.' });
    } catch {
      setError('Failed to delete reference.');
    }
  };

  // Copy citation
  const handleCopyCitation = (ref) => {
    const text = ref.formatted_apa || ref.raw_text || ref.doi || '';
    navigator.clipboard.writeText(text);
    setCopiedId(ref.id);
    setTimeout(() => setCopiedId(null), 1500);
  };

  // Insert citation marker into editor
  const handleInsert = (ref) => {
    const marker = getCitationMarker(ref);
    if (onInsertCitation) {
      onInsertCitation(marker);
      setNotification({ type: 'success', text: `Inserted ${marker} into active editor.` });
    } else {
      navigator.clipboard.writeText(marker);
      setNotification({ type: 'success', text: `Copied ${marker} to clipboard! Paste into editor.` });
    }
  };

  // Find More Papers / Auto-Research
  const handleFindMore = async (customQuery = null) => {
    if (!projectTitle && !customQuery) return;
    setResearching(true);
    setError('');
    setNotification(null);

    const q = customQuery !== null ? customQuery : searchQuery.trim();
    const pageToUse = q ? 1 : researchPage + 1;

    try {
      const res = await autoResearch(
        projectId,
        projectTitle,
        8,
        pageToUse,
        q || null,
        yearFrom || null,
        yearTo || null
      );
      const newCount = res.data?.new_count ?? 0;
      const totalCount = res.data?.total_references ?? references.length + newCount;

      if (newCount > 0) {
        setNotification({
          type: 'success',
          text: `Found & registered ${newCount} peer-reviewed paper${newCount > 1 ? 's' : ''}! (${totalCount} total)`,
        });
        if (!q) setResearchPage(pageToUse);
        loadRefs();
        setMode('list');
      } else {
        setNotification({
          type: 'info',
          text: 'No additional papers found for this exact query. Try another keyword above.',
        });
        if (!q) setResearchPage((p) => p + 1);
      }
    } catch {
      setError('Failed to fetch literature. Check network connection.');
    } finally {
      setResearching(false);
    }
  };

  // Verify In-Text Citations
  const handleVerifyInline = async () => {
    if (!currentEditorText || currentEditorText.trim() === '') {
      setError('Active editor section is currently empty.');
      return;
    }
    setVerifying(true);
    setError('');
    setNotification(null);
    try {
      const res = await verifyCitations(projectId, currentEditorText);
      setVerifyReport(res.data);
    } catch {
      setError('Citation verification failed.');
    } finally {
      setVerifying(false);
    }
  };

  // Sync Internal In-Text Citations into Reference Ledger
  const handleSyncInternal = async () => {
    if (!currentEditorText || currentEditorText.trim() === '') {
      setError('Active editor section is empty. Write or draft content with citations first.');
      return;
    }
    setSyncingInternal(true);
    setError('');
    setNotification(null);

    try {
      const res = await syncInternalReferences(projectId, currentEditorText);
      const syncedCount = res.data?.synced_count || 0;
      if (syncedCount > 0) {
        setNotification({
          type: 'success',
          text: `Extracted & added ${syncedCount} internal in-text citation${syncedCount > 1 ? 's' : ''} to reference list with verified links!`,
        });
        loadRefs();
        setVerifyReport(null);
      } else {
        setNotification({
          type: 'info',
          text: 'All internal citations in this section are already in the reference ledger.',
        });
      }
    } catch {
      setError('Failed to sync internal citations.');
    } finally {
      setSyncingInternal(false);
    }
  };

  return (
    <div className="flex flex-col h-full gap-3 text-gray-800">
      {/* Top Header & Close button */}
      <div className="flex items-center justify-between border-b border-gray-100 pb-2.5">
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-lg bg-indigo-50 text-indigo-600">
            <BookMarked size={16} />
          </div>
          <div>
            <h3 className="font-bold text-gray-900 text-sm">References</h3>
            <p className="text-[11px] text-gray-500">{references.length} verified citations</p>
          </div>
        </div>

        <div className="flex items-center gap-1">
          {onClose && (
            <button
              onClick={onClose}
              className="p-1 rounded-lg text-gray-400 hover:text-gray-600 hover:bg-gray-100 transition"
              title="Collapse References Panel"
            >
              <PanelRightClose size={15} />
            </button>
          )}
        </div>
      </div>

      {/* Navigation / Mode Pills */}
      <div className="flex bg-gray-100/80 p-0.5 rounded-lg text-xs gap-0.5">
        <button
          onClick={() => setMode('list')}
          className={`flex-1 py-1.5 rounded-md font-medium transition text-center ${
            mode === 'list' ? 'bg-white text-indigo-700 shadow-2xs' : 'text-gray-600 hover:text-gray-900'
          }`}
        >
          Ledger ({references.length})
        </button>
        <button
          onClick={() => setMode('find')}
          className={`flex-1 py-1.5 rounded-md font-medium transition text-center ${
            mode === 'find' ? 'bg-white text-indigo-700 shadow-2xs' : 'text-gray-600 hover:text-gray-900'
          }`}
        >
          🔍 Search
        </button>
        <button
          onClick={() => setMode('manual')}
          className={`flex-1 py-1.5 rounded-md font-medium transition text-center ${
            mode === 'manual' ? 'bg-white text-indigo-700 shadow-2xs' : 'text-gray-600 hover:text-gray-900'
          }`}
        >
          + Manual
        </button>
        <button
          onClick={() => setMode('doi')}
          className={`flex-1 py-1.5 rounded-md font-medium transition text-center ${
            mode === 'doi' ? 'bg-white text-indigo-700 shadow-2xs' : 'text-gray-600 hover:text-gray-900'
          }`}
        >
          DOI
        </button>
      </div>

      {/* Quick Action Strip (Sync Internal & Verify Citations) */}
      <div className="flex items-center gap-1.5 p-1 bg-gray-50 rounded-lg border border-gray-100 text-xs">
        <button
          onClick={handleSyncInternal}
          disabled={syncingInternal}
          className="flex-1 flex items-center justify-center gap-1 py-1.5 px-2 bg-white hover:bg-indigo-50 border border-gray-200 rounded text-indigo-700 font-semibold shadow-2xs transition"
          title="Detect citations in section text and add missing ones to reference list with search links"
        >
          {syncingInternal ? <Loader2 size={12} className="animate-spin" /> : <Sparkles size={12} />}
          <span>Sync Citations</span>
        </button>

        <button
          onClick={handleVerifyInline}
          disabled={verifying}
          className="flex-1 flex items-center justify-center gap-1 py-1.5 px-2 bg-white hover:bg-emerald-50 border border-gray-200 rounded text-emerald-700 font-semibold shadow-2xs transition"
          title="Verify in-text citations against reference ledger"
        >
          {verifying ? <Loader2 size={12} className="animate-spin" /> : <ShieldCheck size={12} />}
          <span>Verify Grounding</span>
        </button>
      </div>

      {/* Notifications */}
      {notification && (
        <div
          className={`p-2 rounded-lg text-xs flex items-center justify-between shadow-2xs ${
            notification.type === 'success'
              ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
              : 'bg-blue-50 text-blue-800 border border-blue-200'
          }`}
        >
          <div className="flex items-center gap-1.5 min-w-0">
            {notification.type === 'success' ? (
              <CheckCircle2 size={14} className="text-emerald-600 shrink-0" />
            ) : (
              <Sparkles size={14} className="text-blue-600 shrink-0" />
            )}
            <span className="truncate">{notification.text}</span>
          </div>
          <button onClick={() => setNotification(null)} className="text-gray-400 hover:text-gray-600 p-0.5">
            <X size={12} />
          </button>
        </div>
      )}

      {error && <p className="text-red-500 text-xs font-medium px-1">{error}</p>}

      {/* Verification Report */}
      {verifyReport && (
        <div
          className={`p-2.5 rounded-lg border text-xs space-y-1.5 ${
            verifyReport.is_grounded
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-amber-50 border-amber-200 text-amber-800'
          }`}
        >
          <div className="flex items-center justify-between font-semibold">
            <span className="flex items-center gap-1">
              {verifyReport.is_grounded ? <ShieldCheck size={13} /> : <AlertTriangle size={13} />}
              Grounding: {verifyReport.score}%
            </span>
            <span>{verifyReport.matched_count} matched</span>
          </div>
          {verifyReport.ungrounded_citations?.length > 0 && (
            <div>
              <p className="text-[11px] font-semibold text-amber-900">
                Missing from reference list: {verifyReport.ungrounded_citations.join(', ')}
              </p>
              <button
                onClick={handleSyncInternal}
                className="mt-1 text-[11px] text-amber-800 underline font-bold hover:text-amber-950 flex items-center gap-1"
              >
                <Plus size={10} /> Add them now to reference list
              </button>
            </div>
          )}
        </div>
      )}

      {/* MODE 1: SEARCH & DISCOVER LITERATURE */}
      {mode === 'find' && (
        <div className="bg-[#FAF8F4] border border-[#E6E2D8] rounded-lg p-3 space-y-2.5 text-xs">
          <p className="font-semibold text-[#1C1B18] text-xs">Search Verifiable Literature (Strict Year Filter)</p>
          <div className="flex gap-1.5">
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') handleFindMore();
              }}
              placeholder="Search keyword, topic, or authors..."
              className="flex-1 min-w-0 border border-[#D8D3C8] bg-white rounded-md px-2.5 py-1.5 text-xs focus:outline-none focus:ring-1 focus:ring-[#7A1F2B]"
            />
            <button
              onClick={() => handleFindMore()}
              disabled={researching}
              className="flex items-center gap-1 bg-[#7A1F2B] hover:bg-[#611722] disabled:opacity-60 text-white text-xs px-3 py-1.5 rounded-md font-medium transition shrink-0"
            >
              {researching ? <Loader2 size={12} className="animate-spin" /> : <Search size={12} />}
              Find
            </button>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[10px] font-medium text-[#6B6860] mb-0.5">Year From (Optional)</label>
              <input
                type="number"
                min="1900"
                max="2030"
                value={yearFrom}
                onChange={(e) => setYearFrom(e.target.value)}
                placeholder="e.g. 2019"
                className="w-full border border-[#D8D3C8] bg-white rounded-md px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-[#7A1F2B]"
              />
            </div>
            <div>
              <label className="block text-[10px] font-medium text-[#6B6860] mb-0.5">Year To (Optional)</label>
              <input
                type="number"
                min="1900"
                max="2030"
                value={yearTo}
                onChange={(e) => setYearTo(e.target.value)}
                placeholder="e.g. 2025"
                className="w-full border border-[#D8D3C8] bg-white rounded-md px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-[#7A1F2B]"
              />
            </div>
          </div>

          <button
            onClick={() => handleFindMore('')}
            disabled={researching}
            className="w-full flex items-center justify-center gap-1.5 py-2 text-xs font-medium text-[#7A1F2B] bg-white hover:bg-[#F3F0EA] border border-[#D8D3C8] rounded-md transition"
          >
            {researching ? <Loader2 size={12} className="animate-spin" /> : <Sparkles size={12} />}
            Fetch Verified Papers for Title {yearFrom || yearTo ? `(${yearFrom || '...'}–${yearTo || '...'})` : ''}
          </button>
        </div>
      )}

      {/* MODE 2: ADD MANUAL STRUCTURED REFERENCE */}
      {mode === 'manual' && (
        <form onSubmit={handleAddCustomReference} className="bg-gray-50 border border-gray-200 rounded-xl p-3 space-y-2 text-xs">
          <div className="flex items-center justify-between pb-1 border-b border-gray-200">
            <span className="font-bold text-gray-800">Add Custom Reference</span>
            <span className="text-[10px] text-gray-500">Auto-Generates APA & Where to Find It</span>
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">Title *</label>
            <input
              type="text"
              required
              value={manualTitle}
              onChange={(e) => setManualTitle(e.target.value)}
              placeholder="e.g. Deep Residual Learning for Image Recognition"
              className="w-full border border-gray-300 bg-white rounded-lg px-2.5 py-1.5 focus:ring-1 focus:ring-indigo-500"
            />
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">Authors</label>
              <input
                type="text"
                value={manualAuthors}
                onChange={(e) => setManualAuthors(e.target.value)}
                placeholder="e.g. He, K., Zhang, X., Ren, S."
                className="w-full border border-gray-300 bg-white rounded-lg px-2 py-1.5 focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">Year</label>
              <input
                type="text"
                value={manualYear}
                onChange={(e) => setManualYear(e.target.value)}
                placeholder="e.g. 2016"
                className="w-full border border-gray-300 bg-white rounded-lg px-2 py-1.5 focus:ring-1 focus:ring-indigo-500"
              />
            </div>
          </div>

          <div>
            <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">Journal / Venue</label>
            <input
              type="text"
              value={manualJournal}
              onChange={(e) => setManualJournal(e.target.value)}
              placeholder="e.g. IEEE Conference on Computer Vision and Pattern Recognition"
              className="w-full border border-gray-300 bg-white rounded-lg px-2.5 py-1.5 focus:ring-1 focus:ring-indigo-500"
            />
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">DOI (Optional)</label>
              <input
                type="text"
                value={manualDoi}
                onChange={(e) => setManualDoi(e.target.value)}
                placeholder="10.1109/CVPR.2016.90"
                className="w-full border border-gray-300 bg-white rounded-lg px-2 py-1.5 focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">Where to Find It / URL</label>
              <input
                type="url"
                value={manualUrl}
                onChange={(e) => setManualUrl(e.target.value)}
                placeholder="https://arxiv.org/abs/1512.03385"
                className="w-full border border-gray-300 bg-white rounded-lg px-2 py-1.5 focus:ring-1 focus:ring-indigo-500"
              />
            </div>
          </div>

          <div className="pt-1 flex gap-2">
            <button
              type="button"
              onClick={() => setMode('list')}
              className="flex-1 py-1.5 rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-100 transition font-medium"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={addingManual}
              className="flex-1 flex items-center justify-center gap-1 bg-indigo-600 hover:bg-indigo-500 text-white py-1.5 rounded-lg font-semibold shadow-xs transition"
            >
              {addingManual ? <Loader2 size={12} className="animate-spin" /> : <Plus size={12} />}
              Save Reference
            </button>
          </div>
        </form>
      )}

      {/* MODE 3: QUICK DOI RESOLVER */}
      {mode === 'doi' && (
        <div className="bg-gray-50 border border-gray-200 rounded-xl p-3 space-y-2 text-xs">
          <p className="font-bold text-gray-800">Resolve Citation by DOI</p>
          <input
            type="text"
            value={quickDoi}
            onChange={(e) => setQuickDoi(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleAddDoi();
            }}
            placeholder="e.g. 10.1038/s41586-020-2649-2"
            className="w-full border border-gray-300 bg-white rounded-lg px-2.5 py-1.5 focus:ring-1 focus:ring-indigo-500"
          />
          <button
            onClick={handleAddDoi}
            disabled={addingDoi}
            className="w-full flex items-center justify-center gap-1 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white py-1.5 rounded-lg font-semibold shadow-xs transition"
          >
            {addingDoi ? <Loader2 size={12} className="animate-spin" /> : <Plus size={12} />}
            Fetch & Add from CrossRef
          </button>
        </div>
      )}

      {/* Search / Filter bar inside existing references */}
      <div className="relative">
        <input
          type="text"
          value={filterQuery}
          onChange={(e) => setFilterQuery(e.target.value)}
          placeholder="Filter saved references..."
          className="w-full border border-gray-200 bg-white rounded-lg pl-8 pr-3 py-1.5 text-xs text-gray-800 focus:outline-none focus:ring-1 focus:ring-indigo-500 shadow-2xs"
        />
        <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400" />
        {filterQuery && (
          <button
            onClick={() => setFilterQuery('')}
            className="absolute right-2.5 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600"
          >
            <X size={12} />
          </button>
        )}
      </div>

      {/* Reference List with "Where to Find It" Links */}
      <div className="flex-1 overflow-y-auto space-y-2.5 pr-1">
        {!loaded && (
          <div className="flex items-center justify-center py-8 text-gray-400 text-xs gap-2">
            <Loader2 size={14} className="animate-spin" />
            <span>Loading references…</span>
          </div>
        )}

        {loaded && filteredReferences.length === 0 && (
          <div className="text-center py-8 text-gray-400 text-xs space-y-2">
            <BookMarked size={28} className="mx-auto text-gray-300" />
            <p className="font-medium text-gray-600">
              {filterQuery ? 'No matching references found' : 'No references in ledger yet'}
            </p>
            <p className="text-[11px] text-gray-400">
              {filterQuery ? 'Try another keyword filter' : 'Click "Search" or "Sync Citations" to populate references'}
            </p>
          </div>
        )}

        {filteredReferences.map((ref, idx) => {
          const { url, sourceLabel } = getWhereToFind(ref);
          const marker = getCitationMarker(ref);
          const isCopied = copiedId === ref.id;

          return (
            <div
              key={ref.id || idx}
              className="bg-white border border-gray-200 hover:border-indigo-300 rounded-xl p-3 text-xs shadow-2xs transition group space-y-2"
            >
              {/* Formatted Citation */}
              <p className="text-gray-800 leading-relaxed font-normal">
                {ref.formatted_apa || ref.raw_text || ref.doi}
              </p>

              {/* "WHERE TO FIND IT" Box */}
              {url && (
                <div className="p-2 rounded-lg bg-slate-50 border border-slate-200/80 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <Globe size={12} className="text-indigo-600 shrink-0" />
                    <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 shrink-0">
                      Where to find:
                    </span>
                    <a
                      href={url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[11px] text-indigo-600 hover:text-indigo-800 underline truncate font-medium flex items-center gap-1"
                      title={url}
                    >
                      <span className="truncate">{url}</span>
                      <ExternalLink size={10} className="shrink-0" />
                    </a>
                  </div>
                  <span className="text-[10px] bg-indigo-100/70 text-indigo-700 px-1.5 py-0.5 rounded font-semibold shrink-0">
                    {sourceLabel}
                  </span>
                </div>
              )}

              {/* Action Toolbar */}
              <div className="flex items-center justify-between pt-1 border-t border-gray-100">
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => handleInsert(ref)}
                    className="flex items-center gap-1 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 font-semibold px-2 py-1 rounded text-[11px] transition"
                    title={`Insert citation ${marker} into active editor`}
                  >
                    <Plus size={11} />
                    <span>Insert {marker}</span>
                  </button>

                  <button
                    onClick={() => handleCopyCitation(ref)}
                    className="p-1 rounded text-gray-400 hover:text-gray-700 hover:bg-gray-100 transition"
                    title="Copy full APA citation"
                  >
                    {isCopied ? <Check size={12} className="text-emerald-600" /> : <Copy size={12} />}
                  </button>
                </div>

                <div className="flex items-center gap-1">
                  <button
                    onClick={() => handleOpenEdit(ref)}
                    className="p-1 rounded text-gray-400 hover:text-indigo-600 hover:bg-gray-100 transition"
                    title="Edit reference metadata"
                  >
                    <Edit2 size={12} />
                  </button>
                  <button
                    onClick={() => handleDelete(ref.id)}
                    className="p-1 rounded text-gray-400 hover:text-red-600 hover:bg-red-50 transition"
                    title="Delete reference"
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* EDIT REFERENCE MODAL */}
      {editingRef && (
        <div className="fixed inset-0 bg-black/40 backdrop-blur-2xs flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 shadow-xl border border-gray-200 space-y-3 text-xs">
            <div className="flex items-center justify-between border-b border-gray-100 pb-2">
              <h3 className="font-bold text-gray-900 text-sm">Edit Reference Details</h3>
              <button onClick={() => setEditingRef(null)} className="text-gray-400 hover:text-gray-600">
                <X size={15} />
              </button>
            </div>

            <div className="space-y-2">
              <div>
                <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">Title</label>
                <input
                  type="text"
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="w-full border border-gray-300 rounded-lg px-2.5 py-1.5 focus:ring-1 focus:ring-indigo-500"
                />
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">Authors</label>
                  <input
                    type="text"
                    value={editAuthors}
                    onChange={(e) => setEditAuthors(e.target.value)}
                    className="w-full border border-gray-300 rounded-lg px-2 py-1.5 focus:ring-1 focus:ring-indigo-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">Year</label>
                  <input
                    type="text"
                    value={editYear}
                    onChange={(e) => setEditYear(e.target.value)}
                    className="w-full border border-gray-300 rounded-lg px-2 py-1.5 focus:ring-1 focus:ring-indigo-500"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">Journal / Venue</label>
                <input
                  type="text"
                  value={editJournal}
                  onChange={(e) => setEditJournal(e.target.value)}
                  className="w-full border border-gray-300 rounded-lg px-2.5 py-1.5 focus:ring-1 focus:ring-indigo-500"
                />
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">DOI</label>
                  <input
                    type="text"
                    value={editDoi}
                    onChange={(e) => setEditDoi(e.target.value)}
                    className="w-full border border-gray-300 rounded-lg px-2 py-1.5 focus:ring-1 focus:ring-indigo-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-gray-700 mb-0.5">Where to Find / URL</label>
                  <input
                    type="url"
                    value={editUrl}
                    onChange={(e) => setEditUrl(e.target.value)}
                    className="w-full border border-gray-300 rounded-lg px-2 py-1.5 focus:ring-1 focus:ring-indigo-500"
                  />
                </div>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-gray-100">
              <button
                type="button"
                onClick={() => setEditingRef(null)}
                className="px-3 py-1.5 rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50 font-medium"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSaveEdit}
                disabled={savingEdit}
                className="flex items-center gap-1 bg-indigo-600 hover:bg-indigo-500 text-white px-3 py-1.5 rounded-lg font-semibold shadow-xs"
              >
                {savingEdit ? <Loader2 size={12} className="animate-spin" /> : <Check size={12} />}
                Update Reference
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
