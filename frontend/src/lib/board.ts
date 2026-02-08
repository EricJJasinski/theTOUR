export type SortDirection = "asc" | "desc";
export type NumericParser = (value: unknown) => number | null;

function isMissing(val: unknown): boolean {
  return val === null || val === undefined || val === "";
}

function asNumber(val: unknown): number | null {
  const parsed = Number(val);
  return Number.isFinite(parsed) ? parsed : null;
}

export function parseLeaderboardPosition(value: unknown): number | null {
  if (isMissing(value)) return null;
  const text = String(value).trim().toUpperCase();
  if (!text) return null;
  const match = text.match(/^T?(\d+)$/);
  if (match) return Number(match[1]);
  return asNumber(text);
}

export function parseScoreToPar(value: unknown): number | null {
  if (isMissing(value)) return null;
  const text = String(value).trim().toUpperCase();
  if (!text) return null;
  if (text === "E" || text === "EVEN" || text === "PAR") return 0;
  return asNumber(text);
}

export function formatLeaderboardValue(value: unknown): string {
  if (isMissing(value)) return "n/a";
  const text = String(value).trim();
  return text || "n/a";
}

export function formatAmericanOdds(value: unknown): string {
  const odds = asNumber(value);
  if (odds === null || odds === 0) return "--";

  const rounded = Math.round(odds);
  if (rounded === 100) return "EVEN";
  if (rounded > 0) return `+${rounded}`;
  return `${rounded}`;
}

export function filterRowsByPlayer<T extends { player_name?: unknown }>(rows: T[], query: string): T[] {
  const q = query.trim().toLowerCase();
  if (!q) return rows.slice();

  return rows.filter((row) => String(row.player_name ?? "").toLowerCase().includes(q));
}

export function sortRows<T extends Record<string, unknown>>(
  rows: T[],
  key: string,
  direction: SortDirection,
  numericKeys: Set<string> = new Set(),
  numericParsers: Record<string, NumericParser> = {}
): T[] {
  const signed = direction === "asc" ? 1 : -1;
  const numbered = rows.map((row, idx) => ({ row, idx }));

  numbered.sort((a, b) => {
    const av = a.row[key];
    const bv = b.row[key];
    const aMissing = isMissing(av);
    const bMissing = isMissing(bv);

    if (aMissing && bMissing) return a.idx - b.idx;
    if (aMissing) return 1;
    if (bMissing) return -1;

    if (numericKeys.has(key) || numericParsers[key]) {
      const parse = numericParsers[key] ?? asNumber;
      const an = parse(av);
      const bn = parse(bv);

      if (an === null && bn === null) return a.idx - b.idx;
      if (an === null) return 1;
      if (bn === null) return -1;
      if (an === bn) return a.idx - b.idx;
      return an > bn ? signed : -signed;
    }

    const aText = String(av).toLowerCase();
    const bText = String(bv).toLowerCase();
    if (aText === bText) return a.idx - b.idx;
    return aText > bText ? signed : -signed;
  });

  return numbered.map((item) => item.row);
}
