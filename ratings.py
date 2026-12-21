"""Rating Google pentru furnizori (opțional).

Funcționează doar dacă în .env există GOOGLE_PLACES_API_KEY=... (Google Places API).
Fără cheie, coloana „Rating Google" nu apare. Un rating găsit se păstrează 30 de zile,
ca să nu plătim de mai multe ori pentru același furnizor.
"""

from __future__ import annotations

import os

import requests

import net
import settings
import storage

PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
COUNTRIES = {"RO": "România", "HU": "Ungaria", "PL": "Polonia", "DE": "Germania", "AT": "Austria",
             "IT": "Italia", "CZ": "Cehia", "SK": "Slovacia", "BG": "Bulgaria"}


def enabled() -> bool:
    return bool(os.environ.get("GOOGLE_PLACES_API_KEY"))


def _lookup(seller: str, country: str) -> tuple[float | None, int | None]:
    r = net.post(
        PLACES_URL,
        headers={"X-Goog-Api-Key": os.environ["GOOGLE_PLACES_API_KEY"],
                 "X-Goog-FieldMask": "places.rating,places.userRatingCount"},
        json={"textQuery": f"{seller} {COUNTRIES.get(country, country)}".strip(),
              "maxResultCount": 1, "languageCode": "ro"},
        timeout=10,
    )
    r.raise_for_status()
    places = r.json().get("places") or []
    if not places:
        return None, None
    return places[0].get("rating"), places[0].get("userRatingCount")


def add_ratings(rows: list[dict]) -> None:
    """Completează „rating" pentru primii furnizori din listă (deja ordonată)."""
    if not enabled():
        return
    for row in rows[: settings.RATING_TOP_N]:
        found = storage.saved_rating(row["seller"])
        if found is None:
            try:
                found = _lookup(row["seller"], row["country"])
            except requests.RequestException:
                continue  # fără rating, nu e o problemă
            storage.save_rating(row["seller"], *found)
        rating, count = found
        if rating:
            row["rating"] = f"{rating:.1f} ★ ({count or 0})"
