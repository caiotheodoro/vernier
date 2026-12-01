// Fetches the export's JSON once per page load, memoised. No numbers live anywhere else.
import { useEffect, useState } from "react";
import type { Frame, PosthocCaveats, Stats } from "./types";

const base = import.meta.env.BASE_URL;

let statsPromise: Promise<Stats> | null = null;
let framesPromise: Promise<Frame[]> | null = null;

async function getJson<T>(path: string): Promise<T> {
  // NOT `force-cache`. These files ship alongside a hashed JS bundle but are themselves
  // unhashed, so `force-cache` hands a returning visitor last release's data with this
  // release's code -- which is exactly how the D073 deploy white-screened for anyone who had
  // opened the Space before. Default caching revalidates; the CDN still serves a 304.
  const res = await fetch(`${base}${path}`);
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  return (await res.json()) as T;
}

export function loadStats(): Promise<Stats> {
  statsPromise ??= getJson<Stats>("data/stats.json");
  return statsPromise;
}

export function loadFrames(): Promise<Frame[]> {
  framesPromise ??= getJson<Frame[]>("data/frames.json");
  return framesPromise;
}

// Post hoc, and kept apart (D147): a failed or missing file is `null`, never an error, so the
// registered figures render with or without it.
let posthocPromise: Promise<PosthocCaveats | null> | null = null;

export function loadPosthoc(): Promise<PosthocCaveats | null> {
  posthocPromise ??= getJson<PosthocCaveats>("data/posthoc_caveats.json")
    .then((p) => (p.status === "post_hoc" ? p : null))
    .catch(() => null);
  return posthocPromise;
}

export type Data =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; stats: Stats; frames: Frame[]; posthoc: PosthocCaveats | null };

export function useData(): Data {
  const [data, setData] = useState<Data>({ status: "loading" });
  useEffect(() => {
    let cancelled = false;
    Promise.all([loadStats(), loadFrames(), loadPosthoc()])
      .then(([stats, frames, posthoc]) => {
        if (!cancelled) setData({ status: "ready", stats, frames, posthoc });
      })
      .catch((err: unknown) => {
        if (!cancelled) setData({ status: "error", message: err instanceof Error ? err.message : String(err) });
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return data;
}
