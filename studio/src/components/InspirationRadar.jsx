import { useEffect, useState } from 'react';
import {
  Rss,
  Plus,
  Trash2,
  RefreshCw,
  Scissors,
  ExternalLink,
  Sparkles,
  ArrowUpRight,
} from 'lucide-react';
import { api } from '../api';

const PRESET_FEEDS = [
  { title: 'Code Like A Girl', url: 'https://codelikeagirl.substack.com/feed' },
  { title: 'She Writes AI', url: 'https://shewritesai.substack.com/feed' },
  { title: 'One Useful Thing', url: 'https://www.oneusefulthing.org/feed' },
  { title: 'Hamel Husain', url: 'https://hamel.dev/index.xml' },
  { title: 'Latent Space', url: 'https://www.latent.space/feed' },
  { title: 'Ahead of AI', url: 'https://magazine.sebastianraschka.com/feed' },
];

const KANBAN_STAGES = [
  { id: 'inbox', label: 'Inbox / Raw' },
  { id: 'spark', label: 'Harvested Sparks' },
  { id: 'ready', label: 'Ready to Draft' },
  { id: 'drafted', label: 'Drafted' },
];

export default function InspirationRadar({ onOpenInStudio }) {
  const [feeds, setFeeds] = useState([]);
  const [articles, setArticles] = useState([]);
  const [feedErrors, setFeedErrors] = useState([]);
  const [ideas, setIdeas] = useState([]);
  const [feedTitle, setFeedTitle] = useState('');
  const [feedUrl, setFeedUrl] = useState('');
  const [loadingFeeds, setLoadingFeeds] = useState(false);
  const [harvestTarget, setHarvestTarget] = useState(null);
  const [quoteText, setQuoteText] = useState('');
  const [angleNote, setAngleNote] = useState('');
  const [notice, setNotice] = useState('');

  async function loadAll(fetchRemote = false) {
    const [fList, iList] = await Promise.all([api.listFeeds(), api.listIdeas()]);
    setFeeds(fList);
    setIdeas(iList);
    if (fetchRemote && fList.length > 0) {
      setLoadingFeeds(true);
      try {
        const res = await api.fetchFeedArticles();
        setArticles(res.articles || []);
        setFeedErrors(res.errors || []);
      } finally {
        setLoadingFeeds(false);
      }
    }
  }

  useEffect(() => {
    loadAll(true);
  }, []);

  async function handleAddFeed(e) {
    e.preventDefault();
    if (!feedUrl.trim()) return;
    const title = feedTitle.trim() || new URL(feedUrl.trim()).hostname.replace(/^www\./, '');
    await api.addFeed({ title, url: feedUrl.trim() });
    setFeedTitle('');
    setFeedUrl('');
    await loadAll(true);
  }

  async function handlePreset(preset) {
    await api.addFeed(preset);
    await loadAll(true);
  }

  async function handleDeleteFeed(id) {
    await api.deleteFeed(id);
    await loadAll(true);
  }

  function openHarvester(article) {
    setHarvestTarget(article);
    setQuoteText(article.excerpt || article.title);
    setAngleNote('');
  }

  async function handleSaveHarvest(e) {
    e.preventDefault();
    if (!harvestTarget || !quoteText.trim()) return;
    await api.harvestArticle({
      title: harvestTarget.title,
      quote: quoteText.trim(),
      source_url: harvestTarget.link,
      angle_note: angleNote.trim(),
      tags: [harvestTarget.feed_title.toLowerCase().replace(/\s+/g, '-')],
    });
    setHarvestTarget(null);
    setNotice('Clipped to Article Bank (Harvested Sparks).');
    setTimeout(() => setNotice(''), 2500);
    await loadAll(false);
  }

  async function moveStage(idea, nextStatus) {
    await api.updateIdea(idea.id, { status: nextStatus });
    await loadAll(false);
  }

  return (
    <div className="max-w-7xl mx-auto space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-[0.18em] text-[var(--color-ink-muted)]">
            Inspiration Radar & Article Bank
          </p>
          <h1 className="font-[var(--font-serif)] text-4xl text-[var(--color-ink)] mt-1">
            Read widely, spot stance overlaps, harvest ideas.
          </h1>
        </div>
        <button
          type="button"
          onClick={() => loadAll(true)}
          disabled={loadingFeeds}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-[var(--color-paper)] border border-[var(--color-border)] text-xs font-medium cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loadingFeeds ? 'animate-spin' : ''}`} />
          {loadingFeeds ? 'Refreshing RSS...' : 'Refresh Feeds'}
        </button>
      </div>

      {notice && (
        <div className="px-4 py-2 rounded-lg bg-[var(--color-sage)]/12 border border-[var(--color-sage)]/30 text-sm text-[var(--color-sage)]">
          {notice}
        </div>
      )}

      {/* Feed Subscription Bar */}
      <div className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-4 space-y-3">
        <form onSubmit={handleAddFeed} className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
          <input
            type="text"
            value={feedTitle}
            onChange={(e) => setFeedTitle(e.target.value)}
            placeholder="Feed name (optional)"
            className="md:col-span-3 bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
          />
          <input
            type="url"
            value={feedUrl}
            onChange={(e) => setFeedUrl(e.target.value)}
            placeholder="https://publication.substack.com/feed"
            className="md:col-span-7 bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            required
          />
          <button
            type="submit"
            className="md:col-span-2 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-[var(--color-ink)] text-[var(--color-paper)] text-xs font-medium cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            Add RSS Feed
          </button>
        </form>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-[var(--color-ink-muted)]">Quick-add:</span>
          {PRESET_FEEDS.map((preset) => (
            <button
              key={preset.url}
              type="button"
              onClick={() => handlePreset(preset)}
              className="px-2.5 py-1 rounded-full bg-[var(--color-parchment)] border border-[var(--color-border)] hover:border-[var(--color-cobalt)] text-xs cursor-pointer"
            >
              + {preset.title}
            </button>
          ))}
        </div>

        {feeds.length > 0 && (
          <div className="flex flex-wrap gap-2 pt-2 border-t border-[var(--color-border)]/60">
            {feeds.map((f) => (
              <span
                key={f.id}
                className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full bg-[var(--color-cobalt)]/10 text-[var(--color-cobalt)]"
              >
                <Rss className="w-3 h-3" />
                {f.title}
                <button
                  type="button"
                  onClick={() => handleDeleteFeed(f.id)}
                  className="hover:text-[var(--color-terracotta)] cursor-pointer"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Harvest Modal Drawer */}
      {harvestTarget && (
        <form
          onSubmit={handleSaveHarvest}
          className="bg-[var(--color-paper)] border-2 border-[var(--color-cobalt)] rounded-2xl p-5 space-y-3 shadow-sm"
        >
          <div className="flex items-center justify-between">
            <h3 className="font-[var(--font-serif)] text-2xl">
              Harvest Quote from "{harvestTarget.title}"
            </h3>
            <button
              type="button"
              onClick={() => setHarvestTarget(null)}
              className="text-xs text-[var(--color-ink-muted)] hover:underline cursor-pointer"
            >
              Cancel
            </button>
          </div>
          <div>
            <label className="block text-xs text-[var(--color-ink-muted)] mb-1">
              Highlight / Verbatim Passage
            </label>
            <textarea
              rows={3}
              value={quoteText}
              onChange={(e) => setQuoteText(e.target.value)}
              className="w-full bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-xl p-3 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs text-[var(--color-ink-muted)] mb-1">
              Your Take / Contrarian Angle (optional)
            </label>
            <input
              type="text"
              value={angleNote}
              onChange={(e) => setAngleNote(e.target.value)}
              placeholder="Where do you agree, push back, or have a real trenches story?"
              className="w-full bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[var(--color-cobalt)] text-white text-xs font-medium cursor-pointer"
            >
              <Scissors className="w-3.5 h-3.5" />
              Save to Article Bank
            </button>
          </div>
        </form>
      )}

      {/* Incoming Articles with Stance Overlap */}
      <section className="space-y-3">
        <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold">
          Live Reading Stream ({articles.length})
        </h2>
        {feedErrors.length > 0 && (
          <div className="text-xs text-[var(--color-terracotta)]">
            Could not fetch: {feedErrors.map((e) => `${e.feed} (${e.error})`).join('; ')}
          </div>
        )}
        {articles.length === 0 ? (
          <div className="bg-[var(--color-paper)] border border-dashed border-[var(--color-border)] rounded-2xl p-6 text-sm text-[var(--color-ink-muted)]">
            Add an RSS feed above (or click a quick-add button) to populate your Inspiration Radar.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {articles.map((art, idx) => (
              <div
                key={`${art.link}-${idx}`}
                className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-4 flex flex-col justify-between gap-3"
              >
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-[11px] text-[var(--color-ink-muted)]">
                    <span className="font-semibold text-[var(--color-cobalt)]">
                      {art.feed_title}
                    </span>
                    <span>{art.published_at?.slice(0, 10)}</span>
                  </div>
                  <h3 className="font-[var(--font-serif)] text-xl leading-snug">{art.title}</h3>
                  <p className="text-xs text-[var(--color-ink-muted)] leading-relaxed line-clamp-4">
                    {art.excerpt}
                  </p>
                  {art.matched_stances?.length > 0 && (
                    <div className="p-2.5 rounded-xl bg-[var(--color-parchment)]/80 border border-[var(--color-gold)]/40 space-y-1">
                      <div className="text-[10px] uppercase tracking-wider font-semibold text-[var(--color-gold)] flex items-center gap-1">
                        <Sparkles className="w-3 h-3" />
                        Stance Overlap in Memory
                      </div>
                      {art.matched_stances.map((st) => (
                        <div key={st.id} className="text-[11px] text-[var(--color-ink)]">
                          <span className="font-[var(--font-mono)] text-[var(--color-cobalt)]">
                            [{st.topic_cluster}]
                          </span>{' '}
                          {st.position_summary}
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="flex items-center justify-between pt-2 border-t border-[var(--color-border)]/70">
                  <button
                    type="button"
                    onClick={() => openHarvester(art)}
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--color-cobalt)] hover:underline cursor-pointer"
                  >
                    <Scissors className="w-3.5 h-3.5" />
                    Harvest Idea
                  </button>
                  {art.link && (
                    <a
                      href={art.link}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-xs text-[var(--color-ink-muted)] hover:text-[var(--color-ink)]"
                    >
                      Read
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Kanban Article Bank */}
      <section className="space-y-3">
        <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold">
          Article Bank Pipeline ({ideas.length})
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3.5">
          {KANBAN_STAGES.map((stage) => {
            const colItems = ideas.filter(
              (item) => (item.status || 'inbox') === stage.id,
            );
            return (
              <div
                key={stage.id}
                className="bg-[var(--color-parchment-deep)]/55 border border-[var(--color-border)] rounded-2xl p-3 space-y-2.5 min-h-[220px]"
              >
                <div className="flex items-center justify-between px-1">
                  <span className="text-xs font-semibold text-[var(--color-ink)]">
                    {stage.label}
                  </span>
                  <span className="text-[11px] font-[var(--font-mono)] text-[var(--color-ink-muted)]">
                    {colItems.length}
                  </span>
                </div>
                {colItems.map((idea) => (
                  <div
                    key={idea.id}
                    className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-xl p-3 space-y-2"
                  >
                    <div className="font-medium text-xs leading-snug text-[var(--color-ink)]">
                      {idea.title}
                    </div>
                    <p className="text-[11px] text-[var(--color-ink-muted)] line-clamp-3">
                      {idea.content}
                    </p>
                    <div className="flex items-center justify-between pt-1.5 border-t border-[var(--color-border)]/60 gap-1">
                      <select
                        value={idea.status || 'inbox'}
                        onChange={(e) => moveStage(idea, e.target.value)}
                        className="text-[10px] bg-[var(--color-parchment)] border border-[var(--color-border)] rounded px-1.5 py-0.5"
                      >
                        {KANBAN_STAGES.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.label}
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={() => onOpenInStudio(idea)}
                        className="inline-flex items-center gap-0.5 text-[11px] font-medium text-[var(--color-cobalt)] hover:underline cursor-pointer"
                      >
                        Draft
                        <ArrowUpRight className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
