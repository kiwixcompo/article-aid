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
} from 'lucide-react';
import { getProjects } from '../api/projects';

export default function Sidebar() {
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

  return (
    <aside
      className={`bg-[#F3F0EA] text-[#1C1B18] flex flex-col h-full shrink-0 transition-all duration-200 border-r border-[#E6E2D8] ${
        collapsed ? 'w-16 min-w-[4rem]' : 'w-64 min-w-[16rem]'
      }`}
    >
      {/* Editorial Wordmark & Collapse Toggle */}
      <div className="flex items-center justify-between px-3.5 py-3.5 border-b border-[#E6E2D8]">
        <div
          onClick={() => navigate('/')}
          className="flex items-center gap-2.5 cursor-pointer overflow-hidden min-w-0"
          title="ArticleAid — Editorial Manuscript Workbench"
        >
          <div className="w-7 h-7 rounded-md bg-[#7A1F2B] text-white flex items-center justify-center shrink-0">
            <BookOpen size={15} />
          </div>
          {!collapsed && (
            <span className="font-editorial text-lg font-semibold tracking-tight text-[#1C1B18] truncate">
              ArticleAid
            </span>
          )}
        </div>

        <button
          onClick={toggleCollapsed}
          className="p-1 rounded-md text-[#6B6860] hover:text-[#1C1B18] hover:bg-[#E6E2D8]/70 transition shrink-0"
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <ChevronRight size={15} /> : <ChevronLeft size={15} />}
        </button>
      </div>

      {/* Primary Workflow & Tools */}
      <div className="p-2.5 space-y-1 border-b border-[#E6E2D8]">
        <button
          onClick={() => navigate('/projects/new')}
          className={`flex items-center gap-2.5 w-full bg-[#7A1F2B] hover:bg-[#611722] text-white transition-colors rounded-md py-2 text-xs font-medium ${
            collapsed ? 'justify-center px-2' : 'px-3'
          }`}
          title="Start a New Manuscript"
        >
          <PlusCircle size={15} className="shrink-0" />
          {!collapsed && <span>New Manuscript</span>}
        </button>

        <Link
          to="/topics"
          className={`flex items-center gap-2.5 w-full py-2 rounded-md text-xs font-medium transition-colors ${
            collapsed ? 'justify-center px-2' : 'px-3'
          } ${
            location.pathname === '/topics'
              ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
              : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
          }`}
          title="Saved Research Topics"
        >
          <Bookmark size={15} className="shrink-0 text-[#7A1F2B]" />
          {!collapsed && <span>Saved Topics</span>}
        </Link>

        <button
          onClick={() => navigate('/journals')}
          className={`flex items-center gap-2.5 w-full transition-colors rounded-md py-2 text-xs font-medium ${
            location.pathname === '/journals'
              ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
              : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
          } ${collapsed ? 'justify-center px-2' : 'px-3'}`}
          title="Target Journal & Acceptance Fit"
        >
          <Compass size={15} className="shrink-0 text-[#7A1F2B]" />
          {!collapsed && <span>Journal Finder</span>}
        </button>

        <button
          onClick={() => navigate('/thesis')}
          className={`flex items-center gap-2.5 w-full transition-colors rounded-md py-2 text-xs font-medium ${
            location.pathname === '/thesis'
              ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
              : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
          } ${collapsed ? 'justify-center px-2' : 'px-3'}`}
          title="Extract Articles from Thesis"
        >
          <BookOpen size={15} className="shrink-0 text-[#6B6860]" />
          {!collapsed && <span>Thesis to Articles</span>}
        </button>

        <Link
          to="/humanizer"
          className={`flex items-center gap-2.5 w-full py-2 rounded-md text-xs font-medium transition-colors ${
            collapsed ? 'justify-center px-2' : 'px-3'
          } ${
            location.pathname === '/humanizer'
              ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
              : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
          }`}
          title="Editorial Prose Humanizer"
        >
          <Wand2 size={15} className="shrink-0 text-[#6B6860]" />
          {!collapsed && <span>Prose Humanizer</span>}
        </Link>

        <Link
          to="/grammar"
          className={`flex items-center gap-2.5 w-full py-2 rounded-md text-xs font-medium transition-colors ${
            collapsed ? 'justify-center px-2' : 'px-3'
          } ${
            location.pathname === '/grammar'
              ? 'bg-[#E6E2D8] text-[#1C1B18] font-semibold'
              : 'text-[#545149] hover:bg-[#EAE6DD] hover:text-[#1C1B18]'
          }`}
          title="Grammar & Copy-Editing"
        >
          <SpellCheck size={15} className="shrink-0 text-[#6B6860]" />
          {!collapsed && <span>Copy-Editing</span>}
        </Link>
      </div>

      {/* Manuscripts List */}
      <nav className="flex-1 overflow-y-auto p-2.5 space-y-0.5">
        {!collapsed && (
          <div className="flex items-center justify-between px-2 py-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[#6B6860]">
              Manuscripts ({projects.length})
            </span>
          </div>
        )}

        {projects.length === 0 && !collapsed && (
          <p className="text-[#8B867D] text-xs px-2 py-2">No manuscripts yet.</p>
        )}

        {projects.map((p) => {
          const isActive = location.pathname.includes(`/projects/${p.id}`);
          return (
            <Link
              key={p.id}
              to={`/projects/${p.id}/editor`}
              className={`flex items-center gap-2 rounded-md text-xs transition-colors group ${
                collapsed ? 'justify-center p-2.5' : 'px-2.5 py-2'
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
              {!collapsed && (
                <>
                  <span className="truncate flex-1 text-left">{p.title}</span>
                  {isActive && (
                    <span
                      onClick={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        navigate(`/projects/${p.id}/studio`);
                      }}
                      className="text-[10px] bg-[#FAF8F4] hover:bg-[#EFECE4] text-[#7A1F2B] border border-[#E6E2D8] px-1.5 py-0.5 rounded transition shrink-0"
                      title="Open Formatting Studio"
                    >
                      Studio
                    </span>
                  )}
                  <ChevronRight
                    size={12}
                    className="text-[#9E998E] group-hover:text-[#1C1B18]"
                  />
                </>
              )}
            </Link>
          );
        })}
      </nav>

      {/* Bottom Settings Link */}
      <div className="border-t border-[#E6E2D8] p-2.5">
        <Link
          to="/settings"
          className={`flex items-center gap-2.5 text-[#6B6860] hover:text-[#1C1B18] hover:bg-[#EAE6DD] py-2 rounded-md text-xs font-medium transition-colors ${
            collapsed ? 'justify-center px-2' : 'px-3'
          }`}
          title="Provider & Engine Settings"
        >
          <Settings size={15} className="shrink-0" />
          {!collapsed && <span>Settings</span>}
        </Link>
      </div>
    </aside>
  );
}
