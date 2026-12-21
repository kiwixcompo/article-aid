import React, { useState, useEffect } from 'react';
import { Outlet, Link, useLocation, useNavigate } from 'react-router-dom';
import { Menu, BookOpen, PlusCircle } from 'lucide-react';
import Sidebar from './Sidebar';

export default function Layout() {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    setMobileNavOpen(false);
  }, [location.pathname]);

  return (
    <div className="flex flex-col lg:flex-row h-[100dvh] bg-[#FAF8F4] text-[#1C1B18] overflow-hidden">
      {/* Mobile Top App Bar */}
      <header className="lg:hidden flex items-center justify-between gap-3 px-3.5 py-2.5 bg-[#F3F0EA] border-b border-[#E6E2D8] shrink-0 z-30">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            onClick={() => setMobileNavOpen(true)}
            className="p-2 -ml-1 rounded-lg border border-[#D8D3C8] bg-white text-[#1C1B18] hover:bg-[#EAE6DD] transition shrink-0"
            aria-label="Open navigation menu"
          >
            <Menu size={18} />
          </button>
          <Link
            to="/"
            className="flex items-center gap-2 min-w-0"
            title="ArticleAid — Editorial Manuscript Workbench"
          >
            <div className="w-7 h-7 rounded-md bg-[#7A1F2B] text-white flex items-center justify-center shrink-0">
              <BookOpen size={15} />
            </div>
            <span className="font-editorial text-lg font-semibold tracking-tight text-[#1C1B18] truncate">
              ArticleAid
            </span>
          </Link>
        </div>

        <button
          type="button"
          onClick={() => navigate('/projects/new')}
          className="inline-flex items-center gap-1.5 bg-[#7A1F2B] hover:bg-[#611722] text-white rounded-md px-3 py-1.5 text-xs font-medium transition shrink-0 whitespace-nowrap"
        >
          <PlusCircle size={14} />
          <span>New Article</span>
        </button>
      </header>

      <Sidebar
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />

      <main className="flex-1 min-w-0 min-h-0 overflow-y-auto bg-[#FAF8F4]">
        <Outlet />
      </main>
    </div>
  );
}
