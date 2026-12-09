import { useEffect, useState } from 'react';
import {
  Search,
  GitBranch,
  BarChart3,
  ArrowDown,
  Feather,
  BookOpen,
} from 'lucide-react';
import { api } from '../api';

const RELATION_META = {
  refines: {
    label: 'Refines',
    hint: 'Your later post sharpened this earlier belief',
    badgeClass: 'bg-[var(--color-cobalt)]/12 text-[var(--color-cobalt)]',
  },
  contradicts: {
    label: 'Contradicts',
    hint: 'Your later post reversed this earlier belief',
    badgeClass: 'bg-[var(--color-terracotta)]/12 text-[var(--color-terracotta)]',
  },
  supports: {
    label: 'Supports',
    hint: 'Your later post reinforced this earlier belief',
    badgeClass: 'bg-[var(--color-sage)]/15 text-[var(--color-sage)]',
  },
};

export default function StanceMemory({ onOpenInStudio }) {
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [stanceData, setStanceData] = useState({ stances: [], edges: [] });
  const [telemetry, setTelemetry] = useState(null);

  useEffect(() => {
    api.getTelemetry().then(setTelemetry).catch(() => {});
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      api.getStances(query).then(setStanceData).catch(() => {});
    }, 150);
    return () => clearTimeout(timer);
  }, [query]);

  function handleDraftFromEdge(edge) {
    if (!onOpenInStudio) return;
    const topic = edge.source_topic || edge.target_topic || 'AI Systems';
    const earlier = edge.target_summary || edge.target_stance_id;
    const updated = edge.source_summary || edge.source_stance_id;
    const actionVerb =
      edge.relation === 'contradicts' ? 'changed my mind about' : 'sharpened my view on';

    onOpenInStudio({
      title: `How I ${actionVerb} ${topic}`,
      content: [
        `Earlier, I wrote:`,
        `> "${earlier}"`,
        ``,
        `After seeing more real systems in production, my position evolved:`,
        `> "${updated}"`,
        ``,
        `***`,
        ``,
        `## What broke the earlier assumption`,
        ``,
        `[Describe the specific incident, cost, or team bottleneck that forced this update.]`,
        ``,
        `## What I tell leaders to do instead`,
        ``,
        `[Turn the updated stance into one concrete business decision or guardrail.]`,
      ].join('\n'),
    });
  }

  function handleDraftFromStance(st) {
    if (!onOpenInStudio) return;
    onOpenInStudio({
      title: `${st.topic_cluster}: a field note`,
      content: [
        `Core position from my archive (${st.status}):`,
        `> "${st.position_summary}"`,
        ``,
        `***`,
        ``,
        `## Why this still matters right now`,
        ``,
        `[Connect this belief to a concrete example, recent trend, or leadership trade-off without repeating your earlier post.]`,
        ``,
        `## One question for the reader`,
        ``,
        `[End with a grounded business-outcome question.]`,
      ].join('\n'),
    });
  }

  const visibleStances = stanceData.stances.filter((st) =>
    statusFilter === 'all' ? true : st.status === statusFilter
  );

  return (
    <div className="max-w-6xl mx-auto space-y-8">
      <div>
        <p className="text-xs uppercase tracking-[0.18em] text-[var(--color-ink-muted)]">
          Stance Graph & Attribution Observatory
        </p>
        <h1 className="font-[var(--font-serif)] text-4xl text-[var(--color-ink)] mt-1">
          What you believe, how it evolved, and what resonates.
        </h1>
      </div>

      {/* Plain-English Workflow Guide */}
      <section className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-5 space-y-3">
        <div className="flex items-center gap-2 text-xs uppercase tracking-[0.16em] font-semibold text-[var(--color-cobalt)]">
          <BookOpen className="w-3.5 h-3.5" />
          How to use Stance Memory & Evolution Edges
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs leading-relaxed text-[var(--color-ink-muted)]">
          <div className="space-y-1">
            <div className="font-semibold text-[var(--color-ink)]">
              1. Avoid repeating yourself
            </div>
            <p>
              Before drafting on a topic (like governance, RAG, or ROI), search{' '}
              <strong className="text-[var(--color-ink)]">Seeded Stance Memory</strong> below to
              see what you already argued in past essays. When you run{' '}
              <code>meijin compile</code>, Meijin automatically checks this list for you.
            </p>
          </div>
          <div className="space-y-1">
            <div className="font-semibold text-[var(--color-ink)]">
              2. Turn Evolution Edges into high-trust posts
            </div>
            <p>
              Each <strong className="text-[var(--color-ink)]">Evolution Edge</strong> links an
              earlier belief to a newer one that refined or reversed it. Readers love &quot;what I
              used to think vs. what I learned in production&quot; essays. Click{' '}
              <strong className="text-[var(--color-ink)]">Draft Evolution Piece</strong> to start
              one in a click.
            </p>
          </div>
          <div className="space-y-1">
            <div className="font-semibold text-[var(--color-ink)]">
              3. Spin Notes & callbacks from your archive
            </div>
            <p>
              Click <strong className="text-[var(--color-ink)]">Draft From Stance</strong> on any
              active belief to open a fresh Substack Note or article starter in Editorial Studio
              anchored in your own documented point of view.
            </p>
          </div>
        </div>
      </section>

      {/* Attribution Lift Cards */}
      {telemetry && telemetry.total_records > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-xs uppercase tracking-[0.15em] font-semibold text-[var(--color-ink-muted)] flex items-center gap-1.5">
                <BarChart3 className="w-3.5 h-3.5 text-[var(--color-cobalt)]" />
                Lift by Hook Pattern
              </h2>
              <span className="text-xs font-[var(--font-mono)] text-[var(--color-ink-muted)]">
                baseline {telemetry.baseline_signal_score.toFixed(3)}
              </span>
            </div>
            <div className="space-y-2">
              {telemetry.by_hook_pattern.map((row) => (
                <div
                  key={row.group_value}
                  className="flex items-center justify-between text-sm py-1.5 border-b border-[var(--color-border)]/60 last:border-0"
                >
                  <span className="font-medium">{row.group_value}</span>
                  <div className="flex items-center gap-3 font-[var(--font-mono)] text-xs">
                    <span className="text-[var(--color-ink-muted)]">{row.post_count} posts</span>
                    <span
                      className={
                        row.lift_pct >= 0
                          ? 'text-[var(--color-sage)] font-semibold'
                          : 'text-[var(--color-terracotta)]'
                      }
                    >
                      {row.lift_pct >= 0 ? '+' : ''}
                      {row.lift_pct.toFixed(1)}%
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-xs uppercase tracking-[0.15em] font-semibold text-[var(--color-ink-muted)] flex items-center gap-1.5">
                <BarChart3 className="w-3.5 h-3.5 text-[var(--color-terracotta)]" />
                Lift by Content Pillar
              </h2>
              <span className="text-xs font-[var(--font-mono)] text-[var(--color-ink-muted)]">
                n={telemetry.total_records}
              </span>
            </div>
            <div className="space-y-2">
              {telemetry.by_content_pillar.map((row) => (
                <div
                  key={row.group_value}
                  className="flex items-center justify-between text-sm py-1.5 border-b border-[var(--color-border)]/60 last:border-0"
                >
                  <span className="font-medium">{row.group_value}</span>
                  <div className="flex items-center gap-3 font-[var(--font-mono)] text-xs">
                    <span className="text-[var(--color-ink-muted)]">{row.post_count} posts</span>
                    <span
                      className={
                        row.lift_pct >= 0
                          ? 'text-[var(--color-sage)] font-semibold'
                          : 'text-[var(--color-terracotta)]'
                      }
                    >
                      {row.lift_pct >= 0 ? '+' : ''}
                      {row.lift_pct.toFixed(1)}%
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Readable Stance Evolution Edges */}
      {stanceData.edges.length > 0 && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold flex items-center gap-1.5">
              <GitBranch className="w-3.5 h-3.5 text-[var(--color-cobalt)]" />
              Stance Evolution Edges ({stanceData.edges.length})
            </h2>
            <span className="text-xs text-[var(--color-ink-muted)]">
              Places where a newer essay sharpened or updated an earlier position
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {stanceData.edges.map((edge, idx) => {
              const meta = RELATION_META[edge.relation] || RELATION_META.refines;
              return (
                <div
                  key={`${edge.source_stance_id}-${edge.target_stance_id}-${idx}`}
                  className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-2xl p-4 flex flex-col justify-between gap-3"
                >
                  <div className="space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`text-[10px] uppercase tracking-wider font-semibold px-2.5 py-0.5 rounded-full ${meta.badgeClass}`}
                      >
                        {meta.label}
                      </span>
                      <span className="text-[11px] text-[var(--color-ink-muted)]">
                        {meta.hint}
                      </span>
                    </div>

                    {/* Earlier stance (target) */}
                    <div className="rounded-xl bg-[var(--color-parchment)]/65 p-3 space-y-1">
                      <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-[var(--color-ink-muted)]">
                        <span>Earlier stance</span>
                        <span className="font-[var(--font-mono)]">{edge.target_topic}</span>
                      </div>
                      <p className="text-xs text-[var(--color-ink-muted)] leading-relaxed">
                        {edge.target_summary || edge.target_stance_id}
                      </p>
                    </div>

                    <div className="flex justify-center">
                      <ArrowDown className="w-3.5 h-3.5 text-[var(--color-cobalt)]" />
                    </div>

                    {/* Updated stance (source) */}
                    <div className="rounded-xl bg-[var(--color-cobalt)]/6 border border-[var(--color-cobalt)]/20 p-3 space-y-1">
                      <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-[var(--color-cobalt)] font-semibold">
                        <span>Updated stance</span>
                        <span className="font-[var(--font-mono)] font-normal">
                          {edge.source_topic}
                        </span>
                      </div>
                      <p className="text-xs text-[var(--color-ink)] leading-relaxed">
                        {edge.source_summary || edge.source_stance_id}
                      </p>
                    </div>
                  </div>

                  {onOpenInStudio && (
                    <div className="pt-1 flex justify-end">
                      <button
                        type="button"
                        onClick={() => handleDraftFromEdge(edge)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[var(--color-ink)] text-[var(--color-paper)] text-xs font-medium cursor-pointer"
                      >
                        <Feather className="w-3.5 h-3.5" />
                        Draft Evolution Piece
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Searchable Stance Memory */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold">
              Seeded Stance Memory ({visibleStances.length})
            </h2>
            <div className="inline-flex rounded-full bg-[var(--color-paper)] border border-[var(--color-border)] p-0.5 text-[11px]">
              {['all', 'active', 'evolved'].map((status) => (
                <button
                  key={status}
                  type="button"
                  onClick={() => setStatusFilter(status)}
                  className={`px-2.5 py-0.5 rounded-full capitalize cursor-pointer transition ${
                    statusFilter === status
                      ? 'bg-[var(--color-ink)] text-[var(--color-paper)]'
                      : 'text-[var(--color-ink-muted)] hover:text-[var(--color-ink)]'
                  }`}
                >
                  {status}
                </button>
              ))}
            </div>
          </div>
          <div className="relative w-full sm:w-72">
            <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-[var(--color-ink-muted)]" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search beliefs (e.g. governance, ROI)..."
              className="w-full bg-[var(--color-paper)] border border-[var(--color-border)] rounded-full pl-8 pr-3.5 py-1.5 text-xs focus:outline-none focus:border-[var(--color-cobalt)]"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {visibleStances.map((st) => (
            <div
              key={st.id}
              className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-xl p-4 flex flex-col justify-between gap-3"
            >
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-[var(--font-mono)] text-[var(--color-cobalt)]">
                    {st.topic_cluster}
                  </span>
                  <span
                    className={`text-[10px] uppercase tracking-wider px-2 py-0.5 rounded-full ${
                      st.status === 'active'
                        ? 'bg-[var(--color-sage)]/15 text-[var(--color-sage)]'
                        : 'bg-[var(--color-gold)]/20 text-[var(--color-ink)]'
                    }`}
                  >
                    {st.status}
                  </span>
                </div>
                <p className="text-sm text-[var(--color-ink)] leading-relaxed">
                  {st.position_summary}
                </p>
              </div>
              {onOpenInStudio && (
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={() => handleDraftFromStance(st)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-[var(--color-border)] hover:border-[var(--color-cobalt)]/50 text-[11px] font-medium text-[var(--color-ink)] cursor-pointer"
                  >
                    <Feather className="w-3 h-3 text-[var(--color-cobalt)]" />
                    Draft From Stance
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
