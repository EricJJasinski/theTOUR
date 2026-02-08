import { describe, expect, it } from "vitest";
import { filterRowsByPlayer, formatAmericanOdds, sortRows } from "./board";

describe("formatAmericanOdds", () => {
  it("formats positive odds with plus sign", () => {
    expect(formatAmericanOdds(150)).toBe("+150");
  });

  it("formats negative odds", () => {
    expect(formatAmericanOdds(-110)).toBe("-110");
  });

  it("formats +100 as EVEN", () => {
    expect(formatAmericanOdds(100)).toBe("EVEN");
  });

  it("returns placeholder for missing values", () => {
    expect(formatAmericanOdds(null)).toBe("--");
    expect(formatAmericanOdds(undefined)).toBe("--");
    expect(formatAmericanOdds("not-a-number")).toBe("--");
    expect(formatAmericanOdds(0)).toBe("--");
  });
});

describe("filterRowsByPlayer", () => {
  const rows = [
    { player_name: "Scottie Scheffler" },
    { player_name: "Rory McIlroy" },
    { player_name: "Xander Schauffele" },
  ];

  it("matches partial query case-insensitively", () => {
    expect(filterRowsByPlayer(rows, "schef")).toEqual([{ player_name: "Scottie Scheffler" }]);
    expect(filterRowsByPlayer(rows, "RORY")).toEqual([{ player_name: "Rory McIlroy" }]);
  });

  it("returns all rows for empty query", () => {
    expect(filterRowsByPlayer(rows, "   ")).toHaveLength(3);
  });
});

describe("sortRows", () => {
  const rows = [
    { player_name: "B", adjusted_edge: 0.1, odds_used: -110 },
    { player_name: "A", adjusted_edge: 0.2, odds_used: 150 },
    { player_name: "C", adjusted_edge: null, odds_used: null },
  ];

  it("sorts numeric fields descending", () => {
    const sorted = sortRows(rows, "adjusted_edge", "desc", new Set(["adjusted_edge"]));
    expect(sorted.map((r) => r.player_name)).toEqual(["A", "B", "C"]);
  });

  it("sorts text fields ascending", () => {
    const sorted = sortRows(rows, "player_name", "asc");
    expect(sorted.map((r) => r.player_name)).toEqual(["A", "B", "C"]);
  });

  it("pushes missing numeric values to the bottom", () => {
    const sorted = sortRows(rows, "odds_used", "asc", new Set(["odds_used"]));
    expect(sorted[2].player_name).toBe("C");
  });
});
