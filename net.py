"""Cereri pe internet care au încredere și în certificatele din Windows, ca browserele.

Antivirusul (de ex. Kaspersky) verifică traficul și îl semnează cu certificatul lui, instalat în
Windows. Fără asta, Python refuză conexiunea la întâmplare. Verificarea rămâne mereu pornită.
"""

import ssl

import certifi
import requests
from requests.adapters import HTTPAdapter

CONTEXT = ssl.create_default_context()  # certificatele din Windows
CONTEXT.load_verify_locations(certifi.where())  # plus lista obișnuită din Python


class _SystemTrust(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, ssl_context=CONTEXT, **kwargs)


def session() -> requests.Session:
    s = requests.Session()
    s.mount("https://", _SystemTrust())
    return s


def get(url: str, **kwargs) -> requests.Response:
    with session() as s:
        return s.get(url, **kwargs)


def post(url: str, **kwargs) -> requests.Response:
    with session() as s:
        return s.post(url, **kwargs)
