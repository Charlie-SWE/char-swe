import sqlite3
import pandas as pd
from nicegui import ui

from src.xgboost.xgboost_model import XGBoostModel
from src.components.Layout import frame, page_header, page_body
from src.components.Colors import (
    PrimaryDarkHex,
    PrimaryLightHex,
    SecondaryDarkHex,
    SecondaryYellowHex,
    SecondaryLightHex,
)

DB_PATH = "data/gaffer.db"

AVAILABLE_STATS = [
    "goals",
    "assists",
    "minutes_played",
    "shots",
    "shots_on_goal",
    "penalty_shot_goals",
    "penalty_shot_attempts",
    "fouls",
    "yellow_cards",
    "red_cards",
    "saves",
    "goals_against",
]


def txt_clean(text: str) -> str:
    return text.strip().lower().replace("_", " ").title()


STAT_LABELS = {stat: txt_clean(stat) for stat in AVAILABLE_STATS}


# pulls selected x and y columns from the db
def fetch_data(x_cols: list[str], y_col: str):
    with sqlite3.connect(DB_PATH) as conn:
        columns = x_cols + [y_col]
        query = f"SELECT {', '.join(columns)} FROM PlayerGameStats"
        df = pd.read_sql_query(query, conn)
    return df[x_cols], df[y_col]


# renders the numbered header for each card
def step_header(number: str, title: str, subtitle: str):
    with ui.row().classes("items-center gap-3 mb-2 no-wrap"):
        ui.label(number).classes(
            "w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold shrink-0"
        ).style(f"background-color: {PrimaryDarkHex}; color: {SecondaryYellowHex};")
        with ui.column().classes("gap-0"):
            ui.label(title).classes("font-display text-lg font-bold leading-tight")
            ui.label(subtitle).classes("text-xs opacity-60")


# registers the xgboost page route
def init():
    @ui.page("/xgboost", title="XGBoost | Gaffer")
    def xgboost_page():
        frame("xgboost")

        x_checkboxes: dict[str, ui.checkbox] = {}
        prediction_inputs: dict[str, ui.number] = {}

        # trains the model on selected features and updates the result card
        def execute_pipeline():
            x_cols = [col for col, cb in x_checkboxes.items() if cb.value]
            y_col = y_select.value

            if not x_cols or not y_col:
                ui.notify(
                    "Select at least one X variable and a target Y variable.",
                    type="warning",
                )
                return

            if y_col in x_cols:
                ui.notify(
                    "Target Y variable cannot also be an X feature.", type="negative"
                )
                return

            try:
                X_df, y_series = fetch_data(x_cols, y_col)
                if X_df.empty:
                    ui.notify("Query returned no results.", type="negative")
                    return

                model = XGBoostModel(X_df, y_series)
                model.train_model()
                rmse = model.test_model() ** 0.5

                input_data = {
                    col: [float(prediction_inputs[col].value or 0.0)] for col in x_cols
                }
                prediction = model.make_prediction(pd.DataFrame(input_data))

                result_title.set_text(f"Predicted {STAT_LABELS[y_col]}")
                result_value.set_text(f"{prediction:.2f}")
                result_card.set_visibility(True)
                ui.notify("Model trained and prediction complete!", type="positive")

            except Exception as e:
                ui.notify(f"An error occurred: {e}", type="negative")

        def clear_x():
            for cb in x_checkboxes.values():
                cb.value = False
            dynamic_input_section.refresh()

        with page_body():
            page_header(
                "XGBoost Model",
                "Train a custom regression model to predict player stats from selected features.",
            )

            with ui.element("div").classes(
                "w-full max-w-7xl mt-8 grid grid-cols-1 lg:grid-cols-3 gap-8 items-stretch"
            ):
                with (
                    ui.card()
                    .classes("w-full min-h-[420px] p-7 rounded-2xl shadow-sm border")
                    .style(f"border-color: {SecondaryLightHex};")
                ):
                    with ui.row().classes("w-full items-start justify-between no-wrap"):
                        step_header(
                            "1", "Select Features (X)", "Inputs the model learns from"
                        )
                        ui.button("Clear", on_click=clear_x).props(
                            "flat size=sm"
                        ).classes("text-sm opacity-70")

                    ui.separator().classes("my-3")

                    with ui.element("div").classes(
                        "grid grid-cols-2 gap-x-4 gap-y-3 w-full"
                    ):
                        for stat in AVAILABLE_STATS:
                            x_checkboxes[stat] = ui.checkbox(
                                STAT_LABELS[stat],
                                on_change=lambda: dynamic_input_section.refresh(),
                            ).classes("text-base")

                with (
                    ui.card()
                    .classes("w-full min-h-[420px] p-7 rounded-2xl shadow-sm border")
                    .style(f"border-color: {SecondaryLightHex};")
                ):
                    step_header(
                        "2", "Select Target (Y)", "The stat you want to predict"
                    )
                    ui.separator().classes("my-3")

                    y_select = (
                        ui.select(
                            options=STAT_LABELS,
                            value="goals",
                            label="Target Stat",
                        )
                        .props("outlined")
                        .classes("w-full xgboost-select mt-3 text-base")
                    )

                with (
                    ui.card()
                    .classes("w-full min-h-[420px] p-7 rounded-2xl shadow-sm border")
                    .style(f"border-color: {SecondaryLightHex};")
                ):
                    step_header(
                        "3", "Inputs & Predict", "Enter hypothetical values to test"
                    )
                    ui.separator().classes("my-3")

                    # rebuilds the input fields whenever x checkboxes change
                    @ui.refreshable
                    def dynamic_input_section():
                        active_x = [col for col, cb in x_checkboxes.items() if cb.value]
                        prediction_inputs.clear()

                        if not active_x:
                            with ui.column().classes(
                                "w-full items-center py-12 opacity-50 gap-2"
                            ):
                                ui.icon("tune", size="36px")
                                ui.label(
                                    "Select features in Step 1 to enter values."
                                ).classes("text-base text-center")
                            return

                        with ui.column().classes("gap-4 w-full mt-2"):
                            for col in active_x:
                                prediction_inputs[col] = (
                                    ui.number(
                                        label=STAT_LABELS[col],
                                        value=0.0,
                                        format="%.2f",
                                    )
                                    .props("outlined")
                                    .classes("w-full text-base")
                                )

                            ui.button(
                                "Train & Predict",
                                icon="auto_graph",
                                on_click=execute_pipeline,
                            ).props("unelevated size=lg").classes(
                                "w-full mt-3 font-bold"
                            ).style(
                                f"background-color: {PrimaryDarkHex}; color: {SecondaryYellowHex};"
                            )

                    dynamic_input_section()

                    result_card = (
                        ui.card()
                        .classes("w-full mt-6 p-5 rounded-xl shadow-none border-l-4")
                        .style(
                            f"background-color: {PrimaryDarkHex}; color: white; "
                            f"border-left-color: {SecondaryYellowHex};"
                        )
                    )
                    result_card.set_visibility(False)
                    with result_card:
                        result_title = ui.label("").classes(
                            "text-sm uppercase tracking-wider opacity-80"
                        )
                        result_value = (
                            ui.label("")
                            .classes(
                                "font-display text-5xl font-bold leading-tight my-1"
                            )
                            .style(f"color: {SecondaryYellowHex};")
                        )
                        result_meta = ui.label("").classes("text-sm opacity-75")

