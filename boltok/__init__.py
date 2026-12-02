"""Bolt-nyilvántartás. Új bolt felvétele: egy sor a BOLTOK listába + egy [boltok.<kod>] szekció a Secretsben.

Az eszközök Mira felé "<boltkód>__<eszköznév>" néven mennek (pl. kifli__search_products),
így több bolt azonos nevű eszközei sem ütköznek.
"""
from .alap import Bolt, hiba_leiras, tiltott
from .mcp_bolt import McpBolt

ELVALASZTO = "__"

BOLTOK: list[Bolt] = [
    McpBolt(
        kod="kifli",
        nev="Kifli.hu",
        url="https://mcp.kifli.hu/mcp/",
        fejlecek={"rhl-email": "email", "rhl-pass": "password"},
        leiras="Online szupermarket (élelmiszer, háztartás). Hivatalos MCP-szerver.",
    ),
    # Később pl.:
    # DmBolt(kod="dm", nev="dm.hu", ...),
    # McpBolt(kod="kutyatap", nev="…", url="…", fejlecek={…}),
]


def aktiv_boltok() -> list[Bolt]:
    return [b for b in BOLTOK if b.aktiv]


def bolt(kod: str) -> Bolt:
    return next(b for b in BOLTOK if b.kod == kod)


def szetbont(teljes_nev: str) -> tuple[Bolt, str]:
    kod, nev = teljes_nev.split(ELVALASZTO, 1)
    return bolt(kod), nev
