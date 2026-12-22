# Megatitan · Căutare prețuri

Agent AI care găsește **cel mai mic preț** pentru ce are nevoie Megatitan: tablă, țevi,
consumabile, echipamente de protecție, piese de schimb. **Gratuit** (planul gratuit Groq).

## Ce face

Scrii ce cauți, fără diacritice, ca într-un chat:

> ochelari de protectie EN 166, livrare in max 30 zile

Nu trebuie să scrii cantitatea. Dacă o scrii, nu contează.

Agentul:

1. **Înțelege cererea.** Dacă lipsește ceva important (de ex. grosimea tablei), te întreabă.
2. **Caută pe internet** în România și în restul UE, de fiecare dată: contează prețul, nu țara.
3. **Verifică prețul** pe pagina fiecărui furnizor.
4. **Calculează prețul pe unitate** (buc, kg, m...) în lei, fără TVA, ca să le poți compara. Ofertele din alte țări
   sunt **traduse automat în română**.
5. **Arată ofertele** de la cea mai ieftină la cea mai scumpă, indiferent de țară: furnizor,
   preț, livrare, stoc, link. Cele cu prețul confirmat pe pagină sunt primele. Dacă
   pagina nu arată costul transportului, scrie „transport neinclus". Le poți descărca în **Excel**.

## Instalare (o singură dată)

1. Instalează **Python** de pe [python.org](https://www.python.org/downloads/).
   La instalare bifează **„Add Python to PATH"**.
2. Alege AI-ul (merge și cu amândouă: lucrează Claude, iar Groq preia dacă Claude nu merge):
   - **Claude** (plătit, fără limită zilnică): cont pe
     [platform.claude.com](https://platform.claude.com), credit la **Billing**, cheie la **API Keys**.
   - **Groq** (gratuit, cu limită pe zi): cont pe [console.groq.com](https://console.groq.com),
     cheie la **API Keys**.
3. În folderul programului, copiază `.env.example`, redenumește copia în `.env`, deschide-o
   cu Notepad și pune cheile pe liniile `ANTHROPIC_API_KEY=` și/sau `GROQ_API_KEY=`.

## Pornire

Dublu-clic pe **`run.bat`**. Prima dată durează un minut (instalează ce trebuie).
Aplicația se deschide în browser la http://localhost:8501.
Ca s-o oprești, închide fereastra neagră.

## Furnizori de sunat

Mulți furnizori angro nu au prețuri pe site. Sub oferte apare lista **„De sunat"**, cu
numerele lor de telefon, ca să-i sune echipa:

- Furnizorii fără preț găsiți la căutare apar automat și nu consumă nimic în plus din limită.
- Butonul **„Caută furnizori angro"** caută producători și distribuitori din România, UE, Turcia
  și Asia, iar la zinc și din America de Sud. Dacă ai cerut doar România, caută doar acolo.
- Claude caută mai multe regiuni deodată, iar Groq ajută gratuit pe lângă el, fără să-l încetinească.
  Doar cu Groq, căutarea folosește mult din limita zilnică. Dacă limita se termină, ce s-a
  găsit rămâne, iar butonul continuă mai târziu cu regiunile rămase.
- În lista principală intră doar firme cu telefonul **găsit pe site-ul lor**. Cele la care
  telefonul sau produsul nu apar pe site stau separat, la **„Neverificați"**. Firmele fără site
  real sunt scoase.
- „Verificat" înseamnă că numărul e pe site, **nu că firma e serioasă**. Înainte de prima plată,
  verifică firma (cod fiscal, TVA, referințe) și nu plăti în avans.
- Furnizorii verificați găsiți înainte pentru același produs rămân în listă.

Lista se descarcă și ea în Excel, pe foaia „De sunat".

## Exemple

| Vrei să… | Scrii |
|---|---|
| Cauți un produs | `tabla HRC S235JR 3 mm` |
| Pui termen de livrare | `... livrare in max 2 saptamani` |
| Restrângi la România | `doar din Romania` (după o căutare) |
| Cauți și în afara UE | `si din China si Turcia` |

Butonul **„Caută din nou"** aduce prețuri noi. Căutările vechi sunt în stânga.

**Etichete:** **Verificat** = prețul a fost găsit pe pagină. **Neconfirmat** = deschide
linkul și verifică. **„Alte rezultate"** = oferte puse deoparte (fără preț, alte specificații,
livrare prea lungă), cu motivul.

## Bine de știut

- **Cost cu Claude:** sub rezultate apare costul estimat, în dolari. Fiecare căutare are un plafon
  (`CLAUDE_MAX_USD_PER_SEARCH` din `settings.py`): când e atins, nu mai începe o regiune nouă.
  Modelul se schimbă tot acolo. Costul exact e la Billing, pe platform.claude.com.
- **Limite gratuite cu Groq:** în jur de **10-15 căutări pe zi** (programul folosește pe rând trei
  modele AI gratuite, fiecare cu limita lui). Limita se reface treptat, în 24 de ore.
  O căutare de furnizori angro în toate regiunile poate consuma aproape toată limita pe o zi.
  Când se termină, programul îți spune.
  Aceeași căutare repetată în 24 de ore nu consumă din limită.
- Găsește doar **prețuri publice**. Mulți furnizori de oțel nu le afișează: apar la
  „Alte rezultate", ca să știi pe cine să întrebi.
- Rezultatele sunt un **punct de plecare**. Confirmă prețul și livrarea pe link înainte de comandă.

## Opțional

- **Rating Google** pentru furnizori: pune în `.env` și `GOOGLE_PLACES_API_KEY=...`.
- **Pentru toată firma:** în `.streamlit/config.toml` schimbă `address = "localhost"` în
  `"0.0.0.0"` și deschide portul 8501 în firewall. Colegii intră la
  `http://<ip-calculator>:8501`. Fără parolă: doar în rețeaua firmei.

## Pentru programatori

| Fișier | Ce face |
|---|---|
| `app.py` | Ecranul: chat, tabel, istoric |
| `agent.py` | AI-ul: înțelege cererea, caută pe internet, traduce în română; trece pe Groq la nevoie |
| `claude_ai.py` | Legătura cu Claude: căutare, cost estimat, erori |
| `prices.py` | Fără AI: curs BCE, TVA, unități, verificare preț, ordonare |
| `contacts.py` | Fără AI: telefoanele furnizorilor, citite de pe site-urile lor |
| `net.py` | Cereri pe internet care merg și când antivirusul (Kaspersky) verifică traficul |
| `storage.py` | Istoricul (`cautari.db`) |
| `settings.py` | Toate setările: modele, câți furnizori, cote TVA, locul de livrare |

Teste: `.venv\Scripts\python -m unittest discover tests`

Nu se urcă pe GitHub: `.env` (cheile), `cautari.db` (istoricul), `.venv`, `arhiva_veche/`.
