import React from 'react';
import { Outlet } from 'react-router-dom';
import Sidebar from './Sidebar';

export default function Layout() {
  return (
    <div className="flex h-screen bg-[#FAF8F4] text-[#1C1B18] overflow-hidden">
      <Sidebar />
      <main className="flex-1 overflow-y-auto bg-[#FAF8F4]">
        <Outlet />
      </main>
    </div>
  );
}
