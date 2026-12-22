"""Istoricul căutărilor, rezultate reutilizabile și ratinguri, într-un fișier SQLite (cautari.db)."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import settings
from prices import plain

DB_PATH = Path(__file__).resolve().parent / "cautari.db"


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    """Deschide baza de date, salvează modificările la final și o închide."""
    con = sqlite3.connect(DB_PATH)
    try:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS chats(
                id TEXT PRIMARY KEY, title TEXT, updated_at TEXT, messages TEXT);
            CREATE TABLE IF NOT EXISTS results(
                key TEXT PRIMARY KEY, created_at TEXT, payload TEXT);
            CREATE TABLE IF NOT EXISTS ratings(
                seller TEXT PRIMARY KEY, rating REAL, count INTEGER, fetched_at TEXT);
            """
        )
        with con:
            yield con
    finally:
        con.close()


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# --- Conversații (lista din stânga) -----------------------------------------


def save_chat(chat_id: str, title: str, messages: list[dict]) -> None:
    with _db() as con:
        con.execute("INSERT OR REPLACE INTO chats VALUES(?,?,?,?)",
                    (chat_id, title, now(), json.dumps(messages, ensure_ascii=False)))


def recent_chats(limit: int = 40) -> list[tuple[str, str]]:
    with _db() as con:
        return con.execute("SELECT id, title FROM chats ORDER BY updated_at DESC LIMIT ?",
                           (limit,)).fetchall()


def load_chat(chat_id: str) -> list[dict]:
    with _db() as con:
        row = con.execute("SELECT messages FROM chats WHERE id=?", (chat_id,)).fetchone()
    return json.loads(row[0]) if row else []


def delete_chat(chat_id: str) -> None:
    with _db() as con:
        con.execute("DELETE FROM chats WHERE id=?", (chat_id,))


# --- Rezultate reutilizabile (aceeași căutare azi = fără cost) ---------------


def request_key(req: dict) -> str:
    """Aceeași cerere scrisă cu sau fără diacritice dă aceeași cheie."""
    specs = sorted(f"{plain(s['name'])}={plain(s['value'])}" for s in req.get("specs", []))
    parts = [plain(req.get("product", "")), *specs, str(req.get("quantity")),
             plain(req.get("unit", "")), str(req.get("deadline_days") or 0), req.get("regions", ""),
             "toate"]  # se caută toate regiunile; rezultatele vechi, doar din România, nu se refolosesc
    return "|".join(parts)


def recent_result(req: dict, ai: str = "Groq") -> dict | None:
    """Rezultatul salvat. Unul făcut cu AI-ul gratuit nu ține loc de o căutare cu Claude."""
    limit = dt.datetime.now() - dt.timedelta(hours=settings.REUSE_RESULTS_HOURS)
    with _db() as con:
        row = con.execute("SELECT created_at, payload FROM results WHERE key=?",
                          (request_key(req),)).fetchone()
    if not row or dt.datetime.fromisoformat(row[0]) < limit:
        return None
    payload = json.loads(row[1])
    if ai == "Claude" and "Claude" not in (payload.get("ai") or []):
        return None
    return {**payload, "saved_at": row[0]}


def save_result(req: dict, payload: dict) -> None:
    with _db() as con:
        con.execute("INSERT OR REPLACE INTO results VALUES(?,?,?)",
                    (request_key(req), now(), json.dumps(payload, ensure_ascii=False)))


def add_to_result(req: dict, **fields) -> None:
    """Completează un rezultat salvat, fără să-i schimbe data (prețurile rămân la fel de vechi)."""
    with _db() as con:
        row = con.execute("SELECT payload FROM results WHERE key=?", (request_key(req),)).fetchone()
        if row:
            con.execute("UPDATE results SET payload=? WHERE key=?",
                        (json.dumps({**json.loads(row[0]), **fields}, ensure_ascii=False),
                         request_key(req)))


def past_suppliers(req: dict) -> list[dict]:
    """Furnizorii cu telefon verificat, găsiți înainte pentru același produs."""
    start = plain(req["product"]) + "|"
    with _db() as con:
        rows = con.execute("SELECT payload FROM results WHERE substr(key, 1, ?) = ? "
                           "ORDER BY created_at DESC", (len(start), start)).fetchall()
    out: dict[str, dict] = {}
    for (payload,) in rows:
        for s in json.loads(payload).get("suppliers") or []:
            if s.get("phone_status") == "Verificat":
                out.setdefault(plain(s["seller"]), s)
    return list(out.values())


# --- Ratinguri Google păstrate 30 de zile ------------------------------------


def saved_rating(seller: str) -> tuple[float | None, int | None] | None:
    limit = dt.datetime.now() - dt.timedelta(days=settings.RATING_KEEP_DAYS)
    with _db() as con:
        row = con.execute("SELECT rating, count, fetched_at FROM ratings WHERE seller=?",
                          (plain(seller),)).fetchone()
    if not row or dt.datetime.fromisoformat(row[2]) < limit:
        return None
    return row[0], row[1]


def save_rating(seller: str, rating: float | None, count: int | None) -> None:
    with _db() as con:
        con.execute("INSERT OR REPLACE INTO ratings VALUES(?,?,?,?)",
                    (plain(seller), rating, count, now()))
