# Megatitan · Căutare prețuri

Agent AI care găsește **cel mai mic preț** pentru ce are nevoie Megatitan: tablă, țevi,
consumabile, echipamente de protecție, piese de schimb. **Gratuit** (planul gratuit Groq).

## Ce face

Scrii ce cauți, fără diacritice, ca într-un chat:

> 1000 buc ochelari de protectie, livrare in max 30 zile

Agentul:

1. **Înțelege cererea.** Dacă lipsește ceva important (de ex. grosimea tablei), te întreabă.
2. **Caută pe internet**: întâi în România, apoi în restul UE dacă e nevoie.
3. **Verifică prețul** pe pagina fiecărui furnizor.
4. **Calculează totalul** în lei, fără TVA, pentru cantitatea ta. Ofertele din alte țări
   sunt **traduse automat în română**.
5. **Arată ofertele** de la cea mai ieftină la cea mai scumpă: furnizor, preț, total, livrare,
   stoc, link. Le poți descărca în **Excel**.

## Instalare (o singură dată)

1. Instalează **Python** de pe [python.org](https://www.python.org/downloads/).
   La instalare bifează **„Add Python to PATH"**.
2. Fă-ți cont gratuit pe [console.groq.com](https://console.groq.com) (fără card) și
   creează o cheie la **API Keys**.
3. În folderul programului, copiază `.env.example`, redenumește copia în `.env`, deschide-o
   cu Notepad și pune cheia pe linia `GROQ_API_KEY=`.

## Pornire

Dublu-clic pe **`run.bat`**. Prima dată durează un minut (instalează ce trebuie).
Aplicația se deschide în browser la http://localhost:8501.
Ca s-o oprești, închide fereastra neagră.

## Furnizori de sunat

Mulți furnizori angro nu au prețuri pe site. Sub oferte apare lista **„De sunat"**, cu
numerele lor de telefon, ca să-i sune echipa:

- Furnizorii fără preț găsiți la căutare apar automat și nu consumă nimic în plus din limită.
- Butonul **„Caută furnizori angro"** caută și alți producători și distribuitori (din România,
  dacă n-ai cerut altceva). Consumă încă o căutare din limita zilnică.
- Telefon **Verificat** = numărul este pe site-ul furnizorului. **Neconfirmat** = l-a dat AI-ul,
  dar nu l-am găsit pe site. **Negăsit** = caută-l pe site.

Lista se descarcă și ea în Excel, pe foaia „De sunat".

## Exemple

| Vrei să… | Scrii |
|---|---|
| Cauți un produs | `5 tone tabla HRC S235JR 3 mm` |
| Pui termen de livrare | `... livrare in max 2 saptamani` |
| Restrângi la România | `doar din Romania` (după o căutare) |
| Cauți și în afara UE | `si din China si Turcia` |

Butonul **„Caută din nou"** aduce prețuri noi. Căutările vechi sunt în stânga.

**Etichete:** **Verificat** = prețul a fost găsit pe pagină. **Neconfirmat** = deschide
linkul și verifică. **„Alte rezultate"** = oferte puse deoparte (fără preț, alte specificații,
livrare prea lungă), cu motivul.

## Bine de știut

- **Limite gratuite:** în jur de **10-15 căutări pe zi** (programul folosește pe rând trei
  modele AI gratuite, fiecare cu limita lui). Limita se reface treptat, în 24 de ore.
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
| `agent.py` | AI-ul (Groq): înțelege cererea, caută pe internet, traduce în română |
| `prices.py` | Fără AI: curs BCE, TVA, unități, verificare preț, ordonare |
| `contacts.py` | Fără AI: telefoanele furnizorilor, citite de pe site-urile lor |
| `storage.py` | Istoricul (`cautari.db`) |
| `settings.py` | Toate setările: modele, câți furnizori, cote TVA, locul de livrare |

Teste: `.venv\Scripts\python -m unittest discover tests`

Nu se urcă pe GitHub: `.env` (cheile), `cautari.db` (istoricul), `.venv`, `arhiva_veche/`.
