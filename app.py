"""MIRA – vásárlást segítő asszisztens (Streamlit)."""
import base64
import io
import json

import streamlit as st

import boltok
import kepek
import mira
import receptek_db
import otletek
import tibor
import utananezek
import szakacskonyv_oldal
from boltok.oauth import beillesztett_cim, kezi_beillesztes, visszahivas_kezelese

st.set_page_config(page_title="Mira", page_icon="🛒", layout="centered")

# ---------- Bolt-bejelentkezés visszahívása (új lapon érkezik, jelszó nélkül is kezeljük) ----------
if (uzenet := visszahivas_kezelese()) is not None:
    st.title("Mira")
    if uzenet.startswith("✅"):
        st.success(uzenet)
    else:
        st.error(uzenet)
    st.stop()


# ---------- Jelszó ----------
def belepes() -> bool:
    if st.session_state.get("belepve"):
        return True
    st.title("Mira")
    jelszo = st.text_input("Jelszó", type="password")
    if jelszo:
        if jelszo == st.secrets["APP_PASSWORD"]:
            st.session_state.belepve = True
            st.rerun()
        st.error("Hibás jelszó.")
    return False


if not belepes():
    st.stop()


# ---------- Csevegés ----------
def csevegés_oldal():
    ss = st.session_state
    ss.setdefault("uzenetek", [])  # Claude-formátum (eszközhívásokkal együtt)
    ss.setdefault("kijelzo", [])  # amit a képernyőn mutatunk: (szerep, szöveg, napló)

    fej1, fej2 = st.columns([4, 1])
    fej1.markdown("### 🛒 Bevásárlás")
    if fej2.button("Új beszélgetés", use_container_width=True):
        ss.uzenetek, ss.kijelzo = [], []
        st.rerun()

    for szerep, szoveg, naplo in ss.kijelzo:
        with st.chat_message(szerep):
            if szerep == "assistant":
                kepek.megjelenit(szoveg)
            else:
                st.markdown(szoveg)
            if naplo and ss.get("reszletek"):
                with st.expander("Mit csinált Mira", expanded=False):
                    st.text("\n".join(naplo))

    kerdes = st.chat_input("Mit vegyünk, mit főzzünk?")
    if not kerdes and ss.get("elokeszitett_kerdes"):  # pl. a Szakácskönyv „Kérdezek róla” gombjából
        kerdes = ss.pop("elokeszitett_kerdes")
    if kerdes:
        ss.kijelzo.append(("user", kerdes, []))
        with st.chat_message("user"):
            st.markdown(kerdes)
        elotte = len(ss.uzenetek)
        ss.uzenetek.append({"role": "user", "content": kerdes})
        naplo: list[str] = []
        with st.chat_message("assistant"):
            with st.spinner("Mira dolgozik…"):
                try:
                    v = mira.valasz(ss.uzenetek, naplo)
                except Exception as e:
                    del ss.uzenetek[elotte:]  # a sikertelen kör ne maradjon félkész előzményként
                    v = f"Hiba történt: {boltok.hiba_leiras(e)}"
            kepek.megjelenit(v)
            if naplo and ss.get("reszletek"):
                with st.expander("Mit csinált Mira", expanded=False):
                    st.text("\n".join(naplo))
        ss.kijelzo.append(("assistant", v, naplo))


# ---------- Kapcsolat teszt (fejlesztéshez) ----------
def teszt_oldal():
    st.markdown("### 🔌 Kapcsolat teszt")
    aktiv = [x for x in boltok.aktiv_boltok() if x.valodi_bolt]
    if not aktiv:
        st.warning("Nincs beállított bolt a Secretsben ([boltok.<kód>] szekció).")
        return
    b = st.selectbox("Bolt", aktiv, format_func=lambda x: x.nev)

    if st.button("Eszközök listázása"):
        try:
            st.session_state.teszt_eszkozok = b.eszkozok()
        except Exception as e:
            st.error(f"Nem sikerült csatlakozni: {boltok.hiba_leiras(e)}")
    if hasattr(b, "nyers_teszt") and st.button("Nyers kapcsolatteszt"):
        with st.spinner("Kérdezem a szervert…"):
            st.code(b.nyers_teszt())

    tools = st.session_state.get("teszt_eszkozok", [])
    if not tools:
        return

    st.caption(f"{len(tools)} eszköz, ebből Mira {sum(b.mira_hivhatja(t['name']) for t in tools)}-t használhat. "
               "A 🚫 jelűeket nem kapja meg.")
    st.download_button("Eszközlista letöltése (JSON)", json.dumps(tools, ensure_ascii=False, indent=2),
                       file_name=f"{b.kod}_eszkozok.json")
    for t in tools:
        jel = "" if b.mira_hivhatja(t["name"]) else "🚫 "
        with st.expander(f"{jel}{t['name']}"):
            st.write(t["description"])
            st.json(t["input_schema"], expanded=False)

    st.divider()
    nevek = [t["name"] for t in tools if b.mira_hivhatja(t["name"])]
    nev = st.selectbox("Eszköz kipróbálása", nevek)
    args_txt = st.text_area("Paraméterek (JSON)", "{}", height=100)
    if st.button("Futtatás"):
        try:
            args = json.loads(args_txt or "{}")
        except json.JSONDecodeError as e:
            st.error(f"Hibás JSON: {e}")
            return
        try:
            hiba, eredmeny = b.hiv(nev, args)
        except Exception as e:
            st.error(f"Hiba: {boltok.hiba_leiras(e)}")
            return
        if hiba:
            st.error("Hiba")
        else:
            st.success("Kész")
        st.download_button("Eredmény letöltése", eredmeny, file_name=f"{b.kod}_{nev}.txt")
        st.code(eredmeny[:20000])


# ---------- Oldalsáv: boltok állapota ----------
def boltok_oldalsav():
    st.sidebar.markdown("**Boltok**")
    for b in [x for x in boltok.aktiv_boltok() if x.valodi_bolt]:
        oa = getattr(b, "oauth", None)
        if oa is None:
            st.sidebar.write(f"✅ {b.nev}")
            continue
        if oa.bejelentkezve():
            c1, c2 = st.sidebar.columns([3, 2])
            c1.write(f"✅ {b.nev}")
            if c2.button("Kilépés", key=f"ki_{b.kod}"):
                oa.kijelentkezes()
                st.rerun()
        else:
            try:
                st.sidebar.link_button(f"🔑 Belépés: {b.nev}", oa.bejelentkezesi_url(), use_container_width=True)
            except Exception as e:
                st.sidebar.error(f"{b.nev}: {boltok.hiba_leiras(e)}")
                continue
            if kezi_beillesztes():
                st.sidebar.caption("1. Új lapon belépsz a boltba. 2. A végén egy „nem elérhető” oldal jön – "
                                   "ez így jó. 3. Másold ki a teljes címet a címsorból, és illeszd be ide:")
                cim = st.sidebar.text_input("Cím a címsorból", key=f"cim_{b.kod}",
                                            placeholder="http://localhost:8765/callback?code=…")
                if st.sidebar.button("Belépés befejezése", key=f"kesz_{b.kod}", disabled=not cim):
                    st.session_state["oauth_uzenet"] = beillesztett_cim(cim)
                    st.rerun()
            else:
                st.sidebar.caption("Új lapon nyílik. Sikeres belépés után gyere vissza ide, és frissítsd az oldalt.")
    if uz := st.session_state.pop("oauth_uzenet", None):
        if uz.startswith("✅"):
            st.sidebar.success(uz)
        else:
            st.sidebar.error(uz)


# ---------- Fejléc: MIRA felirat + családi fotó (a fotó a privát Supabase-tárolóban, NEM a repóban) ----------
FEJLEC_BUCKET, FEJLEC_UT = "haztartas", "app/fejlec.jpg"


@st.cache_data(ttl=3600, show_spinner=False)
def _fejlec_kep() -> bytes | None:
    try:
        return receptek_db.fajl_letolt(FEJLEC_UT, FEJLEC_BUCKET)
    except Exception:
        return None


def fejlec_oldalsav():
    kep = _fejlec_kep() if receptek_db.aktiv() else None
    if kep:
        b64 = base64.b64encode(kep).decode()
        st.sidebar.markdown(
            f"<div style='text-align:center;margin:-2.2rem 0 0.4rem 0'>"
            f"<img src='data:image/jpeg;base64,{b64}' style='width:120px;height:120px;border-radius:50%;"
            f"object-fit:cover;box-shadow:0 2px 8px rgba(0,0,0,.18)'>"
            f"<div style='font-size:1.9rem;font-weight:700;letter-spacing:.35em;margin-top:.4rem;"
            f"padding-left:.35em'>MIRA</div></div>", unsafe_allow_html=True)
    else:
        st.sidebar.markdown("<div style='text-align:center;font-size:1.9rem;font-weight:700;letter-spacing:.35em;"
                            "margin:-2rem 0 .4rem 0;padding-left:.35em'>MIRA</div>", unsafe_allow_html=True)


def megjelenes_oldal():
    st.markdown("### 🎨 Megjelenés")
    if not receptek_db.aktiv():
        st.warning("Ehhez Supabase kell.")
        return
    st.caption("A menü tetején megjelenő fotó. A privát tárolóba kerül – a nyilvános kódban nincs benne.")
    if (kep := _fejlec_kep()):
        st.image(kep, width=160, caption="Jelenlegi fotó")
    f = st.file_uploader("Új fotó (négyzetes kivágás a legszebb)", type=["jpg", "jpeg", "png", "webp"])
    if f is not None and st.button("💾 Mentés", type="primary"):
        try:
            from PIL import Image, ImageOps
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(f.getvalue()))).convert("RGB")
            oldal = min(im.size)  # középre igazított négyzet, kicsinyítve
            bal, fent = (im.width - oldal) // 2, (im.height - oldal) // 2
            im = im.crop((bal, fent, bal + oldal, fent + oldal)).resize((320, 320))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=88)
            r = receptek_db.httpx.post(
                receptek_db._url(f"/storage/v1/object/{FEJLEC_BUCKET}/{FEJLEC_UT}"), content=buf.getvalue(),
                headers=receptek_db._h({"Content-Type": "image/jpeg", "x-upsert": "true"}), timeout=60)
            r.raise_for_status()
            _fejlec_kep.clear()
            receptek_db.fajl_letolt.clear()
            st.toast("Fotó mentve")
            st.rerun()
        except Exception as e:
            st.error(f"Nem sikerült menteni: {e}")


# ---------- Navigáció: bal oldali menü, minden funkció külön oldalon ----------
OLDALAK = {
    "mira": st.Page(csevegés_oldal, title="Bevásárlás", icon=":material/shopping_cart:", url_path="bevasarlas",
                    default=True),
    "szakacskonyv": st.Page(szakacskonyv_oldal.oldal, title="Szakácskönyv", icon=":material/menu_book:",
                            url_path="szakacskonyv"),
    "otletek": st.Page(otletek.oldal, title="Ötletek", icon=":material/lightbulb:", url_path="otletek"),
    "tibor": st.Page(tibor.oldal, title="Nincs itthon Tibor", icon=":material/home_repair_service:", url_path="tibor"),
    "utana": st.Page(utananezek.oldal, title="Utánanézek", icon=":material/travel_explore:", url_path="utananezek"),
    "teszt": st.Page(teszt_oldal, title="Kapcsolat teszt", icon=":material/settings_ethernet:", url_path="teszt"),
    "megjelenes": st.Page(megjelenes_oldal, title="Megjelenés", icon=":material/palette:", url_path="megjelenes"),
}
nav = st.navigation({
    "": [OLDALAK["mira"], OLDALAK["szakacskonyv"], OLDALAK["otletek"], OLDALAK["tibor"],
         OLDALAK["utana"]],
    "Beállítások": [OLDALAK["teszt"], OLDALAK["megjelenes"]],
}, position="hidden")  # a menüt mi rajzoljuk ki, hogy a fejléc fölé kerülhessen

# Más oldalról kért ugrás (pl. Szakácskönyv → „Kérdezek róla” → Mira)
if (cel := st.session_state.pop("ugras", None)) in OLDALAK:
    st.switch_page(OLDALAK[cel])

fejlec_oldalsav()
for kulcs in ("mira", "szakacskonyv", "otletek", "tibor", "utana"):
    st.sidebar.page_link(OLDALAK[kulcs])
st.sidebar.caption("Beállítások")
st.sidebar.page_link(OLDALAK["teszt"])
st.sidebar.page_link(OLDALAK["megjelenes"])
st.sidebar.divider()
boltok_oldalsav()
st.sidebar.divider()
st.sidebar.toggle("Részletek (fejlesztői napló)", key="reszletek", value=False)

nav.run()
