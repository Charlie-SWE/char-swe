import json
import sqlite3
from datetime import datetime

MAX_NAME_LENGTH = 64


def get_default_team(conn: sqlite3.Connection, user_id: int) -> int | None:
    row = conn.execute(
        "SELECT team_id FROM LineupPreference WHERE user_id = ?", (user_id,)
    ).fetchone()
    return row[0] if row else None


def set_default_team(conn: sqlite3.Connection, user_id: int, team_id: int) -> None:
    conn.execute(
        "INSERT INTO LineupPreference (user_id, team_id) VALUES (?, ?) "
        "ON CONFLICT (user_id) DO UPDATE SET team_id = excluded.team_id",
        (user_id, team_id),
    )
    conn.commit()


def clean_name(name: str | None) -> str:
    """Trim and collapse spaces. Raises ValueError if empty or too long."""
    name = " ".join((name or "").split())
    if not name:
        raise ValueError("Give the lineup a name")
    if len(name) > MAX_NAME_LENGTH:
        raise ValueError(f"Name must be at most {MAX_NAME_LENGTH} characters")
    return name


def save_lineup(
    conn: sqlite3.Connection,
    user_id: int,
    team_id: int,
    name: str,
    formation: str,
    lineup: dict[int, str],
) -> str:
    """Save a lineup. Same name for the same team overwrites it.

    Returns "created" or "updated".
    """
    name = clean_name(name)
    slots = json.dumps({str(i): key for i, key in sorted(lineup.items())})
    now = datetime.now().isoformat(sep=" ", timespec="seconds")

    exists = conn.execute(
        "SELECT 1 FROM SavedLineup WHERE user_id = ? AND team_id = ? AND name = ?",
        (user_id, team_id, name),
    ).fetchone()

    conn.execute(
        """
        INSERT INTO SavedLineup
            (user_id, team_id, name, formation, slots, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (user_id, team_id, name) DO UPDATE SET
            formation = excluded.formation,
            slots = excluded.slots,
            updated_at = excluded.updated_at
        """,
        (user_id, team_id, name, formation, slots, now, now),
    )
    conn.commit()
    return "updated" if exists else "created"


def list_lineups(conn: sqlite3.Connection, user_id: int, team_id: int) -> list[dict]:
    """Saved lineups for one team, most recently saved first."""
    rows = conn.execute(
        """
        SELECT lineup_id, name, formation, slots, created_at, updated_at
        FROM SavedLineup
        WHERE user_id = ? AND team_id = ?
        ORDER BY updated_at DESC, lineup_id DESC
        """,
        (user_id, team_id),
    ).fetchall()
    return [
        {
            "id": lineup_id,
            "name": name,
            "formation": formation,
            "lineup": {int(i): key for i, key in json.loads(slots).items()},
            "created_at": created_at,
            "updated_at": updated_at,
        }
        for lineup_id, name, formation, slots, created_at, updated_at in rows
    ]


def delete_lineup(conn: sqlite3.Connection, user_id: int, lineup_id: int) -> bool:
    # user_id in the WHERE so one user can't delete another user's lineup
    cur = conn.execute(
        "DELETE FROM SavedLineup WHERE lineup_id = ? AND user_id = ?",
        (lineup_id, user_id),
    )
    conn.commit()
    return cur.rowcount > 0
