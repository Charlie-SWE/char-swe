import sqlite3
import pandas as pd
import xgboost as xgb
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_squared_error

filepath = "../../data/gaffer.db"


def db_query(x_cols: str, y_col: str) -> pd.DataFrame:
    query = f"SELECT {x_cols}, {y_col} FROM PlayerGameStats"

    with sqlite3.connect(filepath) as conn:
        df = pd.read_sql_query(query, conn)

    return df


class XGBoostModel:
    def __init__(self, X: pd.DataFrame, y: pd.Series):
        self.X = X
        self.y = y
        self.model = xgb.XGBRegressor(
            objective="reg:squarederror", n_estimators=100, learning_rate=0.1
        )

        self.X_train, self.X_test, self.y_train, self.y_test = train_test_split(
            self.X, self.y, test_size=0.2, random_state=42
        )

    def train_model(self):
        self.model.fit(self.X_train, self.y_train)

    def test_model(self) -> float:
        predictions = self.model.predict(self.X_test)
        mse = mean_squared_error(self.y_test, predictions)
        return mse

    def make_prediction(self, input_features: pd.DataFrame):
        prediction_array = self.model.predict(input_features)
        return float(prediction_array[0])

    def save_model(self, filepath: str = "player_goals_xgb.json"):
        self.model.save_model(filepath)


from datetime import date

DB_PATH = "data/gaffer.db"
GAME_MODEL_PATH = "team_score_weather_xgb.json"

_game_model = None


# loads the saved model once and caches it
def _get_game_model() -> xgb.XGBRegressor:
    global _game_model
    if _game_model is None:

        # Saves the model after it loads so that we don't accidentally clear the model
        model = xgb.XGBRegressor()
        model.load_model(GAME_MODEL_PATH)
        _game_model = model

    return _game_model


# looks up a team id by name with a partial fallback
def _find_team_id(conn: sqlite3.Connection, team_name: str) -> int | None:
    cur = conn.cursor()
    cur.execute(
        "SELECT team_id FROM Teams WHERE lower(team_name) = lower(?) LIMIT 1",
        (team_name,),
    )
    row = cur.fetchone()
    if row:
        return row[0]

    cleaned = team_name.replace("St.", "State").strip()
    cur.execute(
        "SELECT team_id FROM Teams WHERE lower(team_name) LIKE lower(?) LIMIT 1",
        (f"%{cleaned}%",),
    )
    row = cur.fetchone()
    return row[0] if row else None


# gets the last 5 game goal average for a team's top scorer before a given date
def _get_top_scorer_last5(
    conn: sqlite3.Connection, team_id: int | None, before_date: str
) -> float:
    if team_id is None:
        return 0.0

    cur = conn.cursor()
    cur.execute(
        """
        SELECT p.player_id
        FROM PlayerGameStats p
        JOIN Games g ON p.game_id = g.game_id
        WHERE p.team_id = ? AND g.game_date < ?
        GROUP BY p.player_id
        ORDER BY SUM(p.goals) DESC
        LIMIT 1
        """,
        (team_id, before_date),
    )
    row = cur.fetchone()
    if not row:
        return 0.0

    cur.execute(
        """
        SELECT AVG(goals) FROM (
            SELECT p.goals
            FROM PlayerGameStats p
            JOIN Games g ON p.game_id = g.game_id
            WHERE p.team_id = ? AND p.player_id = ? AND g.game_date < ?
            ORDER BY g.game_date DESC, g.game_id DESC
            LIMIT 5
        )
        """,
        (team_id, row[0], before_date),
    )
    avg = cur.fetchone()[0]
    return float(avg) if avg is not None else 0.0


# predicts both team scores for a matchup using weather and top scorer form
def predict_match_score(
    our_team: str,
    opponent: str,
    is_home: bool,
    game_date: date | str,
    weather: dict | None,
) -> tuple[float, float] | None:
    if not weather or any(
        weather.get(k) is None
        for k in ("max_temp", "min_temp", "precipitation", "wind_speed")
    ):
        return None

    date_str = (
        game_date.isoformat() if hasattr(game_date, "isoformat") else str(game_date)
    )

    with sqlite3.connect(DB_PATH) as conn:
        our_id = _find_team_id(conn, our_team)
        opp_id = _find_team_id(conn, opponent)
        our_avg = _get_top_scorer_last5(conn, our_id, date_str)
        opp_avg = _get_top_scorer_last5(conn, opp_id, date_str)

    base_weather = {
        "temp_max": float(weather["max_temp"]),
        "temp_min": float(weather["min_temp"]),
        "precip_in": float(weather["precipitation"]),
        "wind_mph": float(weather["wind_speed"]),
    }

    features = pd.DataFrame(
        [
            {
                "is_home": 1 if is_home else 0,
                **base_weather,
                "top_scorer_last5_avg": our_avg,
            },
            {
                "is_home": 0 if is_home else 1,
                **base_weather,
                "top_scorer_last5_avg": opp_avg,
            },
        ]
    )

    preds = _get_game_model().predict(features)
    our_pred = max(0.0, float(preds[0]))
    opp_pred = max(0.0, float(preds[1]))
    return round(our_pred, 2), round(opp_pred, 2)