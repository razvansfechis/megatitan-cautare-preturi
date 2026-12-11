# Megatitan · Căutare prețuri

Un agent AI care găsește **cel mai mic preț** pentru orice produs de care are nevoie Megatitan:
tablă, țevi, consumabile de sudură, echipamente de protecție, piese de schimb etc.

---

## Ce face, pe scurt

Scrii ce vrei să cumperi, ca într-un chat. Fără diacritice, cum scrii de obicei:

> 1000 buc ochelari de protectie, livrare in max 30 zile

Agentul:

1. **Înțelege cererea.** Dacă lipsește ceva important (de ex. grosimea tablei), te întreabă
   o singură dată înainte să caute.
2. **Caută pe internet**: întâi în România, apoi în restul UE dacă România nu dă destule oferte.
3. **Verifică fiecare preț** pe pagina furnizorului (să nu fie inventat sau citit greșit).
4. **Calculează totalul** pentru cantitatea ta: în lei, fără TVA, cu transport dacă pagina îl arată.
5. **Arată lista ordonată**, de la cea mai ieftină ofertă la cea mai scumpă.

Pentru fiecare ofertă vezi: furnizorul, prețul pe bucată, totalul, termenul de livrare, stocul,
dacă se potrivesc specificațiile, dacă prețul a fost verificat și linkul spre pagină.
Lista se poate descărca în **Excel**.

---

## Cum arată

- În stânga: butonul **„Căutare nouă"** și **istoricul** căutărilor (cu căutare în istoric).
- În mijloc: chatul și tabelul cu oferte.
- Jos: căsuța unde scrii ce vrei să cumperi.
- Culorile și logo-ul sunt în stilul Megatitan (albastru `#1F50BC` / `#4474E0`).

---

## Instalare (Windows, o singură dată)

1. **Instalează Python** de pe [python.org](https://www.python.org/downloads/).
   La instalare, bifează **„Add Python to PATH"**.
2. **Descarcă proiectul** în folderul dorit (de ex. `C:\Projects\megatitan-cautare-preturi`).
3. **Pune cheia AI:**
   - Copiază fișierul `.env.example` și redenumește copia în `.env`.
   - Deschide `.env` cu Notepad și completează linia
     `ANTHROPIC_API_KEY=` cu cheia de pe [console.anthropic.com](https://console.anthropic.com)
     → **API Keys**.
4. **Pornește aplicația:** dublu-clic pe **`run.bat`**.
   Prima dată instalează tot ce trebuie (aprox. un minut). Apoi se deschide singură în
   browser la http://localhost:8501.

De a doua oară, doar dublu-clic pe `run.bat`.

---

## Cum se folosește

| Vrei să… | Scrii sau apeși |
|---|---|
| Cauți un produs | `5 tone tabla HRC S235JR 3 mm` |
| Pui un termen de livrare | `... livrare in max 2 saptamani` |
| Cauți doar în România | `doar din Romania` (după o căutare) |
| Cauți și în afara UE | `si din China si Turcia` |
| Repeți o căutare cu prețuri noi | butonul **„Caută din nou"** |
| Deschizi o căutare veche | o alegi din lista din stânga |
| Salvezi rezultatele | butonul **Excel** de sub tabel |

**Ce înseamnă etichetele din tabel:**

- **Verificat**: programul a găsit prețul pe pagina furnizorului.
- **Neconfirmat**: pagina nu s-a putut citi automat (de ex. prețul apare abia după încărcare).
  Deschide linkul și verifică.
- **Complet / Parțial**: cât de bine se potrivesc specificațiile de pe pagină cu cele cerute.
- **„Alte rezultate"**: oferte puse deoparte, cu motivul: fără preț public („cere ofertă"),
  alte specificații, livrare peste termen sau pagina nu există.

---

## Costuri

- Programul folosește **Claude Haiku 5.5** (Anthropic), cel mai ieftin model care poate căuta pe
  internet. O căutare costă de obicei **câțiva cenți**. Costul exact apare sub fiecare rezultat.
- Aceeași căutare repetată în **24 de ore** folosește rezultatul salvat, **fără cost**.
- Recomandare: setează o **limită lunară de cost** în contul Anthropic
  (console.anthropic.com → Billing → Limits).

---

## Limite (de știut înainte de comandă)

- Programul găsește **cel mai mic preț public** de pe internet. Mulți furnizori B2B (mai ales la
  oțel) nu afișează prețuri. Apar la „Alte rezultate", ca să știi pe cine să întrebi.
- **Termenul de livrare** apare doar dacă pagina îl spune; altfel scrie „neprecizat".
- Rezultatele sunt **un punct de plecare**, nu o comandă. Deschide linkul și confirmă prețul,
  stocul și livrarea înainte să cumperi.

---

## Opțional

- **Rating Google** pentru furnizori: adaugă în `.env` linia `GOOGLE_PLACES_API_KEY=...`
  (Google Cloud → Places API). Fără ea, coloana nu apare.
- **Folosire de către toată firma:** pune aplicația pe un calculator din firmă care stă pornit.
  În `.streamlit/config.toml` schimbă `address = "localhost"` în `address = "0.0.0.0"`,
  repornește și deschide portul 8501 în firewall. Colegii intră din browser la
  `http://<ip-ul-calculatorului>:8501`. Aplicația nu are parolă, deci folosește-o doar în
  rețeaua firmei.
- **Istoricul** e în fișierul `cautari.db`. Șterge-l ca să începi de la zero.

---

## Pentru cine modifică programul

| Fișier | Ce face |
|---|---|
| `app.py` | Ecranul: chat, tabele, istoric |
| `agent.py` | Partea cu AI: înțelege cererea și caută pe internet |
| `prices.py` | Calcule fără AI: curs BCE, TVA, unități, verificarea prețului, ordonare |
| `storage.py` | Istoricul și rezultatele salvate (`cautari.db`) |
| `ratings.py` | Rating Google (opțional) |
| `settings.py` | **Toate setările**: model, limite de cost, cote TVA, locul de livrare |
| `.streamlit/config.toml` | Culorile și fonturile |
| `tests/` | Teste automate |

**Teste** (rapide, fără cost, fără internet):

```
.venv\Scripts\python -m unittest discover tests
```

**Fișiere care nu se urcă pe GitHub** (vezi `.gitignore`): `.env` (cheile), `cautari.db`
(istoricul firmei), `.venv` (se creează automat) și `arhiva_veche/` (versiunea veche,
păstrată doar local).
