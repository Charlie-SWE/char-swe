create table IF NOT EXISTS User (
    user_name varchar(32),
    user_id int,
    pass varchar(256),

    primary key (user_id)
);

CREATE TABLE IF NOT EXISTS ChatSession (
    session_id int,
    user_id int,
    session_time DATETIME,

    primary key (session_id, user_id),
    FOREIGN KEY (user_id) REFERENCES User(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ChatMessage (
    message_id int,
    session_id int,
    user_id int,
    agent_type varchar(4),
    message_text varchar(2048),

    PRIMARY KEY (message_id, session_id, user_id),
    FOREIGN KEY (session_id, user_id) REFERENCES ChatSession(session_id, user_id) ON DELETE CASCADE
);

-- Custom names for chats
CREATE TABLE IF NOT EXISTS ChatName (
    session_id int,
    user_id int,
    name varchar(64) NOT NULL,

    PRIMARY KEY (session_id, user_id),
    FOREIGN KEY (session_id, user_id) REFERENCES ChatSession(session_id, user_id) ON DELETE CASCADE
);

-- Lineup Builder: team the page opens on for each user
CREATE TABLE IF NOT EXISTS LineupPreference (
    user_id int,
    team_id int NOT NULL,

    PRIMARY KEY (user_id),
    FOREIGN KEY (user_id) REFERENCES User(user_id) ON DELETE CASCADE
);

-- Lineup Builder: saved lineups (history). slots is JSON: {"slot index": "player key"}
CREATE TABLE IF NOT EXISTS SavedLineup (
    lineup_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id int NOT NULL,
    team_id int NOT NULL,
    name varchar(64) NOT NULL,
    formation varchar(16) NOT NULL,
    slots text NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,

    UNIQUE (user_id, team_id, name),
    FOREIGN KEY (user_id) REFERENCES User(user_id) ON DELETE CASCADE
);
