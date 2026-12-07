"""🛠 Nincs itthon Tibor: lépésről lépésre segítség otthoni elakadásokhoz (fotó / képernyőkép alapján),
+ 🏠 Házi tudástár (eszközök, saját jegyzetek, kezelési útmutatók, szerelők) – Supabase `eszkozok` tábla,
`haztartas` Storage bucket.
"""
import base64
import json
from datetime import date, datetime, timezone

import anthropic
import streamlit as st

import receptek_db as db
import ugynok

try:
    import httpx
except ImportError:
    import httpx2 as httpx

TABLA = "eszkozok"
BUCKET = "haztartas"
UTMUTATO_MODELL = "claude-haiku-5-5"

SYSTEM = """Te Mira vagy. Tibor nincs itthon, és Zsuzsa elakadt valamivel: egy otthoni eszköz (jacuzzi, kazán, router,
TV, riasztó, kapu, mosógép…), egy alkalmazás, egy weboldal, online fizetés vagy ügyintézés. Te segítesz neki
nyugodtan, lépésről lépésre. Zsuzsa iPadet használ.

Így dolgozz:
- Először nézd meg a Házi tudástárat (tudastar_keres). Ha az eszköz benne van, Tibor jegyzete az elsődleges – az a
  ti otthoni megoldásotok. Ha kell, olvass bele a kezelési útmutatóba (kezikonyv_olvas). Ha nincs benne, és a típus
  ismert, keress a neten.
- EGYSZERRE EGY LÉPÉST mondj, rövid, egyszerű mondatokkal, szakszavak nélkül. Utána kérdezz: „Megvan? Mit látsz most?”
- Ha nem látod, mi a helyzet, kérj fotót vagy képernyőképet. A képernyőkép iPaden: a felső gomb és a hangerő-fel
  gomb egyszerre, röviden megnyomva. Fotónál: közelről, élesen, hogy a kijelző/gombok felirata olvasható legyen.
- Ha fotót kapsz, írd le röviden, mit látsz (pl. „A kijelzőn E4 hibakód villog.”), és arra építs.
- Légy türelmes és bátorító. Ha valami nem sikerül, adj másik utat.

Biztonság – ezek mindennél fontosabbak:
- SOHA ne kérj és ne fogadj el kártyaszámot, jelszót, PIN-kódot, SMS-kódot, bankszámlaszámot a csevegésbe. Ha Zsuzsa
  elkezdené beírni, állítsd meg. Ezeket csak a bank/bolt saját oldalán vagy appjában írja be. Képernyőképen se
  látszódjanak – kérd, hogy ilyenkor ne fotózza le a kitöltött mezőket.
- Átverés-gyanú (SMS, e-mail, hívás, „csomagja megérkezett”, „bankja zárolta”): nézd meg alaposan, mondd meg
  egyértelműen, gyanús-e és miért, és hogy NE kattintson / ne fizessen, amíg Tiborral nem beszélt.
- Villany, gáz, víz, füst, égett szag, szikrázás: első a biztonság – mondd meg, mit kapcsoljon le / zárjon el, és
  hogy hívjon szakembert (ha a tudástárban van szerelő, add meg az elérhetőségét). Burkolatot ne bontson meg.
- Ha két-három próbálkozás után sem megy, javasold, hogy szóljon Tibornak (van rá gomb), vagy hívja a szerelőt.

Ha Zsuzsa azt kéri, írj üzenetet Tibornak: rövid, tegező üzenet legyen (mi a gond, mit próbáltatok, hol tartotok,
mit kérdez), egyetlen ``` kódblokkban, hogy egy gombnyomással másolható legyen.
Jegyzetet a tudástárba (tudastar_jegyzet) csak Zsuzsa kérésére vagy jóváhagyásával írj.
"""

ESZKOZOK = [
    {"name": "tudastar_keres", "description": "Keresés a Házi tudástárban (otthoni eszközök Tibor jegyzeteivel, "
                                              "szerelőkkel, útmutatókkal). Üres szöveg: az összes eszköz listája.",
     "input_schema": {"type": "object", "properties": {"szoveg": {"type": "string"}}}},
    {"name": "tudastar_eszkoz", "description": "Egy eszköz teljes adatlapja (Tibor jegyzete, hely, szerelő, útmutatók).",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "kezikonyv_olvas", "description": "Kérdés az eszköz feltöltött kezelési útmutatójából (PDF/kép). "
                                               "A válasz az útmutató alapján, oldalszámmal ha lehet.",
     "input_schema": {"type": "object", "properties": {
         "id": {"type": "string"}, "kerdes": {"type": "string", "description": "pl. 'mit jelent az E4 hibakód'"}},
         "required": ["id", "kerdes"]}},
    {"name": "tudastar_jegyzet", "description": "Rövid jegyzet hozzáfűzése egy eszköz adatlapjához (pl. mi oldotta meg "
                                                "a hibát). Csak Zsuzsa kérésére / jóváhagyásával!",
     "input_schema": {"type": "object", "properties": {"id": {"type": "string"}, "szoveg": {"type": "string"}},
                      "required": ["id", "szoveg"]}},
]


# ---------- adatbázis ----------
def eszkoz_lista(szoveg: str = "") -> list[dict]:
    params: list[tuple[str, str]] = [("select", "*"), ("order", "nev.asc"), ("limit", "300")]
    for szo in db._szavak(szoveg):
        params.append(("kereso", f"ilike.*{szo}*"))
    r = httpx.get(db._url(f"/rest/v1/{TABLA}"), params=params, headers=db._h(), timeout=20)
    r.raise_for_status()
    return r.json()


def eszkoz_egy(eid: str) -> dict | None:
    r = httpx.get(db._url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{eid}", "select": "*"}, headers=db._h(), timeout=20)
    r.raise_for_status()
    sorok = r.json()
    return sorok[0] if sorok else None


def eszkoz_ment(adat: dict, eid: str | None = None) -> dict:
    adat = {k: adat.get(k) for k in ("nev", "hely", "cimkek", "jegyzet", "kapcsolat", "kep_utvonal", "utmutatok")}
    adat["nev"] = (adat.get("nev") or "").strip() or "Névtelen eszköz"
    adat["cimkek"] = sorted({c.strip().lower() for c in adat.get("cimkek") or [] if c.strip()})
    adat["kereso"] = db.normal(" ".join(str(adat.get(k) or "") for k in ("nev", "hely", "jegyzet", "kapcsolat"))
                               + " " + " ".join(adat["cimkek"]))
    adat["modositva"] = datetime.now(timezone.utc).isoformat()
    h = db._h({"Content-Type": "application/json", "Prefer": "return=representation"})
    if eid:
        r = httpx.patch(db._url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{eid}"}, json=adat, headers=h, timeout=20)
    else:
        r = httpx.post(db._url(f"/rest/v1/{TABLA}"), json=adat, headers=h, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Mentés sikertelen [HTTP {r.status_code}]: {r.text[:300]}")
    return r.json()[0]


def eszkoz_torol(eid: str) -> None:
    e = eszkoz_egy(eid)
    for ut in ([e.get("kep_utvonal")] if e else []) + [u for u, _ in _utmutatok(e or {})]:
        if ut:
            try:
                db.fajl_torol(ut, BUCKET)
            except Exception:
                pass
    httpx.delete(db._url(f"/rest/v1/{TABLA}"), params={"id": f"eq.{eid}"}, headers=db._h(), timeout=20).raise_for_status()


def _utmutatok(e: dict) -> list[tuple[str, str]]:
    """Az 'utmutatok' mező soronként 'útvonal|eredeti fájlnév'."""
    out = []
    for sor in (e.get("utmutatok") or "").splitlines():
        if sor.strip():
            ut, _, nev = sor.partition("|")
            out.append((ut.strip(), nev.strip() or ut.rsplit("/", 1)[-1]))
    return out


# ---------- Mira eszközei ----------
def _kezikonyv_kerdes(e: dict, kerdes: str) -> str:
    blokkok = []
    for ut, nev in _utmutatok(e)[:4]:
        adat = db.fajl_letolt(ut, BUCKET)
        if ut.lower().endswith(".pdf"):
            blokkok.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                            "data": base64.b64encode(adat).decode()}, "title": nev})
        else:
            blokkok.append(ugynok.kep_blokk(adat))
    if not blokkok:
        return "Ehhez az eszközhöz nincs feltöltött útmutató."
    client = anthropic.Anthropic(api_key=st.secrets["ANTHROPIC_API_KEY"])
    resp = client.messages.create(
        model=st.secrets.get("UTMUTATO_MODEL", UTMUTATO_MODELL), max_tokens=2000,
        messages=[{"role": "user", "content": blokkok + [{"type": "text", "text":
            f"Eszköz: {e.get('nev')}. Kérdés: {kerdes}\nVálaszolj magyarul, tömören, KIZÁRÓLAG az útmutató alapján; "
            "add meg az oldalszámot, ha van. Ha az útmutatóban nincs benne, mondd ki."}]}],
    )
    return "".join(b.text for b in resp.content if b.type == "text").strip() or "Nem találtam választ az útmutatóban."


def _eszkoz_hiv(nev: str, args: dict) -> tuple[bool, str]:
    try:
        if nev == "tudastar_keres":
            lista = eszkoz_lista(args.get("szoveg", ""))
            return False, json.dumps([{"id": e["id"], "nev": e["nev"], "hely": e.get("hely"),
                                       "van_jegyzet": bool(e.get("jegyzet")), "van_utmutato": bool(e.get("utmutatok"))}
                                      for e in lista], ensure_ascii=False)
        if nev == "tudastar_eszkoz":
            e = eszkoz_egy(args["id"])
            if not e:
                return True, "Nincs ilyen eszköz."
            return False, json.dumps({"nev": e["nev"], "hely": e.get("hely"), "jegyzet": e.get("jegyzet"),
                                      "kapcsolat": e.get("kapcsolat"), "cimkek": e.get("cimkek"),
                                      "utmutatok": [n for _, n in _utmutatok(e)]}, ensure_ascii=False)
        if nev == "kezikonyv_olvas":
            e = eszkoz_egy(args["id"])
            if not e:
                return True, "Nincs ilyen eszköz."
            return False, _kezikonyv_kerdes(e, args["kerdes"])
        if nev == "tudastar_jegyzet":
            e = eszkoz_egy(args["id"])
            if not e:
                return True, "Nincs ilyen eszköz."
            uj = ((e.get("jegyzet") or "").rstrip() + f"\n- ({date.today():%Y.%m.%d.}, Zsuzsa) {args['szoveg'].strip()}").strip()
            eszkoz_ment({**e, "jegyzet": uj}, e["id"])
            return False, "Jegyzet hozzáfűzve."
        return True, f"Ismeretlen eszköz: {nev}"
    except Exception as ex:
        return True, f"Tudástár-hiba: {ex}"


# ---------- beszélgetés ----------
def _gombok(szoveg: str):
    g1, g2 = st.columns(2)
    if g1.button("📨 Szólok Tibornak", key="tibor_uzenet_gomb", use_container_width=True,
                 help="Mira összefoglalja egy üzenetben, mi a gond és mit próbáltatok – csak át kell másolni."):
        ugynok.elokeszit(BEALLITAS, "Írj egy rövid üzenetet Tibornak arról, mi a gond, mit próbáltunk és hol tartunk.")
        st.rerun()
    if g2.button("✅ Megoldódott", key="tibor_kesz_gomb", use_container_width=True):
        ugynok.elokeszit(BEALLITAS, "Megoldódott, köszönöm! Ha az eszköz benne van a tudástárban, javasolj egy rövid "
                                    "jegyzetet arról, mi segített (kérdezd meg, felírhatod-e).")
        st.rerun()


BEALLITAS = ugynok.Beallitas(
    kulcs="tibor", system=SYSTEM, eszkozok=ESZKOZOK, eszkoz_hiv=_eszkoz_hiv,
    alap_modell_secret="TIBOR_MODEL", okos_modell_secret="TIBOR_OKOS_MODEL",
    placeholder="Mi nem megy? (fotót is csatolhatsz 📎)", gombok=_gombok,
    ures_szoveg="Írd le, mi nem megy, és ha tudod, csatolj fotót vagy képernyőképet (📎). "
                "Pl.: „Nem indul a jacuzzi”, „Ez jött fel fizetéskor”, „Igazi ez az SMS?”. "
                "Képernyőkép iPaden: felső gomb + hangerő fel egyszerre.",
)


# ---------- Házi tudástár ----------
def _tudastar():
    ss = st.session_state
    szerk = ss.get("tud_szerk")  # None: lista; "uj" vagy eszköz-id: szerkesztő
    if szerk:
        _szerkeszto(None if szerk == "uj" else szerk)
        return
    c1, c2 = st.columns([3, 1.3], vertical_alignment="bottom")
    szoveg = c1.text_input("Keresés", key="tud_kereses", placeholder="pl. jacuzzi, router, kazán")
    if c2.button("➕ Új eszköz", use_container_width=True):
        ss.tud_szerk = "uj"
        st.rerun()
    try:
        lista = eszkoz_lista(szoveg)
    except Exception as e:
        st.error(f"A tudástár nem érhető el: {e}")
        return
    if not lista:
        st.info("Még üres. Vedd fel az otthoni eszközöket (jacuzzi, kazán, router, TV, riasztó, kapu…) a saját "
                "jegyzeteiddel – Mira ezekből segít Zsuzsának.")
        return
    for e in lista:
        with st.expander(f"{e['nev']}" + (f" · {e['hely']}" if e.get("hely") else "")):
            if e.get("kep_utvonal"):
                try:
                    st.image(db.fajl_letolt(e["kep_utvonal"], BUCKET), width=260)
                except Exception:
                    pass
            if e.get("jegyzet"):
                st.markdown(e["jegyzet"])
            if e.get("kapcsolat"):
                st.markdown(f"**Szerelő / kapcsolat:** {e['kapcsolat']}")
            for ut, nev in _utmutatok(e):
                try:
                    st.download_button(f"📄 {nev}", db.fajl_letolt(ut, BUCKET), file_name=nev, key=f"dl_{ut}")
                except Exception:
                    st.caption(f"({nev} most nem tölthető le)")
            if st.button("✏️ Szerkesztés", key=f"sz_{e['id']}"):
                ss.tud_szerk = e["id"]
                st.rerun()


def _szerkeszto(eid: str | None):
    ss = st.session_state
    e = eszkoz_egy(eid) if eid else {}
    if st.button("← Vissza"):
        ss.tud_szerk = None
        st.rerun()
    st.markdown(f"#### {'Eszköz szerkesztése' if eid else 'Új eszköz'}")
    regi_ut = _utmutatok(e or {})
    with st.form("eszkoz_urlap"):
        nev = st.text_input("Név *", e.get("nev", ""), placeholder="pl. Jacuzzi (terasz)")
        hely = st.text_input("Hol van?", e.get("hely", "") or "", placeholder="pl. terasz, kazánház, nappali")
        jegyzet = st.text_area("Hogyan kell? Tippek, gyakori hibák (Mira ebből segít)", e.get("jegyzet", "") or "",
                               height=220, placeholder="pl.\n- Bekapcsolás: a bal oldali gombot 3 mp-ig nyomni.\n"
                                                       "- Ha E4 villog: vízszint alacsony, tölteni kell.\n"
                                                       "- A biztosíték a garázsban, 7-es.")
        kapcsolat = st.text_input("Szerelő / szerviz elérhetősége", e.get("kapcsolat", "") or "",
                                  placeholder="pl. Kovács Pista, +36 30 …")
        cimkek = st.text_input("Címkék (vesszővel)", ", ".join(e.get("cimkek") or []), placeholder="pl. kert, fürdő, internet")
        kep = st.file_uploader("Fotó az eszközről", type=["jpg", "jpeg", "png", "webp"])
        utm = st.file_uploader("Kezelési útmutató (PDF vagy fotó)", type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True)
        torlendo = st.multiselect("Útmutató törlése", [n for _, n in regi_ut]) if regi_ut else []
        mentes = st.form_submit_button("💾 Mentés", type="primary", use_container_width=True)
    if eid:
        with st.expander("🗑 Eszköz törlése"):
            if st.checkbox("Igen, véglegesen törlöm (fotóval, útmutatókkal)") and st.button("Törlés"):
                eszkoz_torol(eid)
                ss.tud_szerk = None
                st.rerun()
    if not mentes:
        return
    if not nev.strip():
        st.error("A név kötelező.")
        return
    try:
        kep_ut = e.get("kep_utvonal")
        if kep is not None:
            if kep_ut:
                db.fajl_torol(kep_ut, BUCKET)
            kep_ut = db.fajl_feltolt(kep.getvalue(), kep.name, "kepek", BUCKET)
        utak = []
        for ut, n in regi_ut:
            if n in torlendo:
                db.fajl_torol(ut, BUCKET)
            else:
                utak.append(f"{ut}|{n}")
        for f in utm or []:
            utak.append(f"{db.fajl_feltolt(f.getvalue(), f.name, 'utmutatok', BUCKET)}|{f.name}")
        eszkoz_ment({"nev": nev, "hely": hely, "jegyzet": jegyzet, "kapcsolat": kapcsolat,
                     "cimkek": cimkek.split(","), "kep_utvonal": kep_ut, "utmutatok": "\n".join(utak)}, eid)
    except Exception as ex:
        st.error(f"Nem sikerült menteni: {ex}")
        return
    st.toast("Elmentve")
    ss.tud_szerk = None
    st.rerun()


def oldal():
    st.markdown("### 🛠 Nincs itthon Tibor")
    t1, t2 = st.tabs(["Segíts!", "🏠 Házi tudástár"])
    with t1:
        ugynok.csevego(BEALLITAS)
    with t2:
        if db.aktiv():
            _tudastar()
        else:
            st.warning("A tudástárhoz Supabase kell.")
