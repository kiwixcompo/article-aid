import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import {
  BookOpen,
  PlusCircle,
  Settings,
  ChevronRight,
  ChevronLeft,
  Compass,
  FileText,
  SpellCheck,
  Wand2,
  Bookmark,
  GraduationCap,
  X,
} from 'lucide-react';
import { getProjects } from '../api/projects';

export default function Sidebar({ mobileOpen = false, onCloseMobile }) {
  const [projects, setProjects] = useState([]);
  const [collapsed, setCollapsed] = useState(() => {
    return localStorage.getItem('articleaid_app_sidebar_collapsed') === 'true';
  });
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    getProjects()
      .then((res) => setProjects(res.data))
      .catch(() => setProjects([]));
  }, [location]);

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      localStorage.setItem('articleaid_app_sidebar_collapsed', String(next));
      return next;
    });
  };

  const handleNavigate = (path) => {
    onCloseMobile?.();
    navigate(path);
  };

  const activeProjectMatch = location.pathname.match(/\/projects\/(\d+)/);
  const publishProjectId = activeProjectMatch ? activeProjectMatch[1] : projects[0]?.id;
  const publishPath = publishProjectId ? `/projects/${publishProjectId}/publish` : '/projects/new';

  const isPublishPage = location.pathname.endsWith('/publish') || location.pathname === '/publish';

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/40 backdrop-blur-[1px] lg:hidden"
          onClick={() => onCloseMobile?.()}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] bg-[#F3F0EA] text-[#1C1B18] flex flex-col h-full shrink-0 border-r border-[#E6E2D8] shadow-2xl transform transition-all duration-200 lg:static lg:inset-auto lg:z-auto lg:max-w-none lg:shadow-none lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        } ${collapsed ? 'lg:w-16 lg:min-w-[4rem]' : 'lg:w-64 lg:min-w-[16rem]'}`}
      >
        {/* Editorial Wordmark & Collapse Toggle */}
        <div className="flex items-center justify-between px-3.5 py-3.5 border-b border-[#E6E2D8]">
          <div
            onClick={() => handleNavigate('/')}
            className="flex items-center gap-2.5 cursor-pointer overflow-hidden min-w-0"
            title="ArticleAid — Editorial Manuscript Workbench"
          >
            <div className="w-7 h-7 rounded-md bg-[#7A1F2B] text-white flex items-center justify-center shrink-0">
              <BookOpen size={15} />
            </div>
            <span
              className={`font-editorial text-lg font-semibold tracking-tight text-[#1C1B18] truncate ${
                collapsed ? 'lg:hidden' : ''
              }`}
            >
              ArticleAid
            </span>
          </div>

          <button
            type="button"
            onClick={toggleCollapsed}
            className="hidden lg:inline-flex p-1 rounded-md text-[#6B6860] hover:text-[#1C1B18] hover:bg-[#E6E2D8]/70 transition shrink-0"
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <ChevronRight size={15} /> : <ChevronLeft size={15} />}
          </button>

          <button
            type="button"
            onClick={() => onCloseMobile?.()}
            className="lg:hidden p-1.5 rounded-md text-[#6B6860] hover:text-[#1C1B18] hover:bg-[#E6E2D8]/70 transition shrink-0"
            aria-label="Close navigation menu"
          >
            <X size={16} />
          </button>
        </div>

        {/* Primary Workflow & Tools */}
        <div className="p-2.5 space-y-1 border-b border-[#E6E2D8]">
          <button
            type="button"
            onClick={() => handleNavigate('/projects/new')}
            className={`flex items-center gap-2.5 w-full bg-[#7A1F2B] hover:bg-[#611722] text-white transition-colors rounded-md py-2 text-xs font-medium px-3 ${
              collapsed ? 'lg:justify-center lg:px-2' : ''
            }`}
            title="Start a New Manuscript"
          >
            <PlusCircle size={15} className="shrink-0" />
            <span className={collapsed ? 'lg:hidden' : ''}>New Manuscript</span>
          </button>

          <Link
            to="/topics"
            onClick={() => onCloseMobile?.()}
            className={`flex items-center gap-2.5 w-full py-2 rounded-md text-xs font-medium transition-colors px-3 ${
              collapsed ? 'lg:justify-center lg:px-2' : ''
            } ${
              location.pathname === '/topics'
                ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
                : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
            }`}
            title="Saved Research Topics"
          >
            <Bookmark size={15} className="shrink-0 text-[#7A1F2B]" />
            <span className={collapsed ? 'lg:hidden' : ''}>Saved Topics</span>
          </Link>

          <button
            type="button"
            onClick={() => handleNavigate('/journals')}
            className={`flex items-center gap-2.5 w-full transition-colors rounded-md py-2 text-xs font-medium px-3 ${
              location.pathname === '/journals'
                ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
                : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
            } ${collapsed ? 'lg:justify-center lg:px-2' : ''}`}
            title="Target Journal & Acceptance Fit"
          >
            <Compass size={15} className="shrink-0 text-[#7A1F2B]" />
            <span className={collapsed ? 'lg:hidden' : ''}>Journal Finder</span>
          </button>

          <button
            type="button"
            onClick={() => handleNavigate('/thesis')}
            className={`flex items-center gap-2.5 w-full transition-colors rounded-md py-2 text-xs font-medium px-3 ${
              location.pathname === '/thesis'
                ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
                : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
            } ${collapsed ? 'lg:justify-center lg:px-2' : ''}`}
            title="Extract Articles from Thesis"
          >
            <BookOpen size={15} className="shrink-0 text-[#6B6860]" />
            <span className={collapsed ? 'lg:hidden' : ''}>Thesis to Articles</span>
          </button>

          <Link
            to="/humanizer"
            onClick={() => onCloseMobile?.()}
            className={`flex items-center gap-2.5 w-full py-2 rounded-md text-xs font-medium transition-colors px-3 ${
              collapsed ? 'lg:justify-center lg:px-2' : ''
            } ${
              location.pathname === '/humanizer'
                ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
                : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
            }`}
            title="Editorial Prose Humanizer"
          >
            <Wand2 size={15} className="shrink-0 text-[#6B6860]" />
            <span className={collapsed ? 'lg:hidden' : ''}>Prose Humanizer</span>
          </Link>

          <Link
            to="/grammar"
            onClick={() => onCloseMobile?.()}
            className={`flex items-center gap-2.5 w-full py-2 rounded-md text-xs font-medium transition-colors px-3 ${
              collapsed ? 'lg:justify-center lg:px-2' : ''
            } ${
              location.pathname === '/grammar'
                ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
                : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
            }`}
            title="Grammar & Copy-Editing"
          >
            <SpellCheck size={15} className="shrink-0 text-[#6B6860]" />
            <span className={collapsed ? 'lg:hidden' : ''}>Copy-Editing</span>
          </Link>

          <Link
            to={publishPath}
            onClick={() => onCloseMobile?.()}
            className={`flex items-center gap-2.5 w-full py-2 rounded-md text-xs font-medium transition-colors px-3 ${
              collapsed ? 'lg:justify-center lg:px-2' : ''
            } ${
              location.pathname === '/publish'
                ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
                : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
            }`}
            title="Publish to Google Scholar & ResearchGate"
          >
            <GraduationCap size={15} className="shrink-0 text-[#7A1F2B]" />
            <span className={collapsed ? 'lg:hidden' : ''}>Publish</span>
          </Link>
        </div>

        {/* Manuscripts List */}
        <nav className="flex-1 overflow-y-auto p-2.5 space-y-0.5">
          <div className={`flex items-center justify-between px-2 py-1.5 ${collapsed ? 'lg:hidden' : ''}`}>
            <span className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[#6B6860]">
              Manuscripts ({projects.length})
            </span>
          </div>

          {projects.length === 0 && (
            <p className={`text-[#8B867D] text-xs px-2 py-2 ${collapsed ? 'lg:hidden' : ''}`}>
              No manuscripts yet.
            </p>
          )}

          {projects.map((p) => {
            const isActive = location.pathname.includes(`/projects/${p.id}`);
            return (
              <Link
                key={p.id}
                to={`/projects/${p.id}/editor`}
                onClick={() => onCloseMobile?.()}
                className={`flex items-center gap-2 rounded-md text-xs transition-colors group px-2.5 py-2 ${
                  collapsed ? 'lg:justify-center lg:p-2.5' : ''
                } ${
                  isActive
                    ? 'bg-white text-[#1C1B18] font-medium border border-[#E6E2D8]'
                    : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
                }`}
                title={p.title}
              >
                <FileText
                  size={14}
                  className={`shrink-0 ${isActive ? 'text-[#7A1F2B]' : 'text-[#8B867D] group-hover:text-[#1C1B18]'}`}
                />
                <div className={`flex items-center gap-1.5 flex-1 min-w-0 ${collapsed ? 'lg:hidden' : ''}`}>
                  <span className="truncate flex-1 text-left">{p.title}</span>
                  {isActive && (
                    <span
                      onClick={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        handleNavigate(`/projects/${p.id}/studio`);
                      }}
                      className="text-[10px] bg-[#FAF8F4] hover:bg-[#EFECE4] text-[#7A1F2B] border border-[#E6E2D8] px-1.5 py-0.5 rounded transition shrink-0"
                      title="Open Formatting Studio"
                    >
                      Studio
                    </span>
                  )}
                  <ChevronRight
                    size={12}
                    className="text-[#9E998E] group-hover:text-[#1C1B18] shrink-0"
                  />
                </div>
              </Link>
            );
          })}
        </nav>

        {/* Bottom Settings Link */}
        <div className="border-t border-[#E6E2D8] p-2.5">
          <Link
            to="/settings"
            onClick={() => onCloseMobile?.()}
            className={`flex items-center gap-2.5 text-[#6B6860] hover:text-[#1C1B18] hover:bg-[#EAE6DD] py-2 rounded-md text-xs font-medium transition-colors px-3 ${
              collapsed ? 'lg:justify-center lg:px-2' : ''
            }`}
            title="Provider & Engine Settings"
          >
            <Settings size={15} className="shrink-0" />
            <span className={collapsed ? 'lg:hidden' : ''}>Settings</span>
          </Link>
        </div>
      </aside>
    </>
  );
}
