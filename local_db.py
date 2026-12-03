"""Local SQLite backend for the PIH judge portal.

Replaces the Databricks SQL warehouse when ``DB_BACKEND=sqlite`` is set.
The Streamlit app writes Databricks-flavoured SQL (``{schema}.table`` names,
``current_timestamp()``, ``MERGE INTO``, ``USING DELTA``). ``run_query`` translates
those statements to SQLite so the rest of the app is unchanged.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd

APP_ROOT = Path(__file__).resolve().parent
DEFAULT_DB_PATH = APP_ROOT / "local_data" / "pih_local.db"

# Schema prefix the app puts in front of every table (e.g. "sandbox.ai_eval_judge_portal.").
_SCHEMA_PREFIX_RE = re.compile(r"\b[A-Za-z_][\w]*\.[A-Za-z_][\w]*\.(?=[A-Za-z_])")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS submissions (
    submission_id TEXT PRIMARY KEY,
    project_name TEXT,
    submitter_name TEXT,
    submitter_email TEXT,
    submission_url TEXT,
    video_url TEXT,
    description TEXT,
    submission_json TEXT,
    correct_answers_json TEXT,
    correctness_score REAL,
    correctness_summary TEXT,
    screenshots_json TEXT,
    ai_score REAL,
    ai_summary TEXT,
    status TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS judges (
    judge_email TEXT PRIMARY KEY,
    password TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS judge_allocations (
    allocation_id TEXT PRIMARY KEY,
    judge_email TEXT,
    submission_id TEXT,
    created_at TEXT,
    UNIQUE (judge_email, submission_id)
);
CREATE TABLE IF NOT EXISTS judge_scores (
    score_id TEXT PRIMARY KEY,
    submission_id TEXT,
    judge_email TEXT,
    accuracy REAL,
    completeness REAL,
    presentation REAL,
    business_impact REAL,
    technical_quality REAL,
    total_score REAL,
    comments TEXT,
    updated_at TEXT,
    UNIQUE (submission_id, judge_email)
);
CREATE TABLE IF NOT EXISTS judge_logins (
    judge_email TEXT PRIMARY KEY,
    login_count INTEGER,
    first_login_at TEXT,
    last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS app_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT,
    updated_at TEXT
);
"""

_lock = threading.Lock()
_conn: Optional[sqlite3.Connection] = None
_conn_path: Optional[str] = None


def db_path() -> Path:
    configured = os.getenv("LOCAL_DB_PATH", "").strip()
    return Path(configured) if configured else DEFAULT_DB_PATH


def _connect() -> sqlite3.Connection:
    global _conn, _conn_path
    path = str(db_path())
    if _conn is None or _conn_path != path:
        if _conn is not None:
            _conn.close()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(path, check_same_thread=False)
        _conn.executescript(SCHEMA_SQL)
        _conn.commit()
        _conn_path = path
    return _conn


def _translate(query: str) -> str:
    """Rewrite Databricks-only SQL syntax into SQLite."""
    sql = _SCHEMA_PREFIX_RE.sub("", query)
    sql = re.sub(r"\bcurrent_timestamp\(\)", "CURRENT_TIMESTAMP", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bUSING\s+DELTA\b", "", sql, flags=re.IGNORECASE)
    # SQLite gives STRING/BIGINT/TIMESTAMP numeric affinity, which would turn the
    # password "123" into an integer. Map them to TEXT/INTEGER explicitly.
    sql = re.sub(r"\bSTRING\b", "TEXT", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bBIGINT\b", "INTEGER", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bTIMESTAMP\b", "TEXT", sql, flags=re.IGNORECASE)
    return sql


def _rows_to_frame(cursor: sqlite3.Cursor) -> pd.DataFrame:
    columns = [column[0] for column in cursor.description]
    return pd.DataFrame(cursor.fetchall(), columns=columns)


def _upsert_judge_score(conn, params: Dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO judge_scores (
            score_id, submission_id, judge_email, accuracy, completeness,
            presentation, business_impact, technical_quality, total_score,
            comments, updated_at
        ) VALUES (
            :score_id, :submission_id, lower(:judge_email), :accuracy, :completeness,
            :presentation, :business_impact, :technical_quality, :total_score,
            :comments, CURRENT_TIMESTAMP
        )
        ON CONFLICT (submission_id, judge_email) DO UPDATE SET
            accuracy = excluded.accuracy,
            completeness = excluded.completeness,
            presentation = excluded.presentation,
            business_impact = excluded.business_impact,
            technical_quality = excluded.technical_quality,
            total_score = excluded.total_score,
            comments = excluded.comments,
            updated_at = CURRENT_TIMESTAMP
        """,
        params,
    )


def _upsert_app_setting(conn, params: Dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO app_settings (setting_key, setting_value, updated_at)
        VALUES (:setting_key, :setting_value, CURRENT_TIMESTAMP)
        ON CONFLICT (setting_key) DO UPDATE SET
            setting_value = excluded.setting_value,
            updated_at = CURRENT_TIMESTAMP
        """,
        params,
    )


def _upsert_judge_login(conn, params: Dict[str, Any]) -> None:
    email = str(params["judge_email"]).strip().lower()
    conn.execute(
        """
        INSERT INTO judge_logins (judge_email, login_count, first_login_at, last_login_at)
        VALUES (:email, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        ON CONFLICT (judge_email) DO UPDATE SET
            login_count = COALESCE(judge_logins.login_count, 0) + 1,
            last_login_at = CURRENT_TIMESTAMP
        """,
        {"email": email},
    )


# MERGE statements the app issues, keyed by target table. Each handler receives the
# bound parameters and performs the equivalent upsert.
_MERGE_HANDLERS = {
    "judge_scores": _upsert_judge_score,
    "app_settings": _upsert_app_setting,
    "judge_logins": _upsert_judge_login,
}


def run_query(query: str, parameters: Optional[Dict[str, Any]] = None, fetch: bool = False):
    """Execute one app statement against the local database.

    Returns a DataFrame when ``fetch`` is True, otherwise None.
    Duplicate-key errors are re-raised with the word "duplicate" in the message, since
    the app's error handling checks for that text (Databricks used different wording).
    """
    params = dict(parameters or {})
    sql = _translate(query)

    with _lock:
        conn = _connect()
        try:
            merge = re.match(r"\s*MERGE\s+INTO\s+(\w+)", sql, flags=re.IGNORECASE)
            if merge:
                handler = _MERGE_HANDLERS.get(merge.group(1).lower())
                if handler is None:
                    raise NotImplementedError(f"No local handler for MERGE into {merge.group(1)}")
                handler(conn, params)
                conn.commit()
                return None

            cursor = conn.execute(sql, params)
            if fetch:
                result = _rows_to_frame(cursor)
                conn.commit()
                return result
            conn.commit()
            return None
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            raise RuntimeError(f"duplicate key: {exc}") from exc
        except Exception:
            conn.rollback()
            raise
