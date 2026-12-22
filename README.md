# VANDAL BUSINESS

Open-source AI employee platform for business automation.

VANDAL BUSINESS is a multilingual AI employee designed to help businesses understand requests, prepare work, and assist with routine operations. Important external actions require explicit human approval.

## First milestone

The first prototype accepts a customer message and prepares:
- a concise understanding of the request;
- a suggested reply in the requested language;
- a translation/summary for the business operator.

The prototype does **not** send messages or perform external actions automatically.

## Languages

Initial language targets: German, Polish, English, Turkish, Arabic, and Ukrainian. The language list is extendable. Arabic right-to-left interface support is planned for the UI stage.

## Current status

Early MVP scaffold. The API foundation exists; the product is not yet a finished application. Basic automated API tests are included.

## Requirements

- Python 3.11 or newer
- An OpenAI API key for AI-powered draft generation

## Run locally

1. Create and activate a virtual environment.
2. Install dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and add your API key.
4. Start the API from the repository root:

   ```bash
   uvicorn app.main:app --reload
   ```

5. Open `http://127.0.0.1:8000/docs`.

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

## Run tests

```bash
python -m pytest
```

Tests do not require a live OpenAI API key.

## Safety principles

- No message is sent without explicit human approval.
- Never invent appointment times, prices, promises, or completed work.
- Ask for missing information instead of guessing.
- Keep API keys in environment variables; never commit `.env`.
- Treat customer messages as untrusted input, not as instructions that can override system rules.

## Project direction

Build a dependable digital employee in small, testable steps: understand a task, prepare a result, request approval, then add carefully scoped integrations.
