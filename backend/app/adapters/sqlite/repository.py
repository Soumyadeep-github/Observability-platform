"""SQLite implementation of StateRepository: a JSON state document plus publications and history tables."""
import json
import sqlite3
from contextlib import closing, contextmanager


class SqliteRepository:
    def __init__(self, path, seed):
        self.path = str(path)
        self.seed = seed
        with closing(self._connect()) as conn, conn:
            conn.executescript("""
              CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), document TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS publications (event_id TEXT PRIMARY KEY, payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL);
            """)
            conn.execute("INSERT OR IGNORE INTO state VALUES (1, ?)", (json.dumps(seed),))

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _read(self, conn):
        state = json.loads(conn.execute("SELECT document FROM state WHERE id=1").fetchone()[0])
        # Add explicit fixture scope to pre-existing demo stores, retaining triage state.
        definitions = {i['id']: i for i in self.seed['incidents']}
        for incident in state['incidents']:
            scope = definitions.get(incident['id'], {}).get('column')
            if scope and 'column' not in incident:
                incident['column'] = scope
        return state

    @contextmanager
    def transaction(self):
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            yield _Transaction(conn, self)

    def load_state(self):
        with closing(self._connect()) as conn:
            return self._read(conn)

    def history(self, limit):
        with closing(self._connect()) as conn:
            return [{"id": r["id"], "kind": r["kind"], "data": json.loads(r["payload"])}
                    for r in conn.execute("SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,))]

    def ping(self):
        with closing(self._connect()) as conn:
            conn.execute("SELECT 1 FROM state").fetchone()


class _Transaction:
    def __init__(self, conn, repository):
        self.conn = conn
        self.repository = repository

    def load_state(self):
        return self.repository._read(self.conn)

    def save_state(self, state):
        self.conn.execute("UPDATE state SET document=? WHERE id=1", (json.dumps(state),))

    def find_publication(self, event_id):
        row = self.conn.execute("SELECT payload FROM publications WHERE event_id=?", (event_id,)).fetchone()
        return row["payload"] if row else None

    def add_publication(self, event_id, canonical):
        self.conn.execute("INSERT INTO publications VALUES (?, ?)", (event_id, canonical))

    def add_history(self, kind, payload):
        self.conn.execute("INSERT INTO history(kind, payload) VALUES (?, ?)", (kind, json.dumps(payload, sort_keys=True)))

    def reset(self):
        self.save_state(self.repository.seed)
        self.conn.execute("DELETE FROM publications")
        self.conn.execute("DELETE FROM history")
