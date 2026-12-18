# UberTrack – uruchomienie testów

Wymagany Python 3.11 lub nowszy.

## 1. Instalacja zależności

```bash
git clone https://github.com/Majson1994/UberTrackPublic.git
cd UberTrackPublic
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

## 2. Testy automatyczne (pytest)

```bash
# wszystkie testy z raportem pokrycia kodu
pytest -v --cov=app --cov-report=term-missing

# tylko testy wydajnościowe
pytest -v -m perf

# analiza statyczna kodu
ruff check .
```

## 3. Testy E2E w przeglądarce (opcjonalnie)

Testy E2E klikają po dashboardzie w prawdziwej przeglądarce, więc potrzebują uruchomionego serwera z danymi.

```bash
pip install playwright
playwright install chromium

# terminal 1: serwer na http://127.0.0.1:8000
API_TOKEN=moj-token-1234567890 uvicorn app.main:app

# terminal 2: przykładowe dane, potem testy E2E
python scripts/demo_data.py http://127.0.0.1:8000 moj-token-1234567890
python scripts/e2e_check.py http://127.0.0.1:8000 moj-token-1234567890
```

Na Windows (PowerShell) token ustawia się przez `$env:API_TOKEN="moj-token-1234567890"` przed `uvicorn app.main:app`.
