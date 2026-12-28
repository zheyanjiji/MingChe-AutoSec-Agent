CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, timeout INTEGER);
        INSERT OR IGNORE INTO settings VALUES(1,30);
        CREATE TABLE IF NOT EXISTS runs(
          id TEXT PRIMARY KEY, name TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
          status TEXT, summary TEXT, checks TEXT, message TEXT);
        CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY, run_id TEXT, stage TEXT, message TEXT,
          at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS stream ON events(run_id,id);
