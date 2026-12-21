"""Setările programului, într-un singur loc.

Schimbă valorile de aici dacă e nevoie; restul codului le citește din acest fișier.
"""

# --- Claude (AI-ul plătit; se folosește doar dacă .env are ANTHROPIC_API_KEY) --
CLAUDE_MODEL = "claude-sonnet-5-5"  # mai bun, dar mai scump: "claude-opus-5-5"
CLAUDE_EFFORT = "medium"            # cât se gândește: "low", "medium" sau "high"
# Plafon pentru o apăsare de buton. Când e atins, nu mai începe o regiune nouă; regiunea
# începută se termină, deci costul poate trece puțin peste.
CLAUDE_MAX_USD_PER_SEARCH = 3.0
CLAUDE_MAX_WEB_SEARCHES = 10        # câte căutări pe internet face într-o regiune
CLAUDE_MAX_PAGES = 12               # câte pagini deschide într-o regiune
CLAUDE_MAX_PAGE_TOKENS = 8_000      # cât citește dintr-o pagină
CLAUDE_PARALLEL = 3                 # câte regiuni caută deodată (la furnizori angro)
CLAUDE_MAX_ROUNDS = 5               # de câte ori continuă o căutare lungă
# Prețuri în dolari pe milion de tokeni: citit, scris, citit din memorie, pus în memorie.
CLAUDE_USD_PER_MTOK = {"claude-sonnet-5-5": (2, 10, 0.10, 2.50),
                       "claude-opus-5-5": (4, 20, 0.20, 5.00)}
CLAUDE_USD_PER_WEB_SEARCH = 0.01

# --- Groq (plan gratuit; rezerva pentru Claude sau singurul AI, fără cheie Claude) ---
# Căutarea pe internet merge doar cu modelele GPT-OSS. Fiecare are limita lui zilnică
# (cam 3-5 căutări). Încercăm întâi modelul mare; când i se termină limita, trecem pe următorul.
SEARCH_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-safeguard-20b"]
# Sarcinile mici (înțelegerea cererii, traducerea) merg întâi pe Qwen, care are limita lui
# separată: așa modelele de căutare își păstrează limita zilnică pentru căutări.
HELPER_MODELS = ["qwen/qwen3.8-27b", "openai/gpt-oss-20b"]
SEARCH_EFFORT = "medium"   # cât se gândește AI-ul la căutare: "low", "medium" sau "high"
MAX_ANSWER_TOKENS = 6_000  # cât de lung poate fi răspunsul cu ofertele

# --- Căutare ------------------------------------------------------------------
TARGET_SELLERS = 8   # câți furnizori diferiți încearcă să găsească
ENOUGH_OFFERS = 4    # dacă România dă atâtea oferte bune, nu mai caută în UE (economisim limita)

SUSPICIOUS_PRICE = 0.3  # un total sub 30% din mijlocul celorlalte e pus deoparte, ca suspect

# --- Furnizori de sunat (nu afișează prețuri) ----------------------------------
TARGET_SUPPLIERS = 6      # câți furnizori angro caută în fiecare regiune
PHONES_PER_SUPPLIER = 2   # câte telefoane arătăm pentru fiecare

# --- Livrare și monedă ------------------------------------------------------
# Prețurile se arată cu o zecimală. Sub această valoare (în lei) păstrăm până la 3 zecimale,
# ca un preț mic (ex. 0,04 lei/buc) să nu apară 0.
SMALL_PRICE = 1.0
DELIVERY_LOCATION = "Beclean, Bistrița-Năsăud, România"
CURRENCY = "RON"  # toate prețurile se afișează în lei, fără TVA

# Cursuri de rezervă (1 EUR = x), folosite doar dacă Banca Centrală Europeană nu răspunde.
FALLBACK_FX = {"EUR": 1.0, "RON": 4.98, "USD": 1.08, "GBP": 0.85, "CHF": 0.94,
               "PLN": 4.30, "HUF": 400.0, "CZK": 25.0, "BGN": 1.9558, "CNY": 7.80, "TRY": 37.0}

# Cota standard de TVA pe țara vânzătorului; DEFAULT pentru țările care lipsesc.
VAT_RATES = {"RO": 21, "HU": 27, "PL": 23, "DE": 19, "AT": 20, "IT": 22, "CZ": 21, "SK": 23,
             "BG": 20, "SI": 22, "HR": 25, "ES": 21, "FR": 20, "NL": 21, "DEFAULT": 21}

# --- Reutilizare și rating ---------------------------------------------------
REUSE_RESULTS_HOURS = 24  # aceeași căutare în ultimele 24 de ore -> rezultatul salvat (nu consumă limita)
RATING_TOP_N = 5          # rating Google doar pentru primii 5 furnizori
RATING_KEEP_DAYS = 30     # un rating găsit se păstrează 30 de zile
