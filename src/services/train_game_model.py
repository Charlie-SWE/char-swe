import sqlite3
import pandas as pd

from ..xgboost.xgboost_model import XGBoostModel

DB_PATH = "data/gaffer.db"
FEATURE_COLS = [
    "is_home",
    "temp_max",
    "temp_min",
    "precip_in",
    "wind_mph",
    "top_scorer_last5_avg",
]
TARGET_COL = "team_score"


# builds the team-game dataset with weather and prior top scorer averages
def load_training_data(db_path: str) -> pd.DataFrame:
    with sqlite3.connect(db_path) as conn:
        team_games = pd.read_sql_query(
            """
            SELECT game_id, game_date, home_team_id AS team_id, home_score AS team_score,
                   1 AS is_home,
                   temp_max, temp_min, precip_in, wind_mph
            FROM Games
            WHERE home_score IS NOT NULL
              AND temp_max IS NOT NULL
              AND temp_min IS NOT NULL
              AND precip_in IS NOT NULL
              AND wind_mph IS NOT NULL

            UNION ALL

            SELECT game_id, game_date, away_team_id AS team_id, away_score AS team_score,
                   0 AS is_home,
                   temp_max, temp_min, precip_in, wind_mph
            FROM Games
            WHERE away_score IS NOT NULL
              AND temp_max IS NOT NULL
              AND temp_min IS NOT NULL
              AND precip_in IS NOT NULL
              AND wind_mph IS NOT NULL
            """,
            conn,
        )

        player_logs = pd.read_sql_query(
            """
            SELECT p.game_id, g.game_date, p.team_id, p.player_id, p.goals
            FROM PlayerGameStats p
            JOIN Games g ON p.game_id = g.game_id
            ORDER BY g.game_date ASC, p.game_id ASC
            """,
            conn,
        )

    player_logs = player_logs.sort_values(["team_id", "player_id", "game_date", "game_id"])
    grouped = player_logs.groupby(["team_id", "player_id"])["goals"]

    player_logs["prior_total_goals"] = grouped.transform(
        lambda s: s.cumsum().shift(1, fill_value=0)
    )
    player_logs["last5_avg_goals"] = grouped.transform(
        lambda s: s.shift(1).rolling(window=5, min_periods=1).mean()
    ).fillna(0.0)

    top_scorers = (
        player_logs.sort_values(
            ["team_id", "game_id", "prior_total_goals", "last5_avg_goals"],
            ascending=[True, True, False, False],
        )
        .drop_duplicates(subset=["team_id", "game_id"], keep="first")
        [["team_id", "game_id", "last5_avg_goals"]]
        .rename(columns={"last5_avg_goals": "top_scorer_last5_avg"})
    )

    df = team_games.merge(top_scorers, on=["team_id", "game_id"], how="left")
    df["top_scorer_last5_avg"] = df["top_scorer_last5_avg"].fillna(0.0)

    return df


# trains the model, logs test error, and saves the json file
def main():
    df = load_training_data(DB_PATH)
    print(f"Loaded {len(df)} team-game rows.")

    X = df[FEATURE_COLS]
    y = df[TARGET_COL]

    model = XGBoostModel(X, y)
    model.train_model()

    mse = model.test_model()
    print(f"Test MSE: {mse:.4f} (RMSE: {mse ** 0.5:.4f} goals)")

    model.save_model("team_score_weather_xgb.json")
    print("Model saved to team_score_weather_xgb.json")

    home_input = pd.DataFrame([{
        "is_home": 1,
        "temp_max": 68.0,
        "temp_min": 48.0,
        "precip_in": 0.05,
        "wind_mph": 12.0,
        "top_scorer_last5_avg": 0.8,
    }])
    away_input = pd.DataFrame([{
        "is_home": 0,
        "temp_max": 68.0,
        "temp_min": 48.0,
        "precip_in": 0.05,
        "wind_mph": 12.0,
        "top_scorer_last5_avg": 0.6,
    }])

    print(f"Predicted home score: {model.make_prediction(home_input):.2f}")
    print(f"Predicted away score: {model.make_prediction(away_input):.2f}")


if __name__ == "__main__":
    main()