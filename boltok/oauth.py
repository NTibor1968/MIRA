"""OAuth 2.1 (PKCE + dinamikus kliensregisztráció) MCP-szerverekhez, pl. Kifli.

Folyamat: felderítés (.well-known) → kliens regisztrálása → bejelentkezési link →
a bolt visszairányít az appba ?code=…&state=… paraméterekkel → token csere → frissítés.

A tokenek most a szerver memóriájában vannak (st.cache_resource): az app újraindítása
után újra be kell jelentkezni. Később Supabase-be kerülnek.
"""
import base64
import hashlib
import secrets as pysecrets
import time
from urllib.parse import urlencode, urlsplit

import streamlit as st

try:
    import httpx
except ImportError:  # az mcp 2.x a httpx2-t hozza
    import httpx2 as httpx


@st.cache_resource
def _tar() -> dict:
    """Folyamat-szintű tár: {boltkód: {...}} és függő bejelentkezések {state: (boltkód, verifier)}."""
    return {"boltok": {}, "fuggo": {}}


def app_url() -> str:
    url = st.secrets.get("APP_URL") or getattr(getattr(st, "context", None), "url", "") or ""
    return url.split("?")[0].rstrip("/") + "/"


class OAuthKezelo:
    def __init__(self, bolt_kod: str, mcp_url: str, kliens_nev: str = "MIRA"):
        self.kod, self.mcp_url, self.kliens_nev = bolt_kod, mcp_url.rstrip("/"), kliens_nev

    @property
    def _allapot(self) -> dict:
        return _tar()["boltok"].setdefault(self.kod, {})

    # ---------- felderítés és regisztráció ----------
    def _meta(self) -> dict:
        a = self._allapot
        if "meta" not in a:
            u = urlsplit(self.mcp_url)
            prm = httpx.get(f"{u.scheme}://{u.netloc}/.well-known/oauth-protected-resource{u.path}", timeout=20)
            prm.raise_for_status()
            prm = prm.json()
            as_url = prm["authorization_servers"][0].rstrip("/")
            asm = httpx.get(f"{as_url}/.well-known/oauth-authorization-server", timeout=20)
            if asm.status_code >= 400:
                asm = httpx.get(f"{as_url}/.well-known/openid-configuration", timeout=20)
            asm.raise_for_status()
            a["meta"] = {**asm.json(),
                         "_resource": prm.get("resource", self.mcp_url),
                         "_scope": " ".join(prm.get("scopes_supported") or [])}
        return a["meta"]

    def _kliens(self) -> dict:
        a = self._allapot
        redirect = app_url()
        if a.get("kliens", {}).get("redirect") != redirect:
            r = httpx.post(self._meta()["registration_endpoint"], json={
                "client_name": self.kliens_nev,
                "redirect_uris": [redirect],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            }, timeout=20)
            if r.status_code >= 400:
                raise RuntimeError(f"Kliensregisztráció sikertelen [HTTP {r.status_code}]: {r.text[:500]}")
            j = r.json()
            a["kliens"] = {"client_id": j["client_id"], "client_secret": j.get("client_secret"), "redirect": redirect}
        return a["kliens"]

    # ---------- bejelentkezés ----------
    def bejelentkezesi_url(self) -> str:
        meta, kliens = self._meta(), self._kliens()
        verifier = pysecrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = pysecrets.token_urlsafe(24)
        fuggo = _tar()["fuggo"]
        for k in [k for k, v in fuggo.items() if time.time() - v[2] > 1800]:  # 30 percnél régebbiek törlése
            fuggo.pop(k, None)
        fuggo[state] = (self.kod, verifier, time.time())
        params = {
            "response_type": "code", "client_id": kliens["client_id"], "redirect_uri": kliens["redirect"],
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
            "resource": meta["_resource"],
        }
        if meta["_scope"]:
            params["scope"] = meta["_scope"]
        return meta["authorization_endpoint"] + "?" + urlencode(params)

    def _token_keres(self, adat: dict) -> None:
        meta, kliens = self._meta(), self._kliens()
        adat = {**adat, "client_id": kliens["client_id"], "resource": meta["_resource"]}
        if kliens.get("client_secret"):
            adat["client_secret"] = kliens["client_secret"]
        r = httpx.post(meta["token_endpoint"], data=adat, timeout=20)
        if r.status_code >= 400:
            raise RuntimeError(f"Token kérés sikertelen [HTTP {r.status_code}]: {r.text[:500]}")
        j = r.json()
        a = self._allapot
        a["access_token"] = j["access_token"]
        a["lejar"] = time.time() + int(j.get("expires_in", 3600)) - 60
        if j.get("refresh_token"):
            a["refresh_token"] = j["refresh_token"]

    def kod_csere(self, code: str, verifier: str) -> None:
        self._token_keres({"grant_type": "authorization_code", "code": code,
                           "redirect_uri": self._kliens()["redirect"], "code_verifier": verifier})

    # ---------- használat ----------
    def token(self) -> str | None:
        a = self._allapot
        if a.get("access_token") and time.time() < a.get("lejar", 0):
            return a["access_token"]
        if a.get("refresh_token"):
            try:
                self._token_keres({"grant_type": "refresh_token", "refresh_token": a["refresh_token"]})
                return a["access_token"]
            except Exception:
                a.pop("refresh_token", None)
        a.pop("access_token", None)
        return None

    def bejelentkezve(self) -> bool:
        return self.token() is not None

    def kijelentkezes(self) -> None:
        for k in ("access_token", "refresh_token", "lejar"):
            self._allapot.pop(k, None)


def visszahivas_kezelese() -> str | None:
    """Ha az URL-ben OAuth visszahívás van, elvégzi a token cserét. Visszaad: üzenet vagy None."""
    qp = st.query_params
    if "state" not in qp or ("code" not in qp and "error" not in qp):
        return None
    state = qp.get("state")
    fuggo = _tar()["fuggo"].pop(state, None)
    if "error" in qp:
        uzenet = f"❌ A bejelentkezés nem sikerült: {qp.get('error')} {qp.get('error_description', '')}"
    elif not fuggo:
        uzenet = "❌ Lejárt vagy ismeretlen bejelentkezési kérés – kérlek, kezdd újra."
    else:
        from . import bolt  # körkörös import elkerülése
        kod, verifier, _ = fuggo
        try:
            bolt(kod).oauth.kod_csere(qp.get("code"), verifier)
            uzenet = f"✅ Sikeres bejelentkezés: {bolt(kod).nev}. Ezt a lapot bezárhatod."
        except Exception as e:
            uzenet = f"❌ {e}"
    st.query_params.clear()
    return uzenet
