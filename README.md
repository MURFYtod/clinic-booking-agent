# Clinic booking agent

Patients book a clinic visit by chat. The agent finds their record, offers only times that fit, books the visit and prepares the messages.

- New patients get 60 minutes, returning patients 30.
- Lunch, closing time and clashes are never offered.
- Visits can be moved or cancelled.
- Emergencies are told to call for help, before anything else happens.

## How it works

The AI model only reads messages and returns fields. `agent.py` checks every value and decides each step, so the model cannot book, invent a time or confirm anything. If the model is missing, slow or wrong, plain rules read the message instead.

Each half hour is one database row with a unique key, so two people cannot book the same time.

| File | Purpose |
|---|---|
| `clinic.py` | Doctors, hours and calendar rules |
| `understand.py` | Reads messages, with AI or rules |
| `agent.py` | The conversation and the checks |
| `store.py` | SQLite or PostgreSQL |
| `app.py` | Web server and limits |

## Run it

    python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    flask --app app run

Open http://localhost:5000. To turn AI on, set `LLM_API_KEY`. Any service with an OpenAI-style API works: change `LLM_BASE_URL` and `LLM_MODEL`.

Other optional settings: `LLM_DAILY_LIMIT` (AI calls a day, 300), `DATABASE_URL` (PostgreSQL) and `CLINIC_TZ` (Asia/Kolkata).

Tests: `pip install pytest && python -m pytest`

## Put it on Render

1. Push this folder to a GitHub repository.
2. In Render, choose New > Blueprint and pick the repository.
3. Paste your AI key when Render asks for `LLM_API_KEY`, then apply.

On the free plan the app sleeps when idle and its SQLite data is cleared on restart. Set `DATABASE_URL` to keep data.

## Demo limits

All patients are made up. No texts or emails are sent: the page shows what would go out. It has no login and is not ready for real patient data.
