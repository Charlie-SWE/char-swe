import sqlite3
from dataclasses import dataclass

from src.services.query_builder import POSITION_GROUPS

# Kent State's team_id in gaffer.db
KENT_STATE_TEAM_ID = 55287

# Stat columns pulled for each player (only games played for Kent State)
STAT_KEYS = (
    "games",
    "starts",
    "minutes",
    "goals",
    "assists",
    "shots",
    "shots_on_goal",
    "yellow_cards",
    "red_cards",
    "saves",
    "goals_against",
)


@dataclass(frozen=True)
class Slot:
    label: str  # what is shown on the pitch, e.g. "CB"
    group: str  # GK / D / M / F, used to check if a player fits
    x: float  # % from the left of the pitch
    y: float  # % from the top of the pitch (our goal is at the bottom)


FORMATIONS: dict[str, list[Slot]] = {
    "4-3-3": [
        Slot("GK", "GK", 50, 90),
        Slot("LB", "D", 15, 70),
        Slot("CB", "D", 38, 74),
        Slot("CB", "D", 62, 74),
        Slot("RB", "D", 85, 70),
        Slot("CM", "M", 25, 50),
        Slot("CM", "M", 50, 54),
        Slot("CM", "M", 75, 50),
        Slot("LW", "F", 18, 24),
        Slot("ST", "F", 50, 18),
        Slot("RW", "F", 82, 24),
    ],
    "4-4-2": [
        Slot("GK", "GK", 50, 90),
        Slot("LB", "D", 15, 70),
        Slot("CB", "D", 38, 74),
        Slot("CB", "D", 62, 74),
        Slot("RB", "D", 85, 70),
        Slot("LM", "M", 15, 46),
        Slot("CM", "M", 38, 50),
        Slot("CM", "M", 62, 50),
        Slot("RM", "M", 85, 46),
        Slot("ST", "F", 36, 20),
        Slot("ST", "F", 64, 20),
    ],
    "4-2-3-1": [
        Slot("GK", "GK", 50, 90),
        Slot("LB", "D", 15, 70),
        Slot("CB", "D", 38, 74),
        Slot("CB", "D", 62, 74),
        Slot("RB", "D", 85, 70),
        Slot("DM", "M", 36, 56),
        Slot("DM", "M", 64, 56),
        Slot("LAM", "M", 18, 36),
        Slot("CAM", "M", 50, 38),
        Slot("RAM", "M", 82, 36),
        Slot("ST", "F", 50, 16),
    ],
    "3-5-2": [
        Slot("GK", "GK", 50, 90),
        Slot("CB", "D", 26, 73),
        Slot("CB", "D", 50, 76),
        Slot("CB", "D", 74, 73),
        Slot("LWB", "M", 10, 48),
        Slot("CM", "M", 32, 52),
        Slot("CM", "M", 50, 46),
        Slot("CM", "M", 68, 52),
        Slot("RWB", "M", 90, 48),
        Slot("ST", "F", 36, 20),
        Slot("ST", "F", 64, 20),
    ],
}

DEFAULT_FORMATION = "4-3-3"


def player_key(name: str) -> str:
    # Keyed by name (not jersey) so saved lineups survive number changes and
    # the same person stored under several player_ids is treated as one
    return " ".join(name.split()).lower()


# 'CENTERBACK' -> 'D', 'GOALKEEPER' -> 'GK', ... (reuses the View Data mapping)
_ALIASES = {
    alias.upper(): group
    for group, aliases in POSITION_GROUPS.items()
    if group != "Unknown"
    for alias in aliases
}


def position_groups(position: str | None) -> set[str]:
    """'F/M' -> {'F', 'M'}; 'CENTERBACK' -> {'D'}. Unknown values are ignored."""
    if not position:
        return set()
    parts = (p.strip().upper() for p in position.split("/"))
    return {_ALIASES[p] for p in parts if p in _ALIASES}


def fits(slot: Slot, position: str | None) -> bool:
    return slot.group in position_groups(position)


def empty_stats() -> dict:
    return {key: 0 for key in STAT_KEYS}


def fetch_team_stats(conn: sqlite3.Connection, team_id: int) -> dict[str, dict]:
    """Totals per player (keyed by player_key) for games played for team_id.

    Filtering by team avoids mixing in players from other schools that happen
    to share a name (e.g. there are several 'Emma Klein' rows in the DB).
    """
    sql = """
        SELECT
            p.first_name || ' ' || p.last_name AS name,
            COUNT(s.game_id) AS games,
            COALESCE(SUM(s.starter), 0) AS starts,
            COALESCE(SUM(s.minutes_played), 0) AS minutes,
            COALESCE(SUM(s.goals), 0) AS goals,
            COALESCE(SUM(s.assists), 0) AS assists,
            COALESCE(SUM(s.shots), 0) AS shots,
            COALESCE(SUM(s.shots_on_goal), 0) AS shots_on_goal,
            COALESCE(SUM(s.yellow_cards), 0) AS yellow_cards,
            COALESCE(SUM(s.red_cards), 0) AS red_cards,
            COALESCE(SUM(s.saves), 0) AS saves,
            COALESCE(SUM(s.goals_against), 0) AS goals_against
        FROM Players p
        JOIN PlayerGameStats s ON s.player_id = p.player_id
        WHERE s.team_id = ?
        GROUP BY p.player_id
    """
    conn.row_factory = sqlite3.Row
    totals: dict[str, dict] = {}
    for row in conn.execute(sql, (team_id,)):
        row = dict(row)
        name = player_key(row.pop("name"))
        # The same person can appear under more than one player_id; add them up
        current = totals.setdefault(name, empty_stats())
        for key in STAT_KEYS:
            current[key] += row[key] or 0
    for stats in totals.values():
        stats["minutes"] = round(stats["minutes"])
    return totals


def latest_season_players(conn: sqlite3.Connection, team_id: int) -> list[tuple]:
    sql = """
        WITH season AS (
            SELECT MAX(strftime('%Y', g.game_date)) AS year
            FROM PlayerGameStats s JOIN Games g ON g.game_id = s.game_id
            WHERE s.team_id = ?
        )
        SELECT p.jersey_number, p.first_name || ' ' || p.last_name, p.position,
               MAX(g.game_date)
        FROM Players p
        JOIN PlayerGameStats s ON s.player_id = p.player_id
        JOIN Games g ON g.game_id = s.game_id
        WHERE s.team_id = ? AND strftime('%Y', g.game_date) = (SELECT year FROM season)
        GROUP BY p.player_id
        ORDER BY MAX(g.game_date) DESC
    """
    players: dict[str, tuple] = {}
    for jersey, name, position, _ in conn.execute(sql, (team_id, team_id)):
        key = player_key(name)
        # Same person under several player_ids: keep the most recent row
        if key not in players:
            players[key] = (jersey, " ".join(name.split()), position or "", "")
    return sorted(players.values(), key=lambda p: (p[0] is None, p[0]))


def load_team_squad(
    conn: sqlite3.Connection, team_id: int, kent_roster: list[tuple]
) -> list[dict]:
    """Kent State uses the official current roster; other teams use the DB."""
    if team_id == KENT_STATE_TEAM_ID:
        players = kent_roster
    else:
        players = latest_season_players(conn, team_id)
    return build_squad(players, fetch_team_stats(conn, team_id))


def build_squad(roster: list[tuple], stats_by_name: dict[str, dict]) -> list[dict]:
    """Combine a roster (jersey, name, position, year) with their stats."""
    squad = []
    for jersey, name, position, year in roster:
        stats = stats_by_name.get(player_key(name))
        squad.append(
            {
                "key": player_key(name),
                "number": "" if jersey is None else str(jersey),
                "name": name,
                "position": position or "",
                "year": (year or "").title(),
                "has_stats": stats is not None,
                **(stats or empty_stats()),
            }
        )
    return squad


def auto_fill(
    slots: list[Slot], squad: list[dict], lineup: dict[int, str] | None = None
) -> dict[int, str]:
    """Fill empty slots: first with players whose position fits, most minutes first.

    Slots that are already filled in `lineup` are kept.
    """
    lineup = dict(lineup or {})
    used = set(lineup.values())
    by_minutes = sorted(squad, key=lambda p: p["minutes"], reverse=True)

    # Pass 1 only takes players that fit; pass 2 fills whatever is left
    for need_fit in (True, False):
        for i, slot in enumerate(slots):
            if i in lineup:
                continue
            for player in by_minutes:
                if player["key"] in used:
                    continue
                if need_fit and not fits(slot, player["position"]):
                    continue
                lineup[i] = player["key"]
                used.add(player["key"])
                break
    return lineup


def remap_lineup(
    old_slots: list[Slot], new_slots: list[Slot], lineup: dict[int, str]
) -> dict[int, str]:
    new_lineup: dict[int, str] = {}
    pending = [(old_slots[i], key) for i, key in sorted(lineup.items())]

    for match in (
        lambda old, new: old.label == new.label,
        lambda old, new: old.group == new.group,
    ):
        still_pending = []
        for old, key in pending:
            target = next(
                (
                    j
                    for j, new in enumerate(new_slots)
                    if j not in new_lineup and match(old, new)
                ),
                None,
            )
            if target is None:
                still_pending.append((old, key))
            else:
                new_lineup[target] = key
        pending = still_pending
    return new_lineup


def lineup_totals(lineup: dict[int, str], squad: list[dict]) -> dict:
    by_key = {p["key"]: p for p in squad}
    players = [by_key[k] for k in lineup.values() if k in by_key]
    return {
        "count": len(players),
        "goals": sum(p["goals"] for p in players),
        "assists": sum(p["assists"] for p in players),
        "games": sum(p["games"] for p in players),
        "starts": sum(p["starts"] for p in players),
    }


def restore_lineup(
    formation: str, lineup: dict[int, str], squad: list[dict]
) -> tuple[dict[int, str], int]:
    slot_count = len(FORMATIONS.get(formation, []))
    keys = {p["key"] for p in squad}
    kept = {i: k for i, k in lineup.items() if 0 <= i < slot_count and k in keys}
    return kept, len(lineup) - len(kept)
