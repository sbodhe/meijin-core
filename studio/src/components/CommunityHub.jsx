import { useEffect, useState } from 'react';
import {
  Users,
  Calendar,
  ExternalLink,
  Plus,
  Trash2,
  Sparkles,
  Copy,
  Check,
  CheckCircle2,
  HeartHandshake,
  MessageCircle,
  X,
  Loader2,
} from 'lucide-react';
import { api } from '../api';

const DAYS = [
  'Thursday',
  'Monday',
  'Tuesday',
  'Wednesday',
  'Friday',
  'Saturday',
  'Sunday',
  'Weekly',
  'Anytime',
];

const TIER_STYLES = {
  high: 'bg-[var(--color-sage)]/15 text-[var(--color-sage)]',
  medium: 'bg-[var(--color-cobalt)]/12 text-[var(--color-cobalt)]',
  emerging: 'bg-[var(--color-gold)]/20 text-[var(--color-ink)]',
};

const REL_STATUS_STYLES = {
  warming: 'bg-[var(--color-gold)]/20 text-[var(--color-ink)]',
  peer: 'bg-[var(--color-cobalt)]/12 text-[var(--color-cobalt)]',
  collaborator: 'bg-[var(--color-sage)]/15 text-[var(--color-sage)]',
  recommended: 'bg-[var(--color-terracotta)]/12 text-[var(--color-terracotta)]',
};

function formatDate(iso) {
  if (!iso) return 'Not yet';
  return iso.slice(0, 10);
}

export default function CommunityHub() {
  const [hub, setHub] = useState({
    today_weekday: '',
    author_bio: '',
    communities: [],
    relationships: [],
    logs: [],
  });
  const [authorBio, setAuthorBio] = useState('');
  const [savingBio, setSavingBio] = useState(false);
  const [drafts, setDrafts] = useState([]);
  const [inspirationPicks, setInspirationPicks] = useState([]);
  const [inspirationFocus, setInspirationFocus] = useState('auto');
  const [selectedInspirationIdx, setSelectedInspirationIdx] = useState(0);
  const [includeInspiration, setIncludeInspiration] = useState(true);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  // Add Community form
  const [showAddComm, setShowAddComm] = useState(false);
  const [commForm, setCommForm] = useState({
    name: '',
    platform: 'Substack Chat',
    url: '',
    ritual_name: '',
    cadence_day: 'Thursday',
    traffic_tier: 'high',
    inspiration_focus: 'auto',
    notes: '',
  });

  // Add Relationship form
  const [showAddRel, setShowAddRel] = useState(false);
  const [relForm, setRelForm] = useState({
    name: '',
    publication: '',
    url: '',
    topics: '',
    status: 'warming',
    notes: '',
  });

  // Share Blurb Composer Drawer
  const [blurbTarget, setBlurbTarget] = useState(null);
  const [selectedDraft, setSelectedDraft] = useState('');
  const [postUrl, setPostUrl] = useState('');
  const [angleHint, setAngleHint] = useState('');
  const [blurbText, setBlurbText] = useState('');
  const [blurbBusy, setBlurbBusy] = useState(false);
  const [copiedBlurb, setCopiedBlurb] = useState(false);

  // Quick Engagement Modal for Relationships
  const [engageTarget, setEngageTarget] = useState(null);
  const [engageKind, setEngageKind] = useState('commented');
  const [engageSummary, setEngageSummary] = useState('');

  async function refresh() {
    const [data, draftList] = await Promise.all([api.getCommunities(), api.listDrafts()]);
    setHub(data);
    setAuthorBio(data.author_bio || '');
    setDrafts(draftList);
    if (!selectedDraft && draftList[0]) {
      setSelectedDraft(draftList[0].filename);
    }
  }

  async function handleSaveBio(e) {
    e.preventDefault();
    setSavingBio(true);
    try {
      await api.saveAuthorBio(authorBio);
      flash('Saved reusable bio blurb for all future community posts.');
    } finally {
      setSavingBio(false);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  function flash(msg) {
    setNotice(msg);
    setTimeout(() => setNotice(''), 3000);
  }

  async function handleAddCommunity(e) {
    e.preventDefault();
    if (!commForm.name.trim()) return;
    await api.createCommunity(commForm);
    setCommForm({
      name: '',
      platform: 'Substack Chat',
      url: '',
      ritual_name: '',
      cadence_day: 'Thursday',
      traffic_tier: 'high',
      inspiration_focus: 'auto',
      notes: '',
    });
    setShowAddComm(false);
    flash('Added community to your networking radar.');
    await refresh();
  }

  async function handleDeleteCommunity(id) {
    await api.deleteCommunity(id);
    await refresh();
  }

  async function openBlurbDrawer(community) {
    setBlurbTarget(community);
    setBlurbText('');
    setAngleHint('');
    setError('');
    const targetDraft = selectedDraft || drafts[0]?.filename || '';
    if (targetDraft) {
      setSelectedDraft(targetDraft);
      setBlurbBusy(true);
      try {
        const pickRes = await api
          .getInspirationPicks({ focus: 'auto', communityId: community.id })
          .catch(() => ({ focus: 'all', picks: [] }));
        const picks = pickRes.picks || [];
        setInspirationFocus(pickRes.focus || 'all');
        setInspirationPicks(picks);
        setSelectedInspirationIdx(0);
        const chosenInspiration = includeInspiration ? picks[0] || null : null;
        const res = await api.draftCommunityBlurb({
          community_id: community.id,
          draft_filename: targetDraft,
          post_url: postUrl,
          angle_hint: '',
          author_bio: authorBio,
          include_inspiration: includeInspiration,
          inspiration_focus: pickRes.focus || 'all',
          inspiration: chosenInspiration,
          mode: 'deterministic',
        });
        setBlurbText(res.blurb_text);
      } catch (err) {
        setError(err.message);
      } finally {
        setBlurbBusy(false);
      }
    }
  }

  async function handleChangeInspirationFocus(nextFocus) {
    if (!blurbTarget) return;
    setInspirationFocus(nextFocus);
    setBlurbBusy(true);
    setError('');
    try {
      const pickRes = await api
        .getInspirationPicks({ focus: nextFocus, communityId: blurbTarget.id })
        .catch(() => ({ focus: nextFocus, picks: [] }));
      const picks = pickRes.picks || [];
      setInspirationPicks(picks);
      setSelectedInspirationIdx(0);
      const chosenInspiration = includeInspiration ? picks[0] || null : null;
      const res = await api.draftCommunityBlurb({
        community_id: blurbTarget.id,
        draft_filename: selectedDraft,
        post_url: postUrl,
        angle_hint: angleHint,
        author_bio: authorBio,
        include_inspiration: includeInspiration,
        inspiration_focus: nextFocus,
        inspiration: chosenInspiration,
        mode: 'deterministic',
      });
      setBlurbText(res.blurb_text);
    } catch (err) {
      setError(err.message || 'Could not refresh inspiration picks.');
    } finally {
      setBlurbBusy(false);
    }
  }

  async function generateBlurb(mode, overrideInspirationIdx = null, overrideInclude = null) {
    if (!blurbTarget || !selectedDraft) return;
    setBlurbBusy(true);
    setError('');
    const useInsp = overrideInclude !== null ? overrideInclude : includeInspiration;
    const inspIdx =
      overrideInspirationIdx !== null ? overrideInspirationIdx : selectedInspirationIdx;
    const chosenInspiration = useInsp ? inspirationPicks[inspIdx] || null : null;
    try {
      const res = await api.draftCommunityBlurb({
        community_id: blurbTarget.id,
        draft_filename: selectedDraft,
        post_url: postUrl,
        angle_hint: angleHint,
        author_bio: authorBio,
        include_inspiration: useInsp,
        inspiration_focus: inspirationFocus,
        inspiration: chosenInspiration,
        mode,
      });
      setBlurbText(res.blurb_text);
    } catch (err) {
      setError(err.message || 'Could not draft blurb.');
    } finally {
      setBlurbBusy(false);
    }
  }

  async function handleCopyBlurb() {
    if (!blurbText) return;
    await navigator.clipboard.writeText(blurbText);
    setCopiedBlurb(true);
    setTimeout(() => setCopiedBlurb(false), 2000);
  }

  async function handleLogShare(community, customTitle = null) {
    const draftMeta = drafts.find((d) => d.filename === selectedDraft);
    const postTitle = customTitle || draftMeta?.title || 'Latest Substack Post';
    await api.logCommunityShare(community.id, {
      post_title: postTitle,
      note: community.ritual_name || '',
    });
    setBlurbTarget(null);
    flash(`Logged share in ${community.name}.`);
    await refresh();
  }

  async function handleAddRelationship(e) {
    e.preventDefault();
    if (!relForm.name.trim()) return;
    await api.createRelationship(relForm);
    setRelForm({
      name: '',
      publication: '',
      url: '',
      topics: '',
      status: 'warming',
      notes: '',
    });
    setShowAddRel(false);
    flash('Added peer writer to your relationship tracker.');
    await refresh();
  }

  async function handleDeleteRelationship(id) {
    await api.deleteRelationship(id);
    await refresh();
  }

  async function handleLogEngagement(e) {
    e.preventDefault();
    if (!engageTarget || !engageSummary.trim()) return;
    await api.engageRelationship(engageTarget.id, {
      kind: engageKind,
      summary: engageSummary.trim(),
    });
    setEngageTarget(null);
    setEngageSummary('');
    flash(`Logged ${engageKind} with ${engageTarget.name}.`);
    await refresh();
  }

  const dueToday = hub.communities.filter(
    (c) => c.cadence_day?.toLowerCase() === hub.today_weekday?.toLowerCase()
  );

  return (
    <div className="max-w-7xl mx-auto space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-[0.18em] text-[var(--color-ink-muted)]">
            Community Networking & Relationship Hub
          </p>
          <h1 className="font-[var(--font-serif)] text-4xl text-[var(--color-ink)] mt-1">
            Invest in peers, show up on ritual days, share with generosity.
          </h1>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowAddComm((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-[var(--color-ink)] text-[var(--color-paper)] text-xs font-medium cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            Add Community
          </button>
          <button
            type="button"
            onClick={() => setShowAddRel((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-[var(--color-paper)] border border-[var(--color-border)] text-xs font-medium cursor-pointer"
          >
            <HeartHandshake className="w-3.5 h-3.5 text-[var(--color-cobalt)]" />
            Add Peer Writer
          </button>
        </div>
      </div>

      {notice && (
        <div className="px-4 py-2.5 rounded-xl bg-[var(--color-sage)]/12 border border-[var(--color-sage)]/30 text-sm text-[var(--color-sage)]">
          {notice}
        </div>
      )}

      {/* Today's Ritual Callout */}
      {dueToday.length > 0 && (
        <div className="bg-[var(--color-gold)]/15 border border-[var(--color-gold)]/45 rounded-2xl p-4 flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-0.5">
            <div className="text-xs uppercase tracking-[0.16em] font-semibold text-[var(--color-ink)] flex items-center gap-1.5">
              <Calendar className="w-3.5 h-3.5 text-[var(--color-terracotta)]" />
              Happening Today ({hub.today_weekday})
            </div>
            <p className="text-sm text-[var(--color-ink)]">
              {dueToday.map((c) => `${c.ritual_name || c.name} (${c.name})`).join(' · ')} — share
              your latest essay and comment on 2–3 peers in the thread.
            </p>
          </div>
          <button
            type="button"
            onClick={() => openBlurbDrawer(dueToday[0])}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[var(--color-cobalt)] text-white text-xs font-medium cursor-pointer"
          >
            <Sparkles className="w-3.5 h-3.5" />
            Draft Today&apos;s Share Blurb
          </button>
        </div>
      )}

      {/* Add Community Form */}
      {showAddComm && (
        <form
          onSubmit={handleAddCommunity}
          className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-5 space-y-3"
        >
          <div className="flex items-center justify-between">
            <h2 className="font-[var(--font-serif)] text-2xl">Add Community or Share Ritual</h2>
            <button
              type="button"
              onClick={() => setShowAddComm(false)}
              className="text-xs text-[var(--color-ink-muted)] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <input
              type="text"
              required
              value={commForm.name}
              onChange={(e) => setCommForm({ ...commForm, name: e.target.value })}
              placeholder="Community name (e.g. Women in AI Slack)"
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
            <input
              type="text"
              value={commForm.ritual_name}
              onChange={(e) => setCommForm({ ...commForm, ritual_name: e.target.value })}
              placeholder="Share ritual (e.g. Rise Together Thursday)"
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
            <input
              type="url"
              value={commForm.url}
              onChange={(e) => setCommForm({ ...commForm, url: e.target.value })}
              placeholder="https://... (chat or community link)"
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
            <input
              type="text"
              value={commForm.platform}
              onChange={(e) => setCommForm({ ...commForm, platform: e.target.value })}
              placeholder="Platform (Substack Chat, Slack, LinkedIn)"
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
            <select
              value={commForm.cadence_day}
              onChange={(e) => setCommForm({ ...commForm, cadence_day: e.target.value })}
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            >
              {DAYS.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <select
              value={commForm.traffic_tier}
              onChange={(e) => setCommForm({ ...commForm, traffic_tier: e.target.value })}
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            >
              <option value="high">High traffic / traction</option>
              <option value="medium">Medium traction</option>
              <option value="emerging">Emerging / testing</option>
            </select>
            <select
              value={commForm.inspiration_focus}
              onChange={(e) => setCommForm({ ...commForm, inspiration_focus: e.target.value })}
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm md:col-span-3"
            >
              <option value="auto">Inspiration feed scope: Auto-match community audience</option>
              <option value="applied_ai">Inspiration feed scope: Applied AI, Engineering &amp; Product</option>
              <option value="women_in_tech">Inspiration feed scope: Women in Tech / AI</option>
              <option value="all">Inspiration feed scope: All subscribed RSS feeds</option>
            </select>
          </div>
          <textarea
            rows={2}
            value={commForm.notes}
            onChange={(e) => setCommForm({ ...commForm, notes: e.target.value })}
            placeholder="Relationship notes (etiquette, what resonates here, how you give back)..."
            className="w-full bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
          />
          <div className="flex justify-end">
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-[var(--color-ink)] text-[var(--color-paper)] text-xs font-medium cursor-pointer"
            >
              Save Community
            </button>
          </div>
        </form>
      )}

      {/* Share Blurb Composer Drawer (Human-in-the-loop copy-paste only) */}
      {blurbTarget && (
        <div className="bg-[var(--color-paper)] border-2 border-[var(--color-cobalt)] rounded-2xl p-5 space-y-4 shadow-sm">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="text-[11px] uppercase tracking-wider text-[var(--color-cobalt)] font-semibold">
                Manual Share Helper (Never Auto-Posts)
              </div>
              <h2 className="font-[var(--font-serif)] text-2xl mt-0.5">
                Share Blurb for {blurbTarget.name}
                {blurbTarget.ritual_name ? ` — ${blurbTarget.ritual_name}` : ''}
              </h2>
            </div>
            <button
              type="button"
              onClick={() => setBlurbTarget(null)}
              className="p-1 text-[var(--color-ink-muted)] hover:text-[var(--color-ink)] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs text-[var(--color-ink-muted)] mb-1">
                Draft to Share
              </label>
              <select
                value={selectedDraft}
                onChange={(e) => setSelectedDraft(e.target.value)}
                className="w-full bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-3 py-2 text-xs"
              >
                {drafts.map((d) => (
                  <option key={d.filename} value={d.filename}>
                    {d.title}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-[var(--color-ink-muted)] mb-1">
                Published Substack URL (optional)
              </label>
              <input
                type="url"
                value={postUrl}
                onChange={(e) => setPostUrl(e.target.value)}
                placeholder="https://yourpublication.substack.com/p/..."
                className="w-full bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs text-[var(--color-ink-muted)] mb-1">
                Community Angle Hint (optional)
              </label>
              <input
                type="text"
                value={angleHint}
                onChange={(e) => setAngleHint(e.target.value)}
                placeholder="e.g. highlight leadership visibility for women in tech"
                className="w-full bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-3 py-2 text-xs"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="text-xs text-[var(--color-ink-muted)]">
                  Auto-Picked Inspiration Piece
                </label>
                <div className="flex items-center gap-2">
                  <select
                    value={inspirationFocus}
                    onChange={(e) => handleChangeInspirationFocus(e.target.value)}
                    className="bg-[var(--color-parchment)] border border-[var(--color-border)] rounded px-2 py-0.5 text-[11px]"
                    title="Choose which RSS feed pool to pull inspiration from for this community"
                  >
                    <option value="applied_ai">Applied AI &amp; Product</option>
                    <option value="women_in_tech">Women in Tech / AI</option>
                    <option value="all">All Feeds</option>
                  </select>
                  <label className="inline-flex items-center gap-1 text-[11px] text-[var(--color-ink-muted)] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeInspiration}
                      onChange={(e) => {
                        const next = e.target.checked;
                        setIncludeInspiration(next);
                        generateBlurb('deterministic', selectedInspirationIdx, next);
                      }}
                    />
                    Include
                  </label>
                </div>
              </div>
              <select
                disabled={!includeInspiration || inspirationPicks.length === 0}
                value={selectedInspirationIdx}
                onChange={(e) => {
                  const nextIdx = Number(e.target.value);
                  setSelectedInspirationIdx(nextIdx);
                  generateBlurb('deterministic', nextIdx, includeInspiration);
                }}
                className="w-full bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-3 py-2 text-xs disabled:opacity-50"
              >
                {inspirationPicks.length === 0 ? (
                  <option value={0}>No inspiration feeds loaded yet</option>
                ) : (
                  inspirationPicks.map((item, idx) => (
                    <option key={`${item.url}-${idx}`} value={idx}>
                      {item.title}
                      {item.author ? ` — ${item.author}` : ''} ({item.publication})
                    </option>
                  ))
                )}
              </select>
            </div>
            <div>
              <label className="block text-xs text-[var(--color-ink-muted)] mb-1">
                Your Saved Bio Blurb (included automatically)
              </label>
              <input
                type="text"
                value={authorBio}
                onChange={(e) => setAuthorBio(e.target.value)}
                onBlur={() => api.saveAuthorBio(authorBio).catch(() => {})}
                placeholder="One-sentence intro about you and your publication..."
                className="w-full bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-3 py-2 text-xs"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={blurbBusy}
              onClick={() => generateBlurb('deterministic')}
              className="px-3 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-parchment)]/60 text-xs font-medium cursor-pointer"
            >
              Instant 3-Part Assembly (0 LLM)
            </button>
            <button
              type="button"
              disabled={blurbBusy}
              onClick={() => generateBlurb('llm')}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[var(--color-cobalt)] text-white text-xs font-medium cursor-pointer disabled:opacity-60"
            >
              {blurbBusy ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Sparkles className="w-3.5 h-3.5" />
              )}
              Weave Smoothly with AI (Voice-Checked)
            </button>
          </div>

          {error && (
            <div className="text-xs text-[var(--color-terracotta)] bg-[var(--color-terracotta)]/10 px-3 py-2 rounded-lg">
              {error}
            </div>
          )}

          <textarea
            rows={5}
            value={blurbText}
            onChange={(e) => setBlurbText(e.target.value)}
            placeholder="Your copy-paste blurb will appear here..."
            className="w-full bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-xl p-3 text-sm leading-relaxed"
          />

          <div className="flex flex-wrap items-center justify-between gap-2">
            {blurbTarget.url ? (
              <a
                href={blurbTarget.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-xs font-medium text-[var(--color-cobalt)] hover:underline"
              >
                Open {blurbTarget.name}
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
            ) : (
              <span />
            )}
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleCopyBlurb}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-paper)] text-xs font-medium cursor-pointer"
              >
                {copiedBlurb ? (
                  <Check className="w-3.5 h-3.5 text-[var(--color-sage)]" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
                {copiedBlurb ? 'Copied Blurb' : 'Copy Blurb'}
              </button>
              <button
                type="button"
                onClick={() => handleLogShare(blurbTarget)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-[var(--color-sage)] text-white text-xs font-medium cursor-pointer"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                Mark Shared Today
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Reusable Bio Blurb Bar */}
      <form
        onSubmit={handleSaveBio}
        className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-4 flex flex-wrap items-center gap-3"
      >
        <div className="text-xs uppercase tracking-[0.14em] font-semibold text-[var(--color-ink-muted)] shrink-0">
          My Reusable Bio
        </div>
        <input
          type="text"
          value={authorBio}
          onChange={(e) => setAuthorBio(e.target.value)}
          placeholder="Short 1-sentence intro automatically included in every community share post..."
          className="flex-1 min-w-[260px] bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-1.5 text-xs"
        />
        <button
          type="submit"
          disabled={savingBio}
          className="px-3 py-1.5 rounded-lg bg-[var(--color-ink)] text-[var(--color-paper)] text-xs font-medium cursor-pointer disabled:opacity-50"
        >
          {savingBio ? 'Saving...' : 'Save Bio'}
        </button>
      </form>

      {/* Communities Grid */}
      <section className="space-y-3">
        <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold flex items-center gap-1.5">
          <Users className="w-3.5 h-3.5 text-[var(--color-cobalt)]" />
          Communities & Share Rituals ({hub.communities.length})
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {hub.communities.map((comm) => {
            const isToday =
              comm.cadence_day?.toLowerCase() === hub.today_weekday?.toLowerCase();
            return (
              <div
                key={comm.id}
                className={`bg-[var(--color-paper)] border rounded-2xl p-4 flex flex-col justify-between gap-3 ${
                  isToday ? 'border-[var(--color-gold)] ring-1 ring-[var(--color-gold)]/40' : 'border-[var(--color-border)]'
                }`}
              >
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-[11px] font-[var(--font-mono)] text-[var(--color-ink-muted)]">
                        {comm.platform}
                      </div>
                      <h3 className="font-[var(--font-serif)] text-2xl leading-tight">
                        {comm.name}
                      </h3>
                    </div>
                    <div className="flex items-center gap-1">
                      <span
                        className={`text-[10px] uppercase tracking-wider px-2 py-0.5 rounded-full font-semibold ${
                          TIER_STYLES[comm.traffic_tier] || TIER_STYLES.medium
                        }`}
                      >
                        {comm.traffic_tier}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleDeleteCommunity(comm.id)}
                        className="p-1 text-[var(--color-ink-muted)] hover:text-[var(--color-terracotta)] cursor-pointer"
                        title="Remove community"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-medium ${
                        isToday
                          ? 'bg-[var(--color-gold)]/25 text-[var(--color-ink)]'
                          : 'bg-[var(--color-parchment)] text-[var(--color-ink-muted)]'
                      }`}
                    >
                      <Calendar className="w-3 h-3" />
                      {comm.cadence_day}
                      {comm.ritual_name ? ` · ${comm.ritual_name}` : ''}
                    </span>
                  </div>

                  {comm.notes && (
                    <p className="text-xs text-[var(--color-ink-muted)] leading-relaxed">
                      {comm.notes}
                    </p>
                  )}

                  <div className="text-[11px] text-[var(--color-ink-muted)] pt-1 border-t border-[var(--color-border)]/60">
                    Last shared: <span className="font-[var(--font-mono)]">{formatDate(comm.last_shared_at)}</span>
                    {comm.last_shared_post && (
                      <div className="truncate text-[var(--color-ink)] mt-0.5">
                        &ldquo;{comm.last_shared_post}&rdquo;
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--color-border)]/60">
                  <button
                    type="button"
                    onClick={() => openBlurbDrawer(comm)}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[var(--color-cobalt)] text-white text-xs font-medium cursor-pointer"
                  >
                    <Sparkles className="w-3 h-3" />
                    Draft Share
                  </button>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleLogShare(comm)}
                      className="text-xs text-[var(--color-sage)] font-medium hover:underline cursor-pointer"
                    >
                      Log Share
                    </button>
                    {comm.url && (
                      <a
                        href={comm.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-0.5 text-xs text-[var(--color-ink-muted)] hover:text-[var(--color-ink)]"
                      >
                        Open
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Add Peer Writer Form */}
      {showAddRel && (
        <form
          onSubmit={handleAddRelationship}
          className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-5 space-y-3"
        >
          <div className="flex items-center justify-between">
            <h2 className="font-[var(--font-serif)] text-2xl">Add Peer Writer / Relationship</h2>
            <button
              type="button"
              onClick={() => setShowAddRel(false)}
              className="text-xs text-[var(--color-ink-muted)] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <input
              type="text"
              required
              value={relForm.name}
              onChange={(e) => setRelForm({ ...relForm, name: e.target.value })}
              placeholder="Writer / leader name"
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
            <input
              type="text"
              value={relForm.publication}
              onChange={(e) => setRelForm({ ...relForm, publication: e.target.value })}
              placeholder="Publication (e.g. She Writes AI)"
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
            <input
              type="url"
              value={relForm.url}
              onChange={(e) => setRelForm({ ...relForm, url: e.target.value })}
              placeholder="https://... (Substack or LinkedIn)"
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
            <input
              type="text"
              value={relForm.topics}
              onChange={(e) => setRelForm({ ...relForm, topics: e.target.value })}
              placeholder="Shared topics (e.g. applied AI, evals, product)"
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
            <select
              value={relForm.status}
              onChange={(e) => setRelForm({ ...relForm, status: e.target.value })}
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            >
              <option value="warming">Warming up (comment & read)</option>
              <option value="peer">Active peer (mutual engagement)</option>
              <option value="recommended">Recommended on Substack</option>
              <option value="collaborator">Collaborator / guest post</option>
            </select>
            <input
              type="text"
              value={relForm.notes}
              onChange={(e) => setRelForm({ ...relForm, notes: e.target.value })}
              placeholder="How you met / next thoughtful touchpoint"
              className="bg-[var(--color-parchment)]/50 border border-[var(--color-border)] rounded-lg px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-[var(--color-ink)] text-[var(--color-paper)] text-xs font-medium cursor-pointer"
            >
              Save Peer Writer
            </button>
          </div>
        </form>
      )}

      {/* Quick Engagement Form */}
      {engageTarget && (
        <form
          onSubmit={handleLogEngagement}
          className="bg-[var(--color-paper)] border border-[var(--color-cobalt)] rounded-2xl p-4 space-y-3"
        >
          <div className="flex items-center justify-between text-sm font-medium">
            <span>Log relationship touchpoint with {engageTarget.name}</span>
            <button
              type="button"
              onClick={() => setEngageTarget(null)}
              className="cursor-pointer text-[var(--color-ink-muted)]"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            <select
              value={engageKind}
              onChange={(e) => setEngageKind(e.target.value)}
              className="bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-3 py-1.5 text-xs"
            >
              <option value="commented">Commented on their post</option>
              <option value="shoutout">Shouted them out / linked essay</option>
              <option value="recommended">Recommended on Substack</option>
              <option value="collaborated">Collaborated / chatted</option>
            </select>
            <input
              type="text"
              required
              autoFocus
              value={engageSummary}
              onChange={(e) => setEngageSummary(e.target.value)}
              placeholder="e.g. Commented on their Rise Together Thursday essay about evals"
              className="flex-1 min-w-[220px] bg-[var(--color-parchment)]/60 border border-[var(--color-border)] rounded-lg px-3 py-1.5 text-xs"
            />
            <button
              type="submit"
              className="px-3.5 py-1.5 rounded-lg bg-[var(--color-cobalt)] text-white text-xs font-medium cursor-pointer"
            >
              Log Touchpoint
            </button>
          </div>
        </form>
      )}

      {/* Bottom Split: Peer Writers + Activity Log */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <section className="lg:col-span-7 space-y-3">
          <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold flex items-center gap-1.5">
            <HeartHandshake className="w-3.5 h-3.5 text-[var(--color-terracotta)]" />
            Peer Writers & Relationships ({hub.relationships.length})
          </h2>
          {hub.relationships.length === 0 ? (
            <div className="bg-[var(--color-paper)] border border-dashed border-[var(--color-border)] rounded-2xl p-6 text-xs text-[var(--color-ink-muted)] leading-relaxed">
              Track 5–10 peer writers from <strong>Code Like A Girl</strong>,{' '}
              <strong>She Writes AI</strong>, and applied AI Substacks whose work you genuinely
              admire. Click <strong>Add Peer Writer</strong> above to start building deliberate
              reciprocity (commenting, shouting out, and cross-recommending).
            </div>
          ) : (
            <div className="space-y-2.5">
              {hub.relationships.map((rel) => (
                <div
                  key={rel.id}
                  className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-xl p-4 flex flex-wrap items-start justify-between gap-3"
                >
                  <div className="space-y-1 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-sm text-[var(--color-ink)]">
                        {rel.name}
                      </span>
                      {rel.publication && (
                        <span className="text-xs text-[var(--color-ink-muted)]">
                          · {rel.publication}
                        </span>
                      )}
                      <span
                        className={`text-[10px] uppercase tracking-wider px-2 py-0.5 rounded-full ${
                          REL_STATUS_STYLES[rel.status] || REL_STATUS_STYLES.warming
                        }`}
                      >
                        {rel.status}
                      </span>
                    </div>
                    {rel.topics && (
                      <div className="text-[11px] font-[var(--font-mono)] text-[var(--color-cobalt)]">
                        {rel.topics}
                      </div>
                    )}
                    {rel.notes && (
                      <p className="text-xs text-[var(--color-ink-muted)]">{rel.notes}</p>
                    )}
                    <div className="text-[11px] text-[var(--color-ink-muted)]">
                      Last engaged: <span className="font-[var(--font-mono)]">{formatDate(rel.last_engaged_at)}</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setEngageTarget(rel)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-[var(--color-cobalt)]/40 text-[var(--color-cobalt)] text-xs font-medium cursor-pointer"
                    >
                      <MessageCircle className="w-3 h-3" />
                      Log Touchpoint
                    </button>
                    {rel.url && (
                      <a
                        href={rel.url}
                        target="_blank"
                        rel="noreferrer"
                        className="p-1 text-[var(--color-ink-muted)] hover:text-[var(--color-ink)]"
                      >
                        <ExternalLink className="w-3.5 h-3.5" />
                      </a>
                    )}
                    <button
                      type="button"
                      onClick={() => handleDeleteRelationship(rel.id)}
                      className="p-1 text-[var(--color-ink-muted)] hover:text-[var(--color-terracotta)] cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="lg:col-span-5 space-y-3">
          <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold">
            Recent Give & Share Log ({hub.logs.length})
          </h2>
          <div className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-4 space-y-2.5">
            {hub.logs.length === 0 ? (
              <p className="text-xs text-[var(--color-ink-muted)] leading-relaxed">
                Your shares and peer comments will appear here so you can balance giving to other
                writers with sharing your own essays.
              </p>
            ) : (
              hub.logs.map((log) => (
                <div
                  key={log.id}
                  className="text-xs py-2 border-b border-[var(--color-border)]/60 last:border-0 space-y-0.5"
                >
                  <div className="flex items-center justify-between">
                    <span className="uppercase tracking-wider text-[10px] font-semibold text-[var(--color-cobalt)]">
                      {log.kind.replace('_', ' ')}
                    </span>
                    <span className="font-[var(--font-mono)] text-[10px] text-[var(--color-ink-muted)]">
                      {formatDate(log.created_at)}
                    </span>
                  </div>
                  <div className="text-[var(--color-ink)]">{log.summary}</div>
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
