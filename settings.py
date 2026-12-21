"""Setările programului, într-un singur loc.

Schimbă valorile de aici dacă e nevoie; restul codului le citește din acest fișier.
"""

# --- Modelele AI (Groq, plan gratuit) -----------------------------------------
# Căutarea pe internet merge doar cu modelele GPT-OSS. Fiecare are limita lui zilnică
# (cam 3-5 căutări). Încercăm întâi modelul mare; când i se termină limita, trecem pe următorul.
SEARCH_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-safeguard-20b"]
# Sarcinile mici (înțelegerea cererii, traducerea) merg întâi pe Qwen, care are limita lui
# separată: așa modelele de căutare își păstrează limita zilnică pentru căutări.
HELPER_MODELS = ["qwen/qwen3.8-27b", "openai/gpt-oss-20b"]
MAX_ANSWER_TOKENS = 4_000  # cât de lung poate fi răspunsul cu ofertele

# --- Căutare ------------------------------------------------------------------
TARGET_SELLERS = 8   # câți furnizori diferiți încearcă să găsească
ENOUGH_OFFERS = 4    # dacă România dă atâtea oferte bune, nu mai caută în UE (economisim limita)

# --- Furnizori de sunat (nu afișează prețuri) ----------------------------------
TARGET_SUPPLIERS = 10     # câți furnizori angro încearcă să găsească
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
