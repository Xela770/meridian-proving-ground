"""Run ledger: one SQLite file, append-only. Never delete runs; quarantine instead."""
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "runs.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, created_at TEXT, agent_name TEXT, suite_version TEXT,
  agent_model TEXT, judge_model TEXT, prompt_variant TEXT, cost_cap REAL,
  agent_cost REAL, judge_cost REAL, total_cost REAL, cost_simulated INTEGER,
  duration_seconds REAL, git_commit TEXT, cases_planned INTEGER, cases_returned INTEGER,
  status TEXT, bad_run_reason TEXT);
CREATE TABLE IF NOT EXISTS cases (
  run_id TEXT, case_id TEXT, input_hash TEXT, raw_output TEXT, latency_ms REAL,
  cost_usd REAL, input_tokens INTEGER, output_tokens INTEGER,
  PRIMARY KEY (run_id, case_id));
CREATE TABLE IF NOT EXISTS scores (
  run_id TEXT, case_id TEXT, metric_name TEXT, value REAL, judge_reason TEXT);
CREATE TABLE IF NOT EXISTS judge_usage (
  run_id TEXT, case_id TEXT, metric_name TEXT, input_tokens INTEGER, cache_read_tokens INTEGER,
  cache_write_tokens INTEGER, cost_usd REAL);
CREATE TABLE IF NOT EXISTS gates (
  run_id TEXT, gate_name TEXT, target_value TEXT, result_value REAL,
  passed_count INTEGER, total_count INTEGER, ci_low REAL, ci_high REAL, verdict TEXT);
"""


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=900)  # parallel runs wait their turn instead of failing
    con.executescript(SCHEMA)
    return con


def new_run_id(con: sqlite3.Connection, now: datetime) -> str:
    day = now.strftime("%Y-%m-%d")
    n = con.execute("SELECT COUNT(*) FROM runs WHERE run_id LIKE ?", (day + "-%",)).fetchone()[0]
    # runs started in parallel would read the same count: claim the id by creating its state folder (atomic)
    state = DB_PATH.parent / "agent_state"
    state.mkdir(parents=True, exist_ok=True)
    while True:
        n += 1
        rid = f"{day}-{n:02d}"
        if con.execute("SELECT 1 FROM runs WHERE run_id=?", (rid,)).fetchone():
            continue
        try:
            (state / rid).mkdir()
            return rid
        except FileExistsError:
            continue
