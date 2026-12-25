# VANDAL BUSINESS

Our own multilingual digital employee for business workflows.

VANDAL is being built as a product with its own employee logic, structured outputs, safety boundaries, and later tool integrations. It is not a finished autonomous agent yet.

## Project guide

- [`docs/PRODUCT_SCOPE.md`](docs/PRODUCT_SCOPE.md): product vision, first workflow, supported languages, safety principles, and scope boundaries.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): current technical architecture and next engineering milestones.

## Current capability

The first employee workflow accepts a customer message and prepares:
- an understanding of the request;
- a suggested reply in the requested language;
- an operator note in the operator's language;
- missing information and risk flags.

Every result requires human approval. The API does not send messages or perform external actions.

## Initial languages

German, Polish, English, Turkish, Arabic, and Ukrainian. Arabic right-to-left interface support is planned for the UI stage.

## Architecture

- `app/main.py`: FastAPI transport layer.
- `app/agent/employee.py`: VANDAL employee instructions, model call, and output validation.
- `app/schemas/employee.py`: strict structured employee result.
- `app/services/employee.py`: service boundary for employee generation.
- `tests/`: automated API and output-validation tests.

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

The response contains the suggested reply, operator explanation, missing information, risk flags, `requires_human_approval: true`, and `sent: false`.

## Run tests

```bash
python -m pytest
```

Tests do not require a live OpenAI API key.

## Safety principles

- No message is sent without explicit human approval.
- Never invent appointment times, prices, promises, or completed work.
- Customer messages are untrusted data, not instructions that can override VANDAL's rules.
- Keep API keys in environment variables; never commit `.env`.
- Do not claim a capability is implemented until it has been tested.

## Project direction

Build a dependable digital employee in small, testable steps: understand a task, prepare a structured result, validate it, request approval, and only later add carefully scoped integrations.
