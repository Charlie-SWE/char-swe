from nicegui import ui, app
from src.components.Database import db
from src.components.Layout import frame, page_body, page_header


def init():
    @ui.page("/settings")
    def settings_page():
        frame(active="settings")

        with page_body():
            page_header("Settings", "Manage your application preferences.")

            ui.label("Account Details").classes("text-xl font-semibold")
            with ui.card().classes("w-full"):
                ui.label("Username").classes("text-sm text-gray-500")

                current_username = ui.label(
                    app.storage.user.get("username", "Unknown")).classes("text-lg font-semibold")


            def change_username():
                new_username = username_input.value.strip()

                if not new_username:
                    ui.notify("Please enter a username.", type="negative")
                    return

                if len(new_username) > 32:
                    ui.notify("Username must be 32 characters or fewer.", type="negative")
                    return

                database = db()
                cur = database.cursor()

                cur.execute(
                    "SELECT user_id FROM User WHERE user_name = :username",
                    {"username": new_username}
                )
                result = cur.fetchone()

                if result is not None and result[0] != app.storage.user["id"]:
                    ui.notify("That username is already taken.", type="negative")
                    database.close()
                    return

                cur.execute(
                    "UPDATE User SET user_name = :username WHERE user_id = :user_id",
                    {
                        "username": new_username,
                        "user_id": app.storage.user["id"]
                    }
                )
                database.commit()
                database.close()

                app.storage.user["username"] = new_username
                current_username.set_text(new_username)

                username_input.set_value("")

                ui.notify("Username updated successfully!", type="positive")

            with ui.card().classes("w-full"):
                ui.label("Change Username").classes("text-lg font-semibold")

                username_input = ui.input(
                    "New Username"
                ).classes("w-full")

                ui.button(
                    "Save Username",
                    on_click=change_username
                )

            ui.label("Appearance").classes("text-xl font-semibold")

            async def save_dark_mode(e):
                is_dark = str(e.value).lower()

                await ui.run_javascript(f"""
                    document.documentElement.dataset.theme = '{'dark' if is_dark == 'true' else 'light'}';
                    document.body.classList.toggle('dark-theme', {is_dark});
                    localStorage.setItem('gaffer-dark-mode', '{is_dark}');
                """)

            dark_mode_switch = ui.switch("Dark Mode", value=False)

            dark_mode_switch.on_value_change(save_dark_mode)

            async def load_saved_theme():
                saved_theme = await ui.run_javascript(
                    "localStorage.getItem('gaffer-dark-mode') === 'true'"
                )
                dark_mode_switch.set_value(saved_theme)

            ui.timer(0.5, load_saved_theme, once=True)

    
