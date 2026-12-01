import { useCallback, useMemo, useRef } from "react";
import { useData } from "./data/load";
import { RowsClient } from "./data/rows";
import { HF_DATASET_URL, REPO_URL, SOURCE_DATASET_URL, repoFile, type PosthocCaveats, type Stats } from "./data/types";
import { int } from "./lib/format";
import { useFadeIn } from "./lib/hooks";
import { applySlice } from "./state/slice";
import { parseHash, useHash, type SliceState } from "./state/url";
import { Coverage } from "./views/Coverage";
import { Filters } from "./views/Filters";
import { Frame } from "./views/Frame";
import { Grid } from "./views/Grid";
import { Health } from "./views/Health";
import { Quality } from "./views/Quality";
import { Replication } from "./views/Replication";
import { Hero } from "./views/Hero";

export function App(): JSX.Element {
  const data = useData();
  const hash = useHash();
  const state: SliceState = useMemo(() => parseHash(hash), [hash]);
  const gridRef = useRef<HTMLDivElement>(null);

  const scrollToGrid = useCallback(() => {
    gridRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  if (data.status === "loading") {
    return (
      <main className="page">
        <p className="grid-empty">Loading the measurement…</p>
      </main>
    );
  }
  if (data.status === "error") {
    return (
      <main className="page">
        <p className="grid-empty">
          The measurement data did not load ({data.message}). Reload the page, or read the numbers directly in{" "}
          <a className="footer-link" href={repoFile("MEASUREMENT_CARD.json")}>
            MEASUREMENT_CARD.json
          </a>
          .
        </p>
      </main>
    );
  }

  const { stats, frames, posthoc } = data;
  return <Loaded stats={stats} frames={frames} posthoc={posthoc} state={state} gridRef={gridRef} scrollToGrid={scrollToGrid} />;
}

type LoadedProps = {
  stats: Stats;
  posthoc: PosthocCaveats | null;
  frames: import("./data/types").Frame[];
  state: SliceState;
  gridRef: React.RefObject<HTMLDivElement>;
  scrollToGrid: () => void;
};

function Loaded({ stats, frames, posthoc, state, gridRef, scrollToGrid }: LoadedProps): JSX.Element {
  const rows = useMemo(
    () => new RowsClient(stats.rows_api.dataset, stats.rows_api.config, stats.rows_api.split),
    [stats.rows_api.dataset, stats.rows_api.config, stats.rows_api.split],
  );
  const shown = useMemo(() => applySlice(frames, state), [frames, state]);
  useFadeIn(true);
  const selected = state.f ? (frames.find((f) => f.id === state.f) ?? null) : null;

  return (
    <>
      <a className="skip" href="#filters">
        Skip to the filters
      </a>
      <main className="page">
        <header className="masthead">
          <h1 className="wordmark">vernier</h1>
          <p className="masthead-meta">
            <a className="footer-link" href={SOURCE_DATASET_URL}>
              {stats.generated_from.dataset}
            </a>{" "}
            · {int(30000)} frames · judge {stats.generated_from.judge} {stats.generated_from.prompt_variant}
          </p>
        </header>


        <Hero stats={stats} frames={frames} posthoc={posthoc} state={state} onReason={scrollToGrid} />

        <Filters stats={stats} state={state} shown={shown.length} total={frames.length} />

        <div ref={gridRef} className="bleed">
          <Grid frames={shown} stats={stats} state={state} />
        </div>

        {selected ? (
          <div className="bleed">
            <Frame frame={selected} stats={stats} state={state} rows={rows} />
          </div>
        ) : null}

        <Replication stats={stats} />
        <Quality stats={stats} frames={frames} state={state} onFilter={scrollToGrid} />
        <Coverage stats={stats} posthoc={posthoc} state={state} />
        <Health stats={stats} />

        <footer className="footer">
          <p>
            Statistics PPI++, Gwet AC1, bootstrap ·{" "}
            <a className="footer-link" href={repoFile("src/vernier/estimation/ppi.py")}>
              estimation
            </a>{" "}
            · Judge {stats.generated_from.judge_rev} on Modal vLLM ·{" "}
            <a className="footer-link" href={repoFile("docs/ETHICS.md")}>
              {int(stats.thumbnails?.n ?? 0)} frames shipped, the rest fetched live
            </a>{" "}
            · Method pre-registered,{" "}
            <a className="footer-link" href={repoFile("docs/DECISIONS.md")}>
              {stats.repo.n_decisions} logged decisions
            </a>{" "}
            · Code{" "}
            <a className="footer-link" href={REPO_URL}>
              {stats.repo.n_tests} tests, mypy strict
            </a>{" "}
            ·{" "}
            <a className="footer-link" href={repoFile("MEASUREMENT_CARD.json")}>
              MEASUREMENT_CARD.json
            </a>{" "}
            ·{" "}
            <a className="footer-link" href={HF_DATASET_URL}>
              the data
            </a>
          </p>
          <p>
            One rater, n {stats.generated_from.n_rater_labels}. No frame is redistributed. Built from{" "}
            {stats.generated_from.card_digest.slice(0, 19)}…
          </p>
        </footer>
      </main>
    </>
  );
}
