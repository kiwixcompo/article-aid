import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import Layout from './components/Layout';
import ErrorBoundary from './components/ErrorBoundary';
import Dashboard from './pages/Dashboard';
import NewProject from './pages/NewProject';
import Editor from './pages/Editor';
import FormattingStudio from './pages/FormattingStudio';
import Humanizer from './pages/Humanizer';
import GrammarChecker from './pages/GrammarChecker';
import ProviderSettings from './pages/ProviderSettings';
import ThesisExtractor from './pages/ThesisExtractor';
import JournalFinder from './pages/JournalFinder';
import SavedTopics from './pages/SavedTopics';
import Publish from './pages/Publish';

export default function App() {
  return (
    <ErrorBoundary title="ArticleAid Application Error">
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<Dashboard />} />
            <Route path="/projects/new" element={<NewProject />} />
            <Route path="/topics" element={<SavedTopics />} />
            <Route path="/thesis" element={<ThesisExtractor />} />
            <Route path="/journals" element={<JournalFinder />} />
            <Route path="/projects/:id/editor" element={<Editor />} />
            <Route path="/projects/:id/studio" element={<FormattingStudio />} />
            <Route path="/humanizer" element={<Humanizer />} />
            <Route path="/grammar" element={<GrammarChecker />} />
            <Route path="/settings" element={<ProviderSettings />} />
            <Route path="/projects/:id/publish" element={<Publish />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </ErrorBoundary>
  );
}
