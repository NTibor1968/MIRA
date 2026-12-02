"""Közös bolt-felület. Minden webshop (Kifli, dm, kutyatáp-bolt …) ezt valósítja meg.

Egy bolt eszközöket (tool) ad Mirának. Hogy a bolt hogyan éri el a webshopot
(MCP-szerver, hivatalos API, később böngésző), az a bolt saját dolga.
"""
from abc import ABC, abstractmethod

import streamlit as st

# Ezeket az eszközöket Mira SOHA nem hívhatja (véglegesítés, fizetés) – minden boltra érvényes.
TILTOTT_KULCSSZAVAK = ("checkout", "submit", "pay", "place_order", "create_order", "confirm_order")


def tiltott(eszkoz_nev: str) -> bool:
    n = eszkoz_nev.lower()
    return any(k in n for k in TILTOTT_KULCSSZAVAK)


class Bolt(ABC):
    kod: str  # rövid azonosító, pl. "kifli" – ez kerül az eszköznevek elé és a Secrets-szekció neve
    nev: str  # megjelenített név, pl. "Kifli.hu"
    leiras: str = ""  # Mirának szóló rövid tudnivaló a boltról

    @property
    def beallitas(self) -> dict:
        """A bolt Secrets-szekciója: [boltok.<kod>]"""
        return dict(st.secrets.get("boltok", {}).get(self.kod, {}))

    @property
    def aktiv(self) -> bool:
        return bool(self.beallitas)

    @abstractmethod
    def eszkozok(self) -> list[dict]:
        """Eszközök Claude-formátumban: {name, description, input_schema} – előtag nélkül."""

    @abstractmethod
    def hiv(self, nev: str, args: dict) -> tuple[bool, str]:
        """Eszköz hívása. Visszaad: (hiba-e, szöveges eredmény)."""
