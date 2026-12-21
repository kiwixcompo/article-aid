import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Plus, Trash2, FileText, Calendar, Loader2, BookOpen, Compass } from 'lucide-react';
import { getProjects, deleteProject } from '../api/projects';

export default function Dashboard() {
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [deleting, setDeleting] = useState(null);
  const navigate = useNavigate();

  const load = () => {
    setLoading(true);
    getProjects()
      .then((res) => setProjects(res.data))
      .catch(() => setProjects([]))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  const handleDelete = async (e, id) => {
    e.preventDefault();
    e.stopPropagation();
    if (!window.confirm('Delete this manuscript? This cannot be undone.')) return;
    setDeleting(id);
    try {
      await deleteProject(id);
      setProjects((prev) => prev.filter((p) => p.id !== id));
    } catch {
      alert('Failed to delete project.');
    } finally {
      setDeleting(null);
    }
  };

  return (
    <div className="p-4 sm:p-8 md:p-10 max-w-5xl mx-auto space-y-6 sm:space-y-8">
      {/* Editorial Desk Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-6 border-b border-[#E6E2D8]">
        <div>
          <p className="text-[11px] uppercase tracking-[0.14em] text-[#6B6860] font-semibold">
            Editorial Manuscript Desk
          </p>
          <h1 className="text-2xl sm:text-3xl font-editorial font-semibold text-[#1C1B18] mt-1 tracking-tight">
            Manuscripts &amp; Working Papers
          </h1>
          <p className="text-xs sm:text-sm text-[#6B6860] mt-1">
            Workflow: Discover Topic → Target Journal &amp; Headings → Collect Verified References → Compose
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            onClick={() => navigate('/thesis')}
            className="flex items-center gap-1.5 border border-[#D8D3C8] bg-white hover:bg-[#F3F0EA] text-[#1C1B18] rounded-md px-3.5 py-2 text-xs font-medium transition-colors"
          >
            <BookOpen size={14} className="text-[#6B6860]" />
            From Thesis
          </button>
          <button
            onClick={() => navigate('/projects/new')}
            className="flex items-center gap-1.5 bg-[#7A1F2B] hover:bg-[#611722] text-white rounded-md px-4 py-2 text-xs font-medium transition-colors"
          >
            <Plus size={14} />
            New Manuscript
          </button>
        </div>
      </div>

      {/* Loading */}
      {loading && (
        <div className="flex justify-center py-20">
          <Loader2 size={24} className="animate-spin text-[#7A1F2B]" />
        </div>
      )}

      {/* Empty state */}
      {!loading && projects.length === 0 && (
        <div className="paper-sheet rounded-lg text-center py-16 px-6 space-y-3">
          <FileText size={32} className="text-[#9E998E] mx-auto" />
          <p className="font-editorial text-xl text-[#1C1B18]">Your desk is clear</p>
          <p className="text-xs text-[#6B6860] max-w-md mx-auto">
            Start by defining a research topic, choosing your target journal and headings, and collecting verified references before composing.
          </p>
          <div className="pt-2 flex flex-wrap justify-center gap-3">
            <button
              onClick={() => navigate('/projects/new')}
              className="inline-flex items-center gap-1.5 bg-[#7A1F2B] hover:bg-[#611722] text-white rounded-md px-4 py-2 text-xs font-medium transition-colors"
            >
              <Plus size={14} />
              Start New Manuscript
            </button>
            <button
              onClick={() => navigate('/journals')}
              className="inline-flex items-center gap-1.5 border border-[#D8D3C8] bg-white hover:bg-[#F3F0EA] text-[#1C1B18] rounded-md px-4 py-2 text-xs font-medium transition-colors"
            >
              <Compass size={14} />
              Browse Journals
            </button>
          </div>
        </div>
      )}

      {/* Manuscript Ledger */}
      {!loading && projects.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {projects.map((project) => (
            <Link
              key={project.id}
              to={`/projects/${project.id}/editor`}
              className="group paper-sheet rounded-lg p-5 hover:border-[#7A1F2B]/50 transition-all relative flex flex-col justify-between"
            >
              <div>
                <div className="flex items-start justify-between gap-2 mb-2.5">
                  <span className="text-[11px] font-medium uppercase tracking-wider text-[#7A1F2B]">
                    {project.journal_name || 'Unassigned Journal'}
                  </span>
                  <button
                    onClick={(e) => handleDelete(e, project.id)}
                    disabled={deleting === project.id}
                    className="opacity-70 sm:opacity-0 sm:group-hover:opacity-100 text-[#9E998E] hover:text-[#7A1F2B] transition-all p-1 shrink-0"
                    title="Delete manuscript"
                  >
                    {deleting === project.id ? (
                      <Loader2 size={14} className="animate-spin" />
                    ) : (
                      <Trash2 size={14} />
                    )}
                  </button>
                </div>

                <h2 className="font-editorial font-semibold text-[#1C1B18] text-lg leading-snug line-clamp-2 group-hover:text-[#7A1F2B] transition-colors">
                  {project.title}
                </h2>
              </div>

              <div className="flex items-center justify-between pt-4 mt-4 border-t border-[#EFECE4] text-[11px] text-[#6B6860]">
                <span className="flex items-center gap-1.5">
                  <Calendar size={11} />
                  Updated{' '}
                  {project.updated_at
                    ? new Date(project.updated_at).toLocaleDateString()
                    : new Date(project.created_at).toLocaleDateString()}
                </span>
                <span className="font-medium text-[#1C1B18] group-hover:translate-x-0.5 transition-transform">
                  Open Workspace →
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
