import os
from pathlib import Path

# Make sure our current directory is our home directory, this would have fixed a lot of my bugs with setting up the server haha
# This line also needs to be before the imports so that the .nicegui folder isn't in my root directory!!!
# basically, dont move this line!
os.chdir(Path(__file__).resolve().parent)

import threading
from nicegui import app, ui
from fastapi import Request
from fastapi.responses import RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

from src.components.Colors import load_css
from src.components.Env import STORAGE_SECRET

from pages import (
    account,
    landing,
    calendar,
    settings,
    chat,
    view_data,
    roster,
    weather,
    xgboost,
    previous_matches,
    lineup_builder,
)

from src.tools.init_db import init_db

# USER AUTHENTICATION
# If a user is not logged in, they will be redirected to /login

# Non-authenticated users should be able to access these pages
public_routes = {"/favicon.ico", "/login", "/register", "/"}

# Non-authenticated users should be able to access paths with these prefixes
# (/assets holds the static CSS used by the shared layout, including on /login)
public_prefixes = ("/_nicegui", "/assets")


@app.add_middleware
class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if (
            app.storage.user.get("authenticated")
            or path in public_routes
            or path.startswith(public_prefixes)
        ):
            return await call_next(request)
        return RedirectResponse(f"/login?redirect_to={path}")


# Initialize Database
init_db()


def main():
    # Imports all of the CSS
    load_css()

    # Loads all of the pages
    landing.init()
    calendar.init()
    settings.init()
    chat.init()
    view_data.init()
    roster.init()
    weather.init()
    previous_matches.init()
    xgboost.init()
    lineup_builder.init()
    account.init()
    app.add_static_files("/assets", "assets")

    # Loads the favicon
    ui.run(
        favicon="favicon.svg", title="Gaffer", storage_secret=STORAGE_SECRET, port=1976
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
