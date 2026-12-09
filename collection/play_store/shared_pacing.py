"""One request schedule and rate-limit cooldown shared by collector processes."""
from pathlib import Path
from contextlib import closing
import sqlite3
import time


class SharedPacer:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('''CREATE TABLE IF NOT EXISTS pacing(
                id INTEGER PRIMARY KEY CHECK(id=1), next_request REAL,
                next_search REAL, blocked_until REAL, interval REAL)''')
            db.execute('''INSERT OR IGNORE INTO pacing
                       (id,next_request,next_search,blocked_until,interval) VALUES (1,0,0,0,0.5)''')
            columns = {row[1] for row in db.execute('PRAGMA table_info(pacing)')}
            for name, definition in [('successes', 'INTEGER DEFAULT 0'),
                                     ('last_adjustment', 'REAL DEFAULT 0')]:
                if name not in columns:
                    db.execute(f'ALTER TABLE pacing ADD COLUMN {name} {definition}')
            db.execute('''CREATE TABLE IF NOT EXISTS pacing_events(
                at REAL, event TEXT, interval REAL, blocked_until REAL)''')

    def try_acquire(self, is_search=False, at=None):
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            current = time.time() if at is None else at
            next_request, next_search, blocked_until, interval = db.execute(
                'SELECT next_request,next_search,blocked_until,interval FROM pacing WHERE id=1').fetchone()
            delay = max(next_request, blocked_until, next_search if is_search else 0) - current
            if delay <= 0:
                db.execute('UPDATE pacing SET next_request=?,next_search=? WHERE id=1',
                           (current + interval, current + max(1.5, interval) if is_search else next_search))
                return 0
            return delay

    def wait(self, is_search=False):
        while True:
            delay = self.try_acquire(is_search)
            if delay <= 0:
                return
            time.sleep(min(delay, 1.0))

    def cooldown(self, seconds, at=None):
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            current = time.time() if at is None else at
            db.execute('''UPDATE pacing SET blocked_until=MAX(blocked_until,?),
                       interval=MIN(8,interval*2),successes=0,last_adjustment=? WHERE id=1''',
                       (current + max(120, seconds), current))
            interval, blocked = db.execute('SELECT interval,blocked_until FROM pacing WHERE id=1').fetchone()
            db.execute('INSERT INTO pacing_events VALUES (?,?,?,?)', (current, 'backoff', interval, blocked))

    def success(self, at=None):
        """Recover gradually after 30 successful responses and two quiet minutes."""
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            current = time.time() if at is None else at
            interval, blocked, successes, adjusted = db.execute(
                'SELECT interval,blocked_until,successes,last_adjustment FROM pacing WHERE id=1').fetchone()
            if current < blocked:
                return
            successes += 1
            if interval > 0.5 and successes >= 30 and current-max(adjusted, blocked) >= 120:
                interval = max(0.5, interval*0.75)
                db.execute('''UPDATE pacing SET interval=?,successes=0,last_adjustment=?,
                           next_request=MIN(next_request,?) WHERE id=1''',
                           (interval, current, current+interval))
                db.execute('INSERT INTO pacing_events VALUES (?,?,?,?)', (current, 'recovery', interval, blocked))
            else:
                db.execute('UPDATE pacing SET successes=? WHERE id=1', (successes,))
