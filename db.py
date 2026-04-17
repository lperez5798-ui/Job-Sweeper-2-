import os
import sqlite3
from contextlib import contextmanager

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, 'data', 'jobmatch.db')


def ensure_db() -> None:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                full_name TEXT DEFAULT '',
                target_roles TEXT DEFAULT '',
                skills TEXT DEFAULT '',
                years_experience TEXT DEFAULT '',
                preferred_locations TEXT DEFAULT '',
                work_modes TEXT DEFAULT '',
                industries TEXT DEFAULT '',
                salary_target TEXT DEFAULT '',
                keywords_include TEXT DEFAULT '',
                keywords_exclude TEXT DEFAULT ''
            )
            '''
        )
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                company TEXT NOT NULL,
                location TEXT DEFAULT '',
                source TEXT DEFAULT '',
                source_url TEXT DEFAULT '',
                apply_url TEXT DEFAULT '',
                status TEXT DEFAULT 'Interested',
                notes TEXT DEFAULT '',
                applied_on TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            '''
        )
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS company_targets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_name TEXT NOT NULL,
                careers_url TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            '''
        )
        cur = conn.execute('SELECT COUNT(*) FROM profile')
        count = cur.fetchone()[0]
        if count == 0:
            conn.execute('INSERT INTO profile (id) VALUES (1)')
        cur = conn.execute('SELECT COUNT(*) FROM company_targets')
        count = cur.fetchone()[0]
        if count == 0:
            conn.execute(
                'INSERT INTO company_targets (company_name, careers_url) VALUES (?, ?)',
                ('Deloitte', 'https://apply.deloitte.com/')
            )
        conn.commit()


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
