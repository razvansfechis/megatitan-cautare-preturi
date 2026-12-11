"""Setările programului, într-un singur loc.

Schimbă valorile de aici dacă e nevoie; restul codului le citește din acest fișier.
"""

# --- Modelul AI -------------------------------------------------------------
# Claude Haiku 5.5: cel mai ieftin model care știe să caute pe internet.
MODEL = "claude-haiku-5-5"

# Prețuri Anthropic (USD), folosite doar ca să afișăm costul fiecărei căutări.
# Verifică-le pe https://claude.com/pricing dacă se schimbă.
USD_PER_INPUT_TOKEN = 0.10 / 1_000_000
USD_PER_OUTPUT_TOKEN = 0.50 / 1_000_000
USD_PER_CACHE_READ_TOKEN = 0.01 / 1_000_000   # estimare: 10% din prețul de intrare
USD_PER_CACHE_WRITE_TOKEN = 0.125 / 1_000_000  # estimare: 125% din prețul de intrare
USD_PER_WEB_SEARCH = 0.01                      # $10 la 1.000 de căutări

# --- Limite de cost per căutare --------------------------------------------
MAX_WEB_SEARCHES_PER_REGION = 6   # câte căutări pe internet poate face agentul într-o regiune
MAX_PAGES_PER_REGION = 8          # câte pagini de produs poate deschide într-o regiune
MAX_PAGE_TOKENS = 8_000           # cât text citește din fiecare pagină
TARGET_SELLERS = 8                # câți furnizori diferiți încearcă să găsească
ENOUGH_OFFERS = 4                 # dacă România dă atâtea oferte bune, nu mai caută în UE

# --- Livrare și monedă ------------------------------------------------------
DELIVERY_LOCATION = "Beclean, Bistrița-Năsăud, România"
CURRENCY = "RON"  # toate prețurile se afișează în lei, fără TVA

# Cursuri de rezervă (1 EUR = x), folosite doar dacă Banca Centrală Europeană nu răspunde.
FALLBACK_FX = {"EUR": 1.0, "RON": 4.98, "USD": 1.08, "GBP": 0.85, "CHF": 0.94,
               "PLN": 4.30, "HUF": 400.0, "CZK": 25.0, "BGN": 1.9558, "CNY": 7.80, "TRY": 37.0}

# Cota standard de TVA pe țara vânzătorului; DEFAULT pentru țările care lipsesc.
VAT_RATES = {"RO": 21, "HU": 27, "PL": 23, "DE": 19, "AT": 20, "IT": 22, "CZ": 21, "SK": 23,
             "BG": 20, "SI": 22, "HR": 25, "ES": 21, "FR": 20, "NL": 21, "DEFAULT": 21}

# --- Reutilizare și rating ---------------------------------------------------
REUSE_RESULTS_HOURS = 24  # aceeași căutare în ultimele 24 de ore -> arată rezultatul salvat
RATING_TOP_N = 5          # rating Google doar pentru primii 5 furnizori
RATING_KEEP_DAYS = 30     # un rating găsit se păstrează 30 de zile
