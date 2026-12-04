from nicegui import ui
from src.components.Layout import frame, page_body, page_header
from data.kent_state_roster import roster
import sqlite3

from src.services.query_builder import (
    DB_PATH,
    PlayerFilters,
    build_player_query,
    run_query,
)

def init():
    @ui.page("/roster", title="Current Roster | Gaffer")
    def roster_page():
        frame("roster")
        
        def show_player(player):
            number = player[0]
            name = player[1]
            position = player[2]
            year = player[3]

            filters = PlayerFilters(
                columns=(
                    "first_name",
                    "last_name",
                    "games",
                    "goals",
                    "assists",
                ),
                name=name,
            )

            sql, params = build_player_query(filters)

            with sqlite3.connect(DB_PATH) as conn:
                stats = run_query(conn, sql, params)

            with ui.dialog() as dialog, ui.card():
                ui.label(name).classes("text-xl font-bold")
                ui.label(f"Jersey Number: {number}")
                ui.label(f"Position: {position}")
                ui.label(f"Year: {year}")

                if stats:
                    ui.label(f"Games: {stats[0]['games']}")
                    ui.label(f"Goals: {stats[0]['goals']}")
                    ui.label(f"Assists: {stats[0]['assists']}")
                else:
                    ui.label("No game statistics available.")

                ui.button("Close", on_click=dialog.close)

            dialog.open()

        with page_body():
            page_header("Current Roster", "Kent State Women's Soccer")

            with ui.column().classes("card w-full p-4"):
                ui.label("Players")

                for player in roster:
                    number = player[0]
                    name = player[1]
                    position = player[2]
                    year = player[3]

                    with ui.row().classes("w-full items-center gap-4"):
                        ui.label(str(number))
                        ui.button(
                            name,
                            on_click=lambda p=player: show_player(p)
                        ).props("flat no-caps")
                        ui.label(position)
                        ui.label(year)