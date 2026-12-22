# VANDAL BUSINESS

Open-source AI employee platform for business automation.

VANDAL BUSINESS is a multilingual AI employee designed to help businesses understand requests, prepare work, and assist with routine operations. Important external actions should require human approval.

## First milestone

The first prototype accepts a customer message and prepares:
- a concise understanding of the request;
- a suggested reply in the requested language;
- a translation/summary for the business operator.

The prototype does **not** send messages or perform external actions automatically.

## Languages

Initial language targets: German, Polish, English, Turkish, Arabic, and Ukrainian. The language list is intended to be extendable. Arabic support should account for right-to-left presentation in the future UI.

## Current status

Early MVP scaffold. This repository currently contains a small API foundation, not a finished product.

## Run locally

1. Install Python 3.11 or newer.
2. Create and activate a virtual environment.
3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env` and add your API key.
5. Start the API:

   ```bash
   uvicorn app.main:app --reload
   ```

6. Open `http://127.0.0.1:8000/docs`.

## API

`POST /api/draft-reply`

Example request:

```json
{
  "customer_message": "Guten Tag, wann kommt mein Monteur?",
  "customer_language": "de",
  "reply_language": "de",
  "operator_language": "pl"
}
```

The API returns a draft reply and an operator-facing explanation. It does not send anything.

## Safety principles

- No message is sent without explicit human approval.
- Never invent appointment times, prices, promises, or completed work.
- Ask for missing information instead of guessing.
- Keep API keys in environment variables; never commit `.env`.

## Project direction

Build a dependable digital employee in small, testable steps: understand a task, prepare a result, request approval, then add carefully scoped integrations.
