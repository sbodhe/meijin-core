import { useEffect, useState } from 'react';
import { Search, GitBranch, BarChart3 } from 'lucide-react';
import { api } from '../api';

export default function StanceMemory() {
  const [query, setQuery] = useState('');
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

      {/* Evolution Edges */}
      {stanceData.edges.length > 0 && (
        <section className="space-y-2.5">
          <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold flex items-center gap-1.5">
            <GitBranch className="w-3.5 h-3.5 text-[var(--color-cobalt)]" />
            Stance Evolution Edges ({stanceData.edges.length})
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {stanceData.edges.map((edge, idx) => (
              <div
                key={`${edge.source_stance_id}-${edge.target_stance_id}-${idx}`}
                className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-xl p-3.5 text-xs space-y-1"
              >
                <span className="uppercase tracking-wider font-semibold text-[var(--color-cobalt)]">
                  {edge.relation}
                </span>
                <div className="font-[var(--font-mono)] text-[var(--color-ink-muted)]">
                  {edge.source_stance_id} -&gt; {edge.target_stance_id}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Searchable Stance Memory */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xs uppercase tracking-[0.16em] text-[var(--color-ink-muted)] font-semibold">
            Seeded Stance Memory ({stanceData.stances.length})
          </h2>
          <div className="relative w-full sm:w-72">
            <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-[var(--color-ink-muted)]" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search stances via FTS5..."
              className="w-full bg-[var(--color-paper)] border border-[var(--color-border)] rounded-full pl-8 pr-3.5 py-1.5 text-xs focus:outline-none focus:border-[var(--color-cobalt)]"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {stanceData.stances.map((st) => (
            <div
              key={st.id}
              className="bg-[var(--color-paper)] border border-[var(--color-border)] rounded-xl p-4 space-y-1.5"
            >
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
          ))}
        </div>
      </section>
    </div>
  );
}
