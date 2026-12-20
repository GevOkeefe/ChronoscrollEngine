import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type Seat, type Snapshot, type Turn } from "./api";

export interface EarlierTurns {
  /** Every turn known so far, oldest first: the snapshot's plus any loaded or slid out of it. */
  turns: Turn[];
  canLoad: boolean;
  loading: boolean;
  error: string | null;
  load: () => void;
}

const PAGE = 50;

/** Merge by sequence, so a turn is never shown twice or lost when the snapshot window moves. */
export function mergeTurns(known: Turn[], more: Turn[]): Turn[] {
  const bySequence = new Map<number, Turn>();
  for (const turn of [...known, ...more]) bySequence.set(turn.sequence, turn);
  return [...bySequence.values()].sort((a, b) => a.sequence - b.sequence);
}

/** The story beyond the last turns a snapshot carries, fetched a page at a time on request. */
export function useEarlierTurns(seat: Seat, snapshot: Snapshot | null): EarlierTurns {
  const [known, setKnown] = useState<Turn[]>([]);
  const [exhausted, setExhausted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const latest = snapshot?.turns;

  useEffect(() => {
    setKnown([]);
    setExhausted(false);
  }, [seat.sessionId]);
  useEffect(() => {
    if (latest?.length) setKnown((previous) => mergeTurns(previous, latest));
  }, [latest]);

  const turns = useMemo(() => mergeTurns(known, latest ?? []), [known, latest]);
  const first = turns[0]?.sequence;

  const load = useCallback(() => {
    if (first === undefined || first <= 1) return;
    setLoading(true);
    setError(null);
    api<{ turns: Turn[]; more: boolean }>(
      `/session/${seat.sessionId}/turns?before=${first}&limit=${PAGE}`, { token: seat.token },
    )
      .then((page) => {
        setKnown((previous) => mergeTurns(previous, page.turns));
        setExhausted(!page.more);
      })
      .catch((problem) => setError(problem instanceof Error ? problem.message : "Could not load"))
      .finally(() => setLoading(false));
  }, [first, seat.sessionId, seat.token]);

  return { turns, canLoad: first !== undefined && first > 1 && !exhausted, loading, error, load };
}
