import sqlite3
from contextlib import closing

from nicegui import app, ui

from data.kent_state_roster import roster
from src.components.Colors import PrimaryDarkHex, PrimaryLightHex
from src.components.Database import db
from src.components.Layout import frame, page_body, page_header
from src.services.query_builder import DB_PATH, list_teams
from src.services.lineup import (
    DEFAULT_FORMATION,
    FORMATIONS,
    KENT_STATE_TEAM_ID,
    auto_fill,
    fits,
    lineup_totals,
    load_team_squad,
    position_groups,
    remap_lineup,
    restore_lineup,
)
from src.services.saved_lineups import (
    MAX_NAME_LENGTH,
    delete_lineup,
    get_default_team,
    list_lineups,
    save_lineup,
    set_default_team,
)

PITCH_CSS = """
<style>
  .lb-pitch {
    position: relative;
    width: 100%;
    aspect-ratio: 68 / 90;
    border-radius: 14px;
    overflow: hidden;
    background: repeating-linear-gradient(
      to bottom, #2f8a4a 0, #2f8a4a 10%, #2a7d43 10%, #2a7d43 20%);
    border: 3px solid #e8f2ea;
  }
  .lb-line { position: absolute; border: 2px solid rgba(255,255,255,.75); }
  .lb-slot {
    position: absolute;
    transform: translate(-50%, -50%);
    display: flex; flex-direction: column; align-items: center;
    width: 92px; cursor: pointer; user-select: none;
  }
  .lb-token {
    width: 44px; height: 44px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-family: 'Archivo', sans-serif; font-weight: 800; font-size: 16px;
    box-shadow: 0 2px 6px rgba(0,0,0,.35);
    transition: transform .12s;
  }
  .lb-slot:hover .lb-token { transform: scale(1.08); }
  .lb-token.empty {
    background: rgba(255,255,255,.15);
    border: 2px dashed rgba(255,255,255,.9);
    color: #fff !important; font-size: 12px;
  }
  .lb-token.filled { color: #fff !important; border: 2px solid #fff; }
  .lb-token.misfit { border-color: #ffb4a8; }
  .lb-name {
    margin-top: 4px; padding: 1px 6px; border-radius: 6px;
    background: rgba(0,0,0,.45); color: #fff !important;
    font-size: 12px; font-weight: 600; line-height: 1.3;
    text-align: center; max-width: 92px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .lb-stat-box { background: #F4F5F7; border-radius: 10px; }
  body.dark-theme .lb-stat-box { background: #374151; }
</style>
"""

SQUAD_COLUMNS = [
    {"name": "status", "label": "", "field": "status", "align": "left"},
    {"name": "number", "label": "#", "field": "number", "align": "left"},
    {"name": "name", "label": "Player", "field": "name", "align": "left",
     "sortable": True},
    {"name": "position", "label": "Pos", "field": "position", "align": "left",
     "sortable": True},
    {"name": "year", "label": "Year", "field": "year", "align": "left"},
    {"name": "games", "label": "GP", "field": "games", "sortable": True},
    {"name": "starts", "label": "GS", "field": "starts", "sortable": True},
    {"name": "minutes", "label": "Min", "field": "minutes", "sortable": True},
    {"name": "goals", "label": "G", "field": "goals", "sortable": True},
    {"name": "assists", "label": "A", "field": "assists", "sortable": True},
    {"name": "shots", "label": "Sh", "field": "shots", "sortable": True},
    {"name": "shots_on_goal", "label": "SOG", "field": "shots_on_goal",
     "sortable": True},
    {"name": "yellow_cards", "label": "YC", "field": "yellow_cards",
     "sortable": True},
    {"name": "saves", "label": "Sv", "field": "saves", "sortable": True},
]

# Stats shown in the player popup: (label, key)
FIELD_STATS = [
    ("Games", "games"), ("Starts", "starts"), ("Minutes", "minutes"),
    ("Goals", "goals"), ("Assists", "assists"), ("Shots", "shots"),
    ("On goal", "shots_on_goal"), ("Yellow", "yellow_cards"), ("Red", "red_cards"),
]
GK_STATS = [
    ("Games", "games"), ("Starts", "starts"), ("Minutes", "minutes"),
    ("Saves", "saves"), ("Goals against", "goals_against"), ("Yellow", "yellow_cards"),
]


def load_teams() -> dict[int, str]:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        return list_teams(conn)


def load_squad(team_id: int) -> list[dict]:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        return load_team_squad(conn, team_id, roster)


def user_db(fn, *args):
    """Run one of the saved_lineups functions against the user DB."""
    with closing(db()) as conn:
        return fn(conn, *args)


def last_name(name: str) -> str:
    parts = name.split()
    return " ".join(parts[1:]) if len(parts) > 1 else name


def stat_grid(player: dict):
    stats = GK_STATS if "GK" in position_groups(player["position"]) else FIELD_STATS
    if not player["has_stats"]:
        ui.label("No game stats for this team yet.").classes("text-sm").style(
            "color:#55607A"
        )
        return
    with ui.grid(columns=3).classes("w-full gap-2"):
        for label, key in stats:
            with ui.column().classes("lb-stat-box gap-0 px-3 py-2"):
                ui.label(str(player[key])).classes("font-display text-xl font-bold")
                ui.label(label).classes("text-xs").style("color:#55607A")


def init():
    @ui.page("/lineup-builder")
    def lineup_builder_page():
        frame("lineup")
        ui.add_head_html(PITCH_CSS)

        user_id = app.storage.user.get("id")
        logged_in = user_id is not None
        teams = load_teams()

        # Open on the team this user picked last time (Kent State otherwise)
        team_id = user_db(get_default_team, user_id) if logged_in else None
        if team_id not in teams:
            team_id = KENT_STATE_TEAM_ID

        # Per-client state. lineup maps slot index -> player key
        state = {
            "team_id": team_id,
            "squad": load_squad(team_id),
            "formation": DEFAULT_FORMATION,
            "lineup": {},
            "loaded_name": "",
        }

        def squad():
            return state["squad"]

        def by_key():
            return {p["key"]: p for p in state["squad"]}

        def slots():
            return FORMATIONS[state["formation"]]

        def starters() -> set[str]:
            return set(state["lineup"].values())

        def refresh_all():
            pitch.refresh()
            summary.refresh()
            squad_table.refresh()
            history.refresh()

        def team_name() -> str:
            return teams.get(state["team_id"], "")

        # actions
        def assign(slot_index: int, key: str | None, dialog=None):
            lineup = state["lineup"]
            if key is None:
                lineup.pop(slot_index, None)
            else:
                # If the player is already somewhere else, swap with this slot
                current = lineup.get(slot_index)
                for i, k in list(lineup.items()):
                    if k == key:
                        if current is not None:
                            lineup[i] = current
                        else:
                            lineup.pop(i)
                lineup[slot_index] = key
            if dialog:
                dialog.close()
            refresh_all()

        def change_formation(e):
            if e.value == state["formation"]:
                return  # set from load(), lineup is already right
            old = slots()
            state["formation"] = e.value
            state["lineup"] = remap_lineup(old, slots(), state["lineup"])
            refresh_all()

        def do_auto_fill():
            state["lineup"] = auto_fill(slots(), squad(), state["lineup"])
            refresh_all()

        def clear():
            state["lineup"] = {}
            state["loaded_name"] = ""
            name_input.value = ""
            refresh_all()

        def change_team(e):
            if e.value is None or e.value == state["team_id"]:
                return
            state["team_id"] = e.value
            state["squad"] = load_squad(e.value)
            if logged_in:
                user_db(set_default_team, user_id, e.value)
            clear()  # players from the old team don't exist in the new one
            squad_title.refresh()

        def save():
            if not logged_in:
                ui.notify("Log in to save lineups.", type="warning")
                return
            if not state["lineup"]:
                ui.notify("Add at least one player before saving.", type="warning")
                return
            try:
                result = user_db(
                    save_lineup, user_id, state["team_id"], name_input.value,
                    state["formation"], state["lineup"],
                )
            except ValueError as err:
                ui.notify(str(err), type="warning")
                return
            state["loaded_name"] = " ".join(name_input.value.split())
            verb = "Updated" if result == "updated" else "Saved"
            ui.notify(f"{verb} \"{state['loaded_name']}\"", type="positive")
            history.refresh()

        def load(saved: dict):
            lineup, dropped = restore_lineup(saved["formation"], saved["lineup"], squad())
            state["formation"] = saved["formation"]
            state["lineup"] = lineup
            state["loaded_name"] = saved["name"]
            formation_select.value = saved["formation"]
            name_input.value = saved["name"]
            refresh_all()
            if dropped:
                ui.notify(
                    f"{dropped} player(s) from this lineup are no longer on the "
                    "squad and were left out.",
                    type="warning",
                )

        def confirm_delete(saved: dict):
            with ui.dialog() as dialog, ui.card():
                ui.label(f"Delete \"{saved['name']}\"?").classes("text-lg font-bold")
                ui.label("This can't be undone.").classes("text-sm")
                with ui.row().classes("w-full justify-end"):
                    ui.button("Cancel", on_click=dialog.close).props("flat")

                    def do_delete():
                        user_db(delete_lineup, user_id, saved["id"])
                        if state["loaded_name"] == saved["name"]:
                            state["loaded_name"] = ""
                        dialog.close()
                        history.refresh()

                    ui.button("Delete", on_click=do_delete).props(
                        "unelevated color=negative"
                    )
            dialog.open()

        # dialogs
        def open_player(player: dict):
            with ui.dialog() as dialog, ui.card().classes("w-[420px] gap-3"):
                with ui.row().classes("items-center gap-3"):
                    ui.label(f"#{player['number']}" if player["number"] else "#–").classes(
                        "font-display text-2xl font-extrabold"
                    ).style(f"color:{PrimaryLightHex}")
                    with ui.column().classes("gap-0"):
                        ui.label(player["name"]).classes("text-xl font-bold")
                        ui.label(f"{player['position']} · {player['year']}").classes(
                            "text-sm"
                        ).style("color:#55607A")
                stat_grid(player)
                ui.button("Close", on_click=dialog.close).props("flat")
            dialog.open()

        def open_slot(slot_index: int):
            slot = slots()[slot_index]
            current_key = state["lineup"].get(slot_index)
            used = starters()

            # Players who fit the slot come first, then by minutes played
            options = sorted(
                squad(),
                key=lambda p: (not fits(slot, p["position"]), -p["minutes"]),
            )

            with ui.dialog() as dialog, ui.card().classes("w-[560px] max-w-full gap-3"):
                ui.label(f"Pick a player for {slot.label}").classes(
                    "font-display text-xl font-bold"
                )

                if current_key:
                    current = by_key()[current_key]
                    with ui.column().classes("w-full gap-2"):
                        ui.label(f"Current: #{current['number']} {current['name']}")\
                            .classes("font-semibold")
                        stat_grid(current)
                        ui.button(
                            "Remove from lineup",
                            icon="person_remove",
                            on_click=lambda: assign(slot_index, None, dialog),
                        ).props("flat color=negative no-caps")
                    ui.separator()

                search = ui.input(placeholder="Search players").props(
                    "dense outlined clearable"
                ).classes("w-full")

                @ui.refreshable
                def option_list():
                    term = (search.value or "").strip().lower()
                    with ui.column().classes("w-full gap-1 max-h-[340px] overflow-y-auto"):
                        for p in options:
                            if p["key"] == current_key:
                                continue
                            if term and term not in p["name"].lower():
                                continue
                            good = fits(slot, p["position"])
                            with ui.row().classes(
                                "w-full items-center gap-3 px-2 py-1 rounded-lg "
                                "cursor-pointer hover:bg-black/5"
                            ).on("click", lambda p=p: assign(slot_index, p["key"], dialog)):
                                ui.label(f"#{p['number']}").classes("w-8 font-mono-label")
                                with ui.column().classes("gap-0 grow"):
                                    ui.label(p["name"]).classes("font-semibold")
                                    stats_txt = (
                                        f"{p['games']} GP · {p['goals']} G · "
                                        f"{p['assists']} A · {p['minutes']} min"
                                        if p["has_stats"] else "No stats yet"
                                    )
                                    ui.label(stats_txt).classes("text-xs").style(
                                        "color:#55607A"
                                    )
                                ui.badge(p["position"]).props(
                                    "color=positive" if good else "color=grey-6"
                                )
                                if p["key"] in used:
                                    ui.badge("in XI").props("outline color=primary")

                search.on_value_change(option_list.refresh)
                option_list()
                ui.button("Cancel", on_click=dialog.close).props("flat")
            dialog.open()

        # UI pieces
        @ui.refreshable
        def pitch():
            with ui.element("div").classes("lb-pitch"):
                # Field markings (top = opponent goal, bottom = our goal)
                ui.element("div").classes("lb-line").style(
                    "left:0; right:0; top:50%; height:0; border-width:2px 0 0 0"
                )
                ui.element("div").classes("lb-line").style(
                    "left:50%; top:50%; width:22%; aspect-ratio:1; "
                    "border-radius:50%; transform:translate(-50%,-50%)"
                )
                for top in (True, False):
                    edge = "top:-2px" if top else "bottom:-2px"
                    ui.element("div").classes("lb-line").style(
                        f"left:20%; width:60%; height:16%; {edge}"
                    )
                    ui.element("div").classes("lb-line").style(
                        f"left:36%; width:28%; height:6%; {edge}"
                    )

                for i, slot in enumerate(slots()):
                    key = state["lineup"].get(i)
                    with ui.element("div").classes("lb-slot").style(
                        f"left:{slot.x}%; top:{slot.y}%"
                    ).on("click", lambda i=i: open_slot(i)):
                        if key:
                            p = by_key()[key]
                            bg = PrimaryLightHex if slot.group == "GK" else PrimaryDarkHex
                            misfit = "" if fits(slot, p["position"]) else " misfit"
                            ui.label(p["number"]).classes(
                                "lb-token filled" + misfit
                            ).style(f"background:{bg}")
                            ui.label(last_name(p["name"])).classes("lb-name")
                            if misfit:
                                ui.tooltip(
                                    f"{p['position']} playing {slot.label}"
                                )
                        else:
                            ui.label(slot.label).classes("lb-token empty")
                            ui.label("Add player").classes("lb-name")

        @ui.refreshable
        def summary():
            totals = lineup_totals(state["lineup"], squad())
            with ui.row().classes("w-full gap-3"):
                for label, value in (
                    ("Starters", f"{totals['count']}/11"),
                    ("Goals", totals["goals"]),
                    ("Assists", totals["assists"]),
                    ("Career starts", totals["starts"]),
                ):
                    with ui.column().classes("lb-stat-box gap-0 px-3 py-2 grow"):
                        ui.label(str(value)).classes("font-display text-xl font-bold")
                        ui.label(label).classes("text-xs").style("color:#55607A")

            ui.label("STARTING XI").classes("font-mono-label pt-2").style(
                "color:#96A0A5"
            )
            with ui.column().classes("w-full gap-1"):
                for i, slot in enumerate(slots()):
                    key = state["lineup"].get(i)
                    with ui.row().classes(
                        "w-full items-center gap-3 px-2 py-1 rounded-lg "
                        "cursor-pointer hover:bg-black/5"
                    ).on("click", lambda i=i: open_slot(i)):
                        ui.label(slot.label).classes("w-10 font-mono-label")
                        if key:
                            p = by_key()[key]
                            ui.label(f"#{p['number']} {p['name']}").classes("grow")
                            ui.label(
                                f"{p['goals']} G · {p['assists']} A"
                                if p["has_stats"] else "—"
                            ).classes("text-sm").style("color:#55607A")
                        else:
                            ui.label("Empty").classes("grow italic").style(
                                "color:#96A0A5"
                            )

        @ui.refreshable
        def squad_table():
            in_xi = starters()
            rows = [
                {**p, "status": "XI" if p["key"] in in_xi else ""}
                for p in squad()
            ]
            # Only the Kent State roster file has class years
            columns = [
                c for c in SQUAD_COLUMNS
                if c["name"] != "year" or state["team_id"] == KENT_STATE_TEAM_ID
            ]
            table = ui.table(
                columns=columns, rows=rows, row_key="key"
            ).props("flat dense").classes("w-full")
            table.add_slot(
                "body-cell-status",
                r"""
                <q-td :props="props">
                  <q-badge v-if="props.value" color="primary" label="XI" />
                </q-td>
                """,
            )
            table.on(
                "rowClick", lambda e: open_player(by_key()[e.args[1]["key"]])
            )

        @ui.refreshable
        def history():
            saved = user_db(list_lineups, user_id, state["team_id"]) if logged_in else []
            if not saved:
                ui.label(
                    f"No saved lineups for {team_name()} yet. Name your lineup "
                    "above and press Save."
                ).classes("text-sm").style("color:#55607A")
                return
            with ui.column().classes("w-full gap-1"):
                for item in saved:
                    current = item["name"] == state["loaded_name"]
                    with ui.row().classes(
                        "w-full items-center gap-3 px-2 py-1 rounded-lg no-wrap"
                        + (" bg-black/5" if current else "")
                    ):
                        ui.icon("bookmark" if current else "bookmark_border").style(
                            f"color:{PrimaryLightHex}"
                        )
                        with ui.column().classes("gap-0 grow min-w-0"):
                            ui.label(item["name"]).classes("font-semibold truncate")
                            ui.label(
                                f"{item['formation']} · {len(item['lineup'])}/11 · "
                                f"saved {item['updated_at'][:16]}"
                            ).classes("text-xs").style("color:#55607A")
                        ui.button(
                            "Load", icon="upload", on_click=lambda i=item: load(i)
                        ).props("flat dense no-caps")
                        ui.button(
                            icon="delete", on_click=lambda i=item: confirm_delete(i)
                        ).props("flat dense round color=negative").tooltip("Delete")

        @ui.refreshable
        def squad_title():
            ui.label(f"Squad · {team_name()}").classes("font-display text-xl font-bold")
            source = (
                "Current roster. Stats are totals from this team's games in the "
                "database."
                if state["team_id"] == KENT_STATE_TEAM_ID
                else "Players from this team's most recent season in the database."
            )
            ui.label(f"{source} Click a player to see their stats.").classes(
                "text-sm"
            ).style("color:#55607A")

        # layout
        with page_body():
            page_header(
                "Lineup Builder",
                "Pick a team, build a starting XI and save it for later.",
            )

            with ui.row().classes("card w-full p-4 items-center gap-3"):
                ui.select(
                    teams, value=state["team_id"], label="Team", with_input=True,
                    on_change=change_team,
                ).props("dense outlined").classes("team-select w-64")
                formation_select = ui.select(
                    list(FORMATIONS), value=state["formation"], label="Formation",
                    on_change=change_formation,
                ).props("dense outlined").classes("w-36")
                ui.button("Auto-fill", icon="auto_fix_high", on_click=do_auto_fill)\
                    .props("no-caps unelevated").tooltip(
                        "Fill empty spots with players at their position, "
                        "most minutes played first"
                    )
                ui.button("Clear", icon="restart_alt", on_click=clear).props(
                    "no-caps flat"
                )
                ui.space()
                ui.label("Click a spot on the pitch to pick a player").classes(
                    "text-sm"
                ).style("color:#55607A")

            with ui.row().classes("w-full gap-6 items-start no-wrap max-md:flex-wrap"):
                with ui.column().classes("w-full md:w-[440px] shrink-0"):
                    pitch()
                with ui.column().classes("grow gap-6 min-w-[280px]"):
                    with ui.column().classes("card w-full p-4 gap-2"):
                        summary()

                    with ui.column().classes("card w-full p-4 gap-2"):
                        ui.label("SAVE LINEUP").classes("font-mono-label").style(
                            "color:#96A0A5"
                        )
                        with ui.row().classes("w-full items-center gap-2 no-wrap"):
                            name_input = ui.input(
                                placeholder="e.g. vs Akron, 2nd half",
                            ).props(
                                f"dense outlined clearable maxlength={MAX_NAME_LENGTH}"
                            ).classes("grow").on("keydown.enter", save)
                            ui.button("Save", icon="save", on_click=save).props(
                                "unelevated no-caps"
                            )
                        ui.label("Saving with an existing name replaces it.").classes(
                            "text-xs"
                        ).style("color:#55607A")

                        ui.label("HISTORY").classes("font-mono-label pt-3").style(
                            "color:#96A0A5"
                        )
                        history()

            with ui.column().classes("card w-full p-4 gap-2"):
                squad_title()
                squad_table()