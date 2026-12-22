"""Megatitan · Căutare prețuri.

Scrii ce vrei să cumperi (ex: „1000 buc ochelari de protectie, livrare in max 30 zile"),
iar agentul caută oferte pe internet, verifică prețurile pe paginile furnizorilor și le
ordonează după totalul cel mai mic, în lei, fără TVA.

Pornire: run.bat (sau: streamlit run app.py)
"""

from __future__ import annotations

import io
import re
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import streamlit as st

import agent
import contacts
import prices
import ratings
import settings
import storage

HERE = Path(__file__).resolve().parent

st.set_page_config(page_title="Megatitan · Căutare prețuri", page_icon=":material/request_quote:",
                   layout="wide")
st.logo(str(HERE / "assets" / "logo.svg"), size="large", icon_image=":material/request_quote:")
agent.load_env()

SUGGESTIONS = {
    ":material/visibility: Ochelari de protecție": "1000 buc ochelari de protectie EN 166, livrare in max 30 zile",
    ":material/layers: Tablă HRC": "5 tone tabla HRC S235JR grosime 3 mm",
    ":material/bolt: Sârmă de sudură": "300 kg sarma sudura MIG SG2 1,0 mm",
    ":material/album: Discuri de debitare": "200 buc disc debitare inox 125x1 mm",
}
ASSISTANT = ":material/support_agent:"
USER = ":material/person:"


# ----------------------------------------------------------------------------
# Starea paginii: conversația deschisă
# ----------------------------------------------------------------------------


def new_id() -> str:
    return uuid.uuid4().hex[:10]


def messages() -> list[dict]:
    return st.session_state.setdefault("messages", [])


def chat_id() -> str:
    return st.session_state.setdefault("chat_id", new_id())


def new_chat() -> None:
    st.session_state.chat_id = new_id()
    st.session_state.messages = []


def open_chat(cid: str) -> None:
    st.session_state.chat_id = cid
    st.session_state.messages = storage.load_chat(cid)


def search_again(request: dict) -> None:
    st.session_state.force_request = request


def find_suppliers(message_id: str) -> None:
    st.session_state.find_suppliers = message_id


def retry() -> None:
    st.session_state.retry = True


def chat_title(history: list[dict]) -> str:
    for m in history:
        if m.get("request"):
            r = m["request"]
            return f"{r['product']} · {r['quantity']:g} {r['unit']}"
    return history[0]["content"][:60] if history else "Căutare nouă"


# ----------------------------------------------------------------------------
# Formatare în stil românesc
# ----------------------------------------------------------------------------


def safe_url(url: str) -> str | None:
    """Doar linkuri web normale (http/https). „javascript:", „file:" etc. nu apar deloc."""
    url = str(url or "").strip()
    p = urlparse(url)
    return url if p.scheme in ("http", "https") and p.hostname else None


def domain(url: str) -> str:
    """„https://www.furnizor.ro/produs" -> „furnizor.ro", ca să se vadă unde duce linkul."""
    host = urlparse(url or "").hostname or ""
    return host.removeprefix("www.") or "–"


def md_text(text: str) -> str:
    """Textul de pe internet se arată ca text, nu ca link sau formatare."""
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~])", r"\\\1", str(text))


def lei(value: float) -> str:
    """4200.54 -> „4.200,5 lei"; 4200 -> „4.200 lei"; 0.0412 -> „0,041 lei"."""
    s = f"{value:,.{prices.price_decimals(value)}f}"
    s = s.replace(",", " ").replace(".", ",").replace(" ", ".")
    if "," in s:
        s = s.rstrip("0").rstrip(",")  # fără zerouri inutile la final
    return f"{s} lei"


def duration(seconds: int) -> str:
    return f"{seconds} s" if seconds < 60 else f"{seconds // 60} min {seconds % 60} s"


def cost_line(m: dict) -> str:
    """Ce AI a lucrat și cât a costat. La rezultatele salvate, e costul căutării de atunci."""
    ais = m.get("ai") or ["Groq"]
    if m.get("usd"):
        price = f"{m['usd']:.2f}".replace(".", ",") if m["usd"] >= 0.01 else "sub 0,01"
        parts = [f"{' + '.join(ais)}, cost estimat {price} $"]
    else:
        parts = ["Gratuit (Groq)"]
    if "Groq" in ais and m.get("requests_left") is not None:
        parts.append(f"cereri AI rămase azi: {m['requests_left']}")
    if m.get("seconds"):
        parts.append(duration(m["seconds"]))
    if m.get("fx"):
        parts.append(m["fx"])
    return " · ".join(parts)


# ----------------------------------------------------------------------------
# Tabelele de rezultate
# ----------------------------------------------------------------------------


def offers_table(rows: list[dict], unit: str) -> tuple[pd.DataFrame, dict]:
    df = pd.DataFrame({
        "#": range(1, len(rows) + 1),
        "Furnizor": [prices.seller_name(r["seller"]) for r in rows],
        "Țara": [prices.country_name(r.get("country")) for r in rows],
        "Produs": [r["product"] for r in rows],
        "Preț / unit": [prices.short_price(r["unit_price"]) for r in rows],
        "Total": [prices.short_price(r["total"]) for r in rows],
        "Livrare": [prices.in_romanian(r["delivery"]) for r in rows],
        "Stoc": [prices.in_romanian(r["stock"]) for r in rows],
        "Specificații": [[r["match"]] for r in rows],
        "Preț pe pagină": [[r["checked"]] for r in rows],
        "Rating Google": [r.get("rating") or "–" for r in rows],
        "Observații": [" · ".join(x for x in (r["mismatches"], r["notes"]) if x) for r in rows],
        "Site": [domain(r["url"]) for r in rows],
        "Link": [safe_url(r["url"]) for r in rows],
    })
    config = {
        "#": st.column_config.NumberColumn(width="small", pinned=True),
        "Furnizor": st.column_config.TextColumn(pinned=True),
        "Preț / unit": st.column_config.NumberColumn(f"Preț / {unit} (lei)", format="localized",
                                                     help="În lei, fără TVA"),
        "Total": st.column_config.NumberColumn("Total (lei)", format="localized",
                                               help="Prețul × cantitatea + transportul, dacă "
                                                    "pagina îl arată. În lei, fără TVA."),
        "Specificații": st.column_config.MultiselectColumn(
            options=["Complet", "Parțial", "Nu"], color=["#1a7f37", "#bf8700", "#cf222e"],
            help="Se potrivesc specificațiile cerute cu cele de pe pagină?"),
        "Preț pe pagină": st.column_config.MultiselectColumn(
            options=[prices.VERIFIED, prices.UNCONFIRMED], color=["#1a7f37", "#bf8700"],
            help="Verificat = am găsit prețul pe pagina furnizorului. Neconfirmat = pagina nu "
                 "s-a putut citi (de ex. prețul se încarcă ulterior); deschide linkul."),
        "Link": st.column_config.LinkColumn(display_text="Deschide"),
    }
    if not ratings.enabled():
        config["Rating Google"] = None
    return df, config


def others_table(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame({
        "Furnizor": [prices.seller_name(r["seller"]) for r in rows],
        "Țara": [prices.country_name(r.get("country")) for r in rows],
        "Produs": [r["product"] for r in rows],
        "Motiv": [r["reason"] for r in rows],
        "Livrare": [prices.in_romanian(r["delivery"]) for r in rows],
        "Observații": [" · ".join(x for x in (r["mismatches"], r["notes"]) if x) for r in rows],
        "Site": [domain(r["url"]) for r in rows],
        "Link": [safe_url(r["url"]) for r in rows],
    })


def calls_table(rows: list[dict]) -> pd.DataFrame:
    """Un număr neconfirmat nu stă în coloana de sunat: poate fi inventat de AI."""
    def notes(s: dict) -> str:
        doubt = (f"AI-ul a dat {s['phone']}, dar numărul nu apare pe site"
                 if s["phone_status"] == contacts.UNCONFIRMED else "")
        return " · ".join(x for x in (doubt, s["notes"]) if x)

    return pd.DataFrame({
        "Furnizor": [s["seller"] for s in rows],
        "Țara": [prices.country_name(s.get("country")) for s in rows],
        "Telefon": [s["phone"] if s["phone_status"] == contacts.ON_SITE else "–" for s in rows],
        "Stare telefon": [s["phone_status"] for s in rows],
        "Produs pe site": [s.get("on_site") or contacts.UNREAD for s in rows],
        "Localitate": [s["city"] for s in rows],
        "Ce vinde": [s["sells"] for s in rows],
        "Observații": [notes(s) for s in rows],
        "Site": [domain(s["url"]) for s in rows],
        "Link": [safe_url(s["url"]) for s in rows],
    })


def show_calls(rows: list[dict], key: str, alt: str) -> None:
    df = calls_table(rows)
    df["Stare telefon"] = [[x] for x in df["Stare telefon"]]
    st.dataframe(df, hide_index=True, key=key, alt=alt, column_config={
        "Furnizor": st.column_config.TextColumn(pinned=True),
        "Telefon": st.column_config.TextColumn(width=215),
        "Stare telefon": st.column_config.MultiselectColumn(
            options=[contacts.ON_SITE, contacts.UNCONFIRMED, contacts.NOT_FOUND],
            color=["#1a7f37", "#bf8700", "#cf222e"],
            help="Verificat = am găsit numărul pe site-ul furnizorului. Neconfirmat = l-a dat "
                 "AI-ul, dar nu apare pe site. Negăsit = caută-l pe site."),
        "Produs pe site": st.column_config.TextColumn(
            help="Apare produsul pe site-ul furnizorului? „–” = nu s-a putut verifica; "
                 "întreabă la telefon."),
        "Link": st.column_config.LinkColumn(display_text="Deschide"),
    })


def render_calls(m: dict) -> None:
    """Furnizorii care nu afișează prețul, cu telefon, ca să-i sune echipa."""
    rows = m.get("suppliers") or []
    good = [s for s in rows if contacts.confirmed(s)]
    rest = [s for s in rows if not contacts.confirmed(s)]
    st.markdown(f"**De sunat ({len(good)})**" if good else "**De sunat**")
    if good:
        show_calls(good, f"calls_{m['id']}", "Furnizori verificați, cu numere de telefon")
        st.caption("Am verificat doar că numărul e pe site-ul firmei. Înainte de prima plată, "
                   "verifică firma (cod fiscal, TVA, referințe) și nu plăti în avans.")
    elif m.get("suppliers_done"):
        st.caption("Niciun furnizor găsit nu a trecut de verificare.")
    if rest:
        with st.expander(f"Neverificați ({len(rest)}): telefonul sau produsul nu apar pe site",
                         icon=":material/help:"):
            show_calls(rest, f"doubtful_{m['id']}", "Furnizori de verificat înainte de apel")
    if m.get("suppliers_problem"):
        st.warning(m["suppliers_problem"], icon=":material/error:")
    with st.container(horizontal=True):
        st.button("Caută mai mulți furnizori" if m.get("suppliers_done") else
                  "Caută furnizori angro", icon=":material/call:", key=f"suppliers_{m['id']}",
                  on_click=find_suppliers, args=(m["id"],), disabled=not agent.has_key(),
                  help="Producători și distribuitori din România, UE, Turcia și Asia (la zinc și "
                       "din America de Sud) sau doar din regiunea cerută de tine. Durează câteva "
                       "minute. Cu Claude costă până la câțiva dolari (Groq ajută gratuit); doar cu "
                       "Groq folosește mult din limita zilnică.")


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
PHONES = re.compile(r"\+\d{8,15}(, \+?[\d ]+)*")  # „+3612345678": rămâne telefon, fără „'"


def safe_cell(value):
    """Textul de pe internet nu devine niciodată formulă în Excel.

    „=HYPERLINK(...)" ar deveni un link ascuns; cu „'" în față, Excel îl arată ca text simplu.
    """
    if isinstance(value, str) and value.startswith(FORMULA_START) and not PHONES.fullmatch(value):
        return "'" + value
    return value


def safe_df(df: pd.DataFrame) -> pd.DataFrame:
    return df.map(safe_cell)


def excel_bytes(m: dict) -> bytes:
    req = m["request"]
    unit = req["unit"]
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xl:
        df, _ = offers_table(m["offers"], unit)
        df["Specificații"] = [x[0] for x in df["Specificații"]]
        df["Preț pe pagină"] = [x[0] for x in df["Preț pe pagină"]]
        df = df.rename(columns={"Preț / unit": f"Preț / {unit} (lei, fără TVA)",
                                "Total": "Total (lei, fără TVA)"})
        if not ratings.enabled():
            df = df.drop(columns=["Rating Google"])
        safe_df(df).to_excel(xl, sheet_name="Oferte", index=False)
        if m["others"]:
            safe_df(others_table(m["others"])).to_excel(xl, sheet_name="Alte rezultate", index=False)
        if m.get("suppliers"):
            safe_df(calls_table(m["suppliers"])).to_excel(xl, sheet_name="De sunat", index=False)
        pd.DataFrame({
            "Câmp": ["Produs", "Cantitate", "Termen livrare", "Specificații", "Căutat la", "Curs"],
            "Valoare": [req["product"], f"{req['quantity']:g} {unit}",
                        f"{req['deadline_days']} zile" if req.get("deadline_days") else "-",
                        "; ".join(f"{s['name']}: {s['value']}" for s in req.get("specs", [])) or "-",
                        (m.get("saved_at") or m.get("created_at", "")).replace("T", " ")[:16],
                        m.get("fx", "")],
        }).map(safe_cell).to_excel(xl, sheet_name="Cerere", index=False)
        for sheet in xl.book.worksheets:
            for col in sheet.columns:
                width = max(len(str(c.value or "")) for c in col)
                sheet.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
    return buf.getvalue()


def render_results(m: dict) -> None:
    st.markdown(m["content"])
    if m.get("ai_problem"):
        st.warning(f"{m['ai_problem']} Unde a fost nevoie, a căutat Groq (gratuit), cu rezultate "
                   "de obicei mai slabe.", icon=":material/swap_horiz:")
    if m.get("saved_at"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption(f"Rezultate salvate de la {m['saved_at'].replace('T', ' ')[:16]} "
                       "(nu costă și nu consumă nimic).")
            st.button("Caută din nou", icon=":material/refresh:", type="tertiary",
                      key=f"again_{m['id']}", on_click=search_again, args=(m["request"],))
    unit = m["request"]["unit"]
    if m["offers"]:
        df, config = offers_table(m["offers"], unit)
        st.dataframe(df, column_config=config, hide_index=True, key=f"offers_{m['id']}",
                     alt=f"Oferte pentru {m['request']['product']}, de la cel mai mic total")
    else:
        st.info("Nu am găsit oferte cu preț public care să se potrivească. Uită-te la "
                "„Alte rezultate” sau încearcă o descriere mai generală.",
                icon=":material/search_off:")
    if m["others"]:
        with st.expander(f"Alte rezultate ({len(m['others'])}): fără preț, alte specificații "
                         "sau peste termen", icon=":material/inventory_2:"):
            st.dataframe(others_table(m["others"]), hide_index=True,
                         column_config={"Link": st.column_config.LinkColumn(display_text="Deschide")},
                         key=f"others_{m['id']}",
                         alt="Rezultate puse deoparte, cu motivul pentru fiecare")
    render_calls(m)
    with st.container(horizontal=True, vertical_alignment="center",
                      horizontal_alignment="distribute"):
        st.caption(cost_line(m) + ". Prețuri în lei, fără TVA. Verifică oferta pe link înainte "
                   "de comandă.")
        if m["offers"] or m["others"] or m.get("suppliers"):
            st.download_button("Excel", data=lambda: excel_bytes(m), icon=":material/download:",
                               file_name=f"oferte_{prices.plain(m['request']['product'])[:30]}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument."
                                    "spreadsheetml.sheet",
                               type="tertiary", key=f"excel_{m['id']}", on_click="ignore")


def render_assistant(m: dict) -> None:
    with st.chat_message("assistant", avatar=ASSISTANT):
        if m.get("steps"):
            with st.status(f"Gata în {duration(m['seconds'])}", type="compact", state="complete"):
                for step in m["steps"]:
                    with st.status(step["label"], type="step", state="complete"):
                        st.markdown(step["detail"] or "–")
        if m["kind"] == "results":
            render_results(m)
        elif m["kind"] == "error":
            st.error(m["content"], icon=":material/error:")
        else:
            st.markdown(m["content"])


# ----------------------------------------------------------------------------
# Răspunsul agentului
# ----------------------------------------------------------------------------


def conversation(history: list[dict]) -> list[dict]:
    """Conversația ca text simplu, pentru pasul care înțelege cererea."""
    out = []
    for m in history:
        if m["role"] == "user" or m.get("kind") in ("ask", "results"):
            out.append({"role": m["role"], "content": m.get("summary") or m["content"]})
    return out


def results_message(req: dict, good: list[dict]) -> tuple[str, str]:
    qty = f"{req['quantity']:g} {req['unit']}"
    confirmed = [r for r in good if r["checked"] == prices.VERIFIED]
    if good and not confirmed:
        text = (f"Am găsit **{len(good)} {'ofertă' if len(good) == 1 else 'oferte'}** pentru {qty}, "
                "dar **niciun preț nu e confirmat** pe pagina furnizorului. Deschide linkurile "
                "înainte să te bazezi pe ele.")
    elif good:
        best = confirmed[0]
        text = (f"Am găsit **{len(good)} {'ofertă' if len(good) == 1 else 'oferte'}** cu preț. "
                f"Cea mai ieftină, cu preț confirmat: **{md_text(best['seller'])}**, **{lei(best['total'])}** fără TVA "
                f"pentru {qty}.")
    else:
        text = f"Nu am găsit oferte cu preț public pentru {req['product']} ({qty})."
    summary = f"Am căutat {req['product']}, {qty}. " + (
        f"Cea mai ieftină ofertă: {md_text(confirmed[0]['seller'])}, {lei(confirmed[0]['total'])}."
        if confirmed else "Niciun preț confirmat.")
    return text, summary


def phones_label(suppliers: list[dict]) -> str:
    return f"Telefoane: {sum(bool(s['phone']) for s in suppliers)} din {len(suppliers)} furnizori"


def add_suppliers(m: dict) -> None:
    """Caută furnizori angro pentru o căutare deja făcută și îi adaugă la lista „De sunat"."""
    req, known = m["request"], m.get("suppliers") or []
    m.pop("suppliers_problem", None)
    with st.chat_message("assistant", avatar=ASSISTANT):
        work = st.status(":shimmer[Caut furnizori angro]", type="compact", expanded=True)
        lines, log = work.empty(), []
        try:
            usage, found, client = agent.Usage(), agent.Found(), agent.make_client()
            skip = sorted({r["seller"] for r in [*m["offers"], *known]})
            for event in agent.search_suppliers(client, req, skip, usage,
                                                m.get("suppliers_done")):
                if isinstance(event, agent.Progress):
                    log.append(event.text)
                    lines.markdown("\n".join(f"- {t}" for t in log[-6:]))
                else:
                    found = event
            if usage.requests_left_today is not None:
                m["requests_left"] = usage.requests_left_today
            m["ai_problem"] = getattr(client, "claude_problem", "")
            if found.problem:
                m["suppliers_problem"] = (
                    f"Căutarea nu a ajuns în toate regiunile. {found.problem} Ce s-a găsit e "
                    "păstrat; apasă din nou ca să continui.")
            work.update(label=":shimmer[Verific firmele pe site-urile lor]")
            m["suppliers"] = contacts.call_list(found.offers, known, req["product"])
            m["suppliers_done"] = found.done
            storage.add_to_result(req, suppliers=m["suppliers"], suppliers_done=found.done)
        except agent.AIError as e:
            m["suppliers_problem"] = str(e)
        except Exception as e:  # arătăm pe scurt, nu blocăm aplicația
            m["suppliers_problem"] = f"Ceva n-a mers: {e}"
        # Și o căutare întreruptă costă, deci costul se adună oricum.
        m["usd"] = m.get("usd", 0) + usage.usd
        m["ai"] = list(dict.fromkeys([*(m.get("ai") or []), *usage.used]))


def respond(history: list[dict], forced: dict | None = None) -> dict:
    """Rulează agentul și arată pe ecran ce face, pas cu pas."""
    usage = agent.Usage()
    started = time.monotonic()
    steps: list[dict] = []
    reply: dict = {"id": new_id(), "role": "assistant", "created_at": storage.now()}
    client = None

    def finish(**fields) -> dict:
        reply.update({"ai": usage.used, "usd": usage.usd, **fields, "steps": steps,
                      "seconds": max(1, round(time.monotonic() - started)),
                      "requests_left": usage.requests_left_today})
        if client is not None:
            reply["ai_problem"] = getattr(client, "claude_problem", "")
        return reply

    with st.chat_message("assistant", avatar=ASSISTANT):
        top = st.empty()
        work = st.status(":shimmer[Lucrez la cerere]", type="compact", expanded=True)
        try:
            client = agent.make_client()
            if forced is None:
                step = work.status(":shimmer[Înțeleg cererea]", type="step")
                intake = agent.understand(client, conversation(history), usage)
                step.update(label="Am înțeles cererea", state="complete")
                steps.append({"label": "Am înțeles cererea", "detail": intake["message"]})
                if intake["action"] == "ask":
                    work.update(label="Am o întrebare", state="complete", expanded=False)
                    return finish(kind="ask", content=intake["message"])
                req = {k: v for k, v in intake.items() if k not in ("action", "message")}
                top.markdown(intake["message"])
                saved = storage.recent_result(
                    req, "Claude" if getattr(client, "claude", None) else "Groq")
                if saved:
                    work.update(label="Rezultate salvate", state="complete", expanded=False)
                    return finish(kind="results", request=req, **saved)
            else:
                req = forced

            rates = prices.fx_rates()
            rows: list[dict] = []
            missed = ""  # de ce nu s-au căutat toate regiunile
            plan = agent.region_plan(req["regions"])
            for i, region in enumerate(plan):
                if i and usage.usd >= settings.CLAUDE_MAX_USD_PER_SEARCH:
                    steps.append({"label": "Am atins plafonul de cost", "detail":
                                  "Restul regiunilor nu au mai fost căutate (settings.py)."})
                    missed = "Am atins plafonul de cost."
                    break
                name = agent.REGIONS[region][0]
                step = work.status(f":shimmer[Caut în {name}]", type="step", expanded=True)
                lines, log = step.empty(), []
                found = agent.Found()
                try:
                    for event in agent.search_region(client, req, region,
                                                     sorted({r["seller"] for r in rows}), usage):
                        if isinstance(event, agent.Progress):
                            log.append(event.text)
                            lines.markdown("\n".join(f"- {t}" for t in log[-6:]))
                        else:
                            found = event
                except agent.AIError as e:
                    if not rows:
                        raise
                    found.problem = missed = str(e)  # păstrăm ofertele din celelalte regiuni
                rows += [prices.normalise(o, req, rates) for o in found.offers]
                label = f"{name[0].upper()}{name[1:]}: {len(found.offers)} rezultate"
                if found.problem:
                    label += f" ({found.problem})"
                step.update(label=label, state="error" if found.problem else "complete",
                            expanded=False)
                steps.append({"label": label, "detail": "\n".join(f"- {t}" for t in log)})

            step = work.status(":shimmer[Verific prețurile pe paginile furnizorilor]", type="step")
            rows = prices.dedupe(rows)
            prices.check_all(rows)
            good, other = prices.rank(rows)
            ratings.add_ratings(good)
            verified = sum(r["checked"] == prices.VERIFIED for r in rows)
            label = f"Am verificat paginile: {verified} din {len(rows)} prețuri confirmate"
            step.update(label=label, state="complete")
            steps.append({"label": label, "detail": "Prețul a fost găsit pe pagina furnizorului."})

            no_price = contacts.from_offers(other)
            suppliers = storage.past_suppliers(req)  # găsiți înainte: nu-i pierdem
            if no_price:
                step = work.status(":shimmer[Caut telefoanele furnizorilor fără preț]", type="step")
                suppliers = contacts.call_list(no_price, suppliers, req["product"])
                label = phones_label(suppliers)
                step.update(label=label, state="complete")
                steps.append({"label": label, "detail": "Citite de pe site-urile furnizorilor."})

            text, summary = results_message(req, good)
            if missed:
                text += (f"\n\n**Căutare incompletă:** {missed} Nu am căutat în toate țările, deci "
                         "poate exista un preț mai mic. Încearcă din nou mai târziu.")
            payload = {"offers": good, "others": other, "suppliers": suppliers, "fx": prices.fx_source(),
                       "content": text, "summary": summary, "ai": usage.used, "usd": usage.usd}
            if not missed:  # una incompletă nu ține loc de căutare nouă
                storage.save_result(req, payload)
            work.update(label=f"Gata în {duration(round(time.monotonic() - started))}",
                        state="complete", expanded=False)
            return finish(kind="results", request=req, **payload)
        except agent.AIError as e:
            problem = str(e)
            if e.kind == "minute":
                problem += " Încearcă din nou peste un minut."
        except Exception as e:  # orice altceva: arătăm pe scurt, nu blocăm aplicația
            problem = f"Ceva n-a mers: {e}"
        work.update(label="Căutarea nu a reușit", state="error", expanded=False)
        return finish(kind="error", content=problem)


# ----------------------------------------------------------------------------
# Bara din stânga: căutare nouă + istoric
# ----------------------------------------------------------------------------


@st.dialog("Ștergi căutarea?", icon=":material/delete:")
def confirm_delete(cid: str, title: str) -> None:
    st.markdown(f"**{md_text(title)}** dispare din listă. Nu se mai poate recupera.")
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("Renunță"):
            st.rerun()
        if st.button("Șterge", type="primary", icon=":material/delete:"):
            storage.delete_chat(cid)
            if cid == chat_id():
                new_chat()  # era deschisă: pagina rămâne goală
            st.rerun()


to_delete = None
with st.sidebar:
    st.button("Căutare nouă", icon=":material/add:", width="stretch", on_click=new_chat)
    st.space("small")
    query = st.text_input("Caută în istoric", placeholder="Caută în istoric", icon=":material/search:",
                          label_visibility="collapsed", live=True)
    st.caption("Căutări recente")
    with st.container(gap=None):
        shown = 0
        for cid, title in storage.recent_chats():
            if query and prices.plain(query) not in prices.plain(title):
                continue
            shown += 1
            name, trash = st.columns([0.85, 0.15], gap=None, vertical_alignment="center")
            name.button(f"**{title}**" if cid == chat_id() else title, type="tertiary", wrap=False,
                        key=f"chat_{cid}", on_click=open_chat, args=(cid,))
            if trash.button("", icon=":material/delete:", type="tertiary", key=f"delete_{cid}",
                            help="Șterge această căutare"):
                to_delete = (cid, title)
        if not shown:
            st.caption("Nimic încă." if not query else "Nicio căutare găsită.")

if to_delete:
    confirm_delete(*to_delete)


# ----------------------------------------------------------------------------
# Pagina principală
# ----------------------------------------------------------------------------

ready = agent.has_key()
if not ready:
    st.warning("Adaugă în fișierul `.env` din folderul aplicației cel puțin una dintre linii, apoi "
               "reîncarcă pagina: `ANTHROPIC_API_KEY=...` (Claude, plătit, fără limită zilnică; "
               "platform.claude.com → API Keys) sau `GROQ_API_KEY=...` (gratuit, cu limită pe zi; "
               "console.groq.com → API Keys).", title="Lipsește cheia pentru AI",
               icon=":material/key:")

submission = st.chat_input("Ce vrei să cumperi? ex: 1000 buc ochelari de protectie, livrare in max 30 zile",
                           submit_mode="stop", disabled=not ready)
history = messages()
latest = history[-1] if history else None
forced = st.session_state.pop("force_request", None)
wants_suppliers = st.session_state.pop("find_suppliers", None)
retrying = bool(st.session_state.pop("retry", False)) and latest is not None and latest["role"] == "user"
prompt = submission or (latest["content"] if retrying and latest else None)

suggestion_key = f"suggestion_{chat_id()}"
if prompt is None and not history and (picked := st.session_state.get(suggestion_key)):
    prompt = SUGGESTIONS[picked]

if not history and prompt is None and forced is None:
    st.space("large")
    with st.container(horizontal_alignment="center", gap="small"):
        st.title("Ce vrei să cumperi?", anchor=False, text_alignment="center")
        st.markdown(":gray[Scrie produsul, cantitatea și, dacă e cazul, termenul de livrare. "
                    "Agentul caută oferte în România și UE și le ordonează după cel mai mic "
                    "total, în lei, fără TVA.]", text_alignment="center")
        st.space("small")
        st.pills("Exemple", list(SUGGESTIONS), label_visibility="collapsed", key=suggestion_key,
                 disabled=not ready)
else:
    for m in history:
        if m["role"] == "user":
            with st.chat_message("user", avatar=USER):
                st.markdown(m["content"])
        else:
            render_assistant(m)
    if history and history[-1]["role"] == "user" and prompt is None and forced is None:
        with st.chat_message("assistant", avatar=ASSISTANT):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.caption("Căutarea a fost întreruptă.")
                st.button("Încearcă din nou", icon=":material/refresh:", type="tertiary",
                          on_click=retry)

target = next((m for m in history if m["id"] == wants_suppliers), None)
if target is not None and ready:
    add_suppliers(target)
    storage.save_chat(chat_id(), chat_title(history), history)
    st.rerun()
elif forced is not None and ready:
    text = f"Caută din nou: {forced['product']}, {forced['quantity']:g} {forced['unit']}"
    history.append({"id": new_id(), "role": "user", "content": text})
    with st.chat_message("user", avatar=USER):
        st.markdown(text)
    history.append(respond(history, forced=forced))
    storage.save_chat(chat_id(), chat_title(history), history)
    st.rerun()
elif prompt is not None and ready:
    if not retrying:
        history.append({"id": new_id(), "role": "user", "content": prompt})
        with st.chat_message("user", avatar=USER):
            st.markdown(prompt)
    history.append(respond(history))
    storage.save_chat(chat_id(), chat_title(history), history)
    st.rerun()
