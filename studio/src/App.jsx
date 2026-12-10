import { useEffect, useState } from 'react';
import { Inbox, Feather, Image as ImageIcon, Compass, Rss, Users } from 'lucide-react';
import { api } from './api';
import CaptureInbox from './components/CaptureInbox';
import EditorialStudio from './components/EditorialStudio';
import CoverStudio from './components/CoverStudio';
import StanceMemory from './components/StanceMemory';
import InspirationRadar from './components/InspirationRadar';
import CommunityHub from './components/CommunityHub';

const TABS = [
  { id: 'inbox', label: 'Capture Inbox', icon: Inbox },
  { id: 'radar', label: 'Inspiration & Bank', icon: Rss },
  { id: 'studio', label: 'Editorial Studio', icon: Feather },
  { id: 'covers', label: 'Cover Studio', icon: ImageIcon },
  { id: 'community', label: 'Community', icon: Users },
  { id: 'memory', label: 'Stances & Stats', icon: Compass },
];

export default function App() {
  const [activeTab, setActiveTab] = useState('studio');
  const [overview, setOverview] = useState(null);
  const [seedDraft, setSeedDraft] = useState(null);
  const [openDraftRequest, setOpenDraftRequest] = useState(null);

  function refreshOverview() {
    api.overview().then(setOverview).catch(() => {});
  }

  useEffect(() => {
    refreshOverview();
  }, [activeTab]);

  function handleOpenIdeaInStudio(idea) {
    setSeedDraft(idea);
    setActiveTab('studio');
  }

  function handleOpenDraftInStudio(filename, options = {}) {
    setOpenDraftRequest({ filename, preview: Boolean(options.preview), ts: Date.now() });
    setActiveTab('studio');
  }

  return (
    <div className="min-h-screen bg-[var(--color-parchment)] text-[var(--color-ink)]">
      <header className="sticky top-0 z-20 border-b border-[var(--color-border)] bg-[var(--color-parchment)]/90 backdrop-blur">
        <div className="max-w-7xl mx-auto px-5 py-3.5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-baseline gap-3">
            <span className="font-[var(--font-serif)] text-2xl tracking-tight text-[var(--color-ink)]">
              Meijin Studio
            </span>
            <span className="text-[11px] uppercase tracking-[0.18em] text-[var(--color-ink-muted)]">
              Local Editorial OS
            </span>
          </div>

          <nav className="flex items-center gap-1 bg-[var(--color-paper)] border border-[var(--color-border)] rounded-full p-1">
            {TABS.map((tab) => {
              const Icon = tab.icon;
              const active = tab.id === activeTab;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-medium transition cursor-pointer ${
                    active
                      ? 'bg-[var(--color-ink)] text-[var(--color-paper)]'
                      : 'text-[var(--color-ink-muted)] hover:text-[var(--color-ink)]'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {tab.label}
                </button>
              );
            })}
          </nav>

          {overview && (
            <div className="hidden xl:flex items-center gap-3 text-[11px] font-[var(--font-mono)] text-[var(--color-ink-muted)]">
              <span>{overview.active_stances} active stances</span>
              <span>/</span>
              <span>{overview.drafts_count} drafts</span>
              <span>/</span>
              <span>{overview.telemetry_count} posts tracked</span>
            </div>
          )}
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-5 py-7">
        {activeTab === 'inbox' && <CaptureInbox onOpenInStudio={handleOpenIdeaInStudio} />}
        {activeTab === 'radar' && <InspirationRadar onOpenInStudio={handleOpenIdeaInStudio} />}
        {activeTab === 'studio' && (
          <EditorialStudio
            seedDraft={seedDraft}
            onClearSeed={() => setSeedDraft(null)}
            openDraftRequest={openDraftRequest}
            onClearOpenDraft={() => setOpenDraftRequest(null)}
            onPublished={refreshOverview}
          />
        )}
        {activeTab === 'covers' && (
          <CoverStudio onOpenDraftInStudio={handleOpenDraftInStudio} />
        )}
        {activeTab === 'community' && <CommunityHub />}
        {activeTab === 'memory' && <StanceMemory onOpenInStudio={handleOpenIdeaInStudio} />}
      </main>
    </div>
  );
}
