"""Recept beolvasása PDF-ből vagy képből (fotó, szkennelt oldal, képernyőkép) – Claude-dal.

Kimenet: receptek listája (egy fájlban több recept is lehet), a receptek_db mezőivel.
Kézírásnál jobb a Sonnet: Secretsben IMPORT_MODEL = "claude-sonnet-5-5".
"""
import base64
import mimetypes

import anthropic
import streamlit as st

import receptek_db

ALAP_MODELL = "claude-haiku-5-5"

RECEPT_SEMA = {
    "type": "object",
    "properties": {
        "cim": {"type": "string"},
        "kategoria": {"type": "string", "enum": receptek_db.KATEGORIAK},
        "leiras": {"type": "string", "description": "1-2 mondatos rövid leírás"},
        "adag": {"type": ["integer", "null"], "description": "hány személyre/adagra"},
        "ido_perc": {"type": ["integer", "null"], "description": "teljes elkészítési idő percben (becsülheted)"},
        "hozzavalok": {"type": "array", "items": {"type": "object", "properties": {
            "nev": {"type": "string"}, "mennyiseg": {"type": "string", "description": "pl. '50 dkg', '2 ek', 'ízlés szerint'"}},
            "required": ["nev"]}},
        "lepesek": {"type": "array", "items": {"type": "string"}, "description": "elkészítés lépésenként"},
        "cimkek": {"type": "array", "items": {"type": "string"},
                   "description": "pl. leves, főétel, sütemény, vegetáriánus, gyors, ünnepi"},
        "jegyzet": {"type": "string", "description": "tippek, változatok, kézírásos megjegyzések"},
    },
    "required": ["cim", "kategoria", "hozzavalok", "lepesek"],
}

ESZKOZ = {
    "name": "receptek_rogzitese",
    "description": "A dokumentumban talált recept(ek) rögzítése strukturáltan.",
    "input_schema": {"type": "object", "properties": {
        "receptek": {"type": "array", "items": RECEPT_SEMA}}, "required": ["receptek"]},
}

UTASITAS = """KÖTELEZŐEN a receptek_rogzitese eszközt hívd meg. Olvasd ki a recepteket ebből a dokumentumból vagy képből, és rögzítsd a receptek_rogzitese eszközzel.
- Magyarul rögzíts; ha idegen nyelvű, fordítsd le, a mértékegységeket hagyd meg.
- A hozzávalókat egyenként, mennyiséggel együtt add meg; a lépéseket a forrás sorrendjében.
- Kézírásnál, ha valami olvashatatlan, írj [?]-t, és a jegyzetben jelezd.
- Ha az idő vagy az adag nincs megadva, becsüld meg, és a jegyzetben írd: „becsült”.
- Ne találj ki hozzávalót vagy lépést, ami nincs a forrásban.
- Ha a képen étel látszik, de recept nincs, adj egy receptet a cim mezőben az étel nevével, és a jegyzetben írd: „csak fotó alapján”."""


def _blokk(adat: bytes, fajlnev: str) -> dict:
    tipus = mimetypes.guess_type(fajlnev)[0] or ""
    if tipus == "application/pdf" or fajlnev.lower().endswith(".pdf"):
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                "data": base64.b64encode(adat).decode()}}
    kep, tipus = receptek_db.kep_kicsinyit(adat, max_px=1800, minoseg=88)
    return {"type": "image", "source": {"type": "base64", "media_type": tipus,
                                        "data": base64.b64encode(kep).decode()}}


def beolvas(fajlok: list[tuple[bytes, str]], megjegyzes: str = "") -> list[dict]:
    """fajlok: [(bájtok, fájlnév)] – pl. egy recept több oldala. Visszaad: receptek listája."""
    tartalom = [_blokk(adat, nev) for adat, nev in fajlok]
    szoveg = UTASITAS + (f"\n\nA felhasználó megjegyzése: {megjegyzes}" if megjegyzes else "")
    tartalom.append({"type": "text", "text": szoveg})
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    resp = client.messages.create(
        model=st.secrets.get("IMPORT_MODEL", ALAP_MODELL),
        max_tokens=8000,
        tools=[ESZKOZ],
        tool_choice={"type": "auto"},  # kényszerített eszköz nem fér össze a gondolkodással
        messages=[{"role": "user", "content": tartalom}],
    )
    for b in resp.content:
        if b.type == "tool_use" and b.name == ESZKOZ["name"]:
            return list(b.input.get("receptek") or [])
    return []
