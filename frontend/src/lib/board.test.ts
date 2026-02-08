import { describe, expect, it } from "vitest";
import {
  filterRowsByPlayer,
  formatAmericanOdds,
  formatLeaderboardValue,
  parseLeaderboardPosition,
  parseScoreToPar,
  sortRows,
} from "./board";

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

describe("leaderboard helpers", () => {
  it("formats missing leaderboard values as n/a", () => {
    expect(formatLeaderboardValue(null)).toBe("n/a");
    expect(formatLeaderboardValue("")).toBe("n/a");
    expect(formatLeaderboardValue("T5")).toBe("T5");
  });

  it("parses leaderboard positions", () => {
    expect(parseLeaderboardPosition("T2")).toBe(2);
    expect(parseLeaderboardPosition("10")).toBe(10);
    expect(parseLeaderboardPosition("CUT")).toBeNull();
  });

  it("parses score-to-par values", () => {
    expect(parseScoreToPar("E")).toBe(0);
    expect(parseScoreToPar("-5")).toBe(-5);
    expect(parseScoreToPar("+3")).toBe(3);
    expect(parseScoreToPar("NA")).toBeNull();
  });

  it("supports parser-backed leaderboard sorting", () => {
    const input = [
      { player_name: "A", leaderboard_position: "T10", leaderboard_score_to_par: "-3" },
      { player_name: "B", leaderboard_position: "2", leaderboard_score_to_par: "-8" },
      { player_name: "C", leaderboard_position: null, leaderboard_score_to_par: null },
    ];
    const sortedPos = sortRows(
      input,
      "leaderboard_position",
      "asc",
      new Set(["leaderboard_position"]),
      { leaderboard_position: parseLeaderboardPosition }
    );
    expect(sortedPos.map((r) => r.player_name)).toEqual(["B", "A", "C"]);

    const sortedToPar = sortRows(
      input,
      "leaderboard_score_to_par",
      "asc",
      new Set(["leaderboard_score_to_par"]),
      { leaderboard_score_to_par: parseScoreToPar }
    );
    expect(sortedToPar.map((r) => r.player_name)).toEqual(["B", "A", "C"]);
  });
});
