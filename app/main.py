import os

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from openai import OpenAI
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(
    title="VANDAL BUSINESS API",
    description="Early MVP API for a multilingual AI business employee.",
    version="0.1.0",
)


class DraftReplyRequest(BaseModel):
    customer_message: str = Field(min_length=1, max_length=12000)
    customer_language: str = Field(default="auto", max_length=20)
    reply_language: str = Field(default="de", max_length=20)
    operator_language: str = Field(default="pl", max_length=20)


class DraftReplyResponse(BaseModel):
    understanding: str
    suggested_reply: str
    operator_note: str
    sent: bool = False


@app.get("/")
def health_check():
    return {"project": "VANDAL BUSINESS", "status": "running", "version": "0.1.0"}


@app.post("/api/draft-reply", response_model=DraftReplyResponse)
def draft_reply(payload: DraftReplyRequest):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="OPENAI_API_KEY is missing. Add it to your local .env file.",
        )

    client = OpenAI(api_key=api_key)
    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")

    instructions = (
        "You are VANDAL BUSINESS, a careful multilingual AI employee assistant. "
        "Read the customer's message and return exactly three sections named "
        "UNDERSTANDING, SUGGESTED_REPLY, and OPERATOR_NOTE. "
        "Write the suggested reply in the requested reply language and the other "
        "two sections in the operator language. The customer language is a hint; "
        "the message itself may use another language. "
        "Never invent dates, times, prices, promises, or facts. If information is "
        "missing, say what needs confirmation. Be professional and concise. "
        "Do not claim that a message was sent. This endpoint only drafts text."
    )

    prompt = (
        f"Customer language hint: {payload.customer_language}\n"
        f"Reply language: {payload.reply_language}\n"
        f"Operator language: {payload.operator_language}\n\n"
        f"Customer message:\n{payload.customer_message}"
    )

    try:
        result = client.responses.create(
            model=model,
            instructions=instructions,
            input=prompt,
        )
        output = result.output_text.strip()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI request failed: {exc}") from exc

    sections = {"UNDERSTANDING": "", "SUGGESTED_REPLY": "", "OPERATOR_NOTE": ""}
    current = None
    for line in output.splitlines():
        normalized = line.strip().replace("**", "").replace(":", "").upper()
        if normalized in sections:
            current = normalized
        elif current:
            sections[current] += line + "\n"

    if not any(sections.values()):
        raise HTTPException(
            status_code=502,
            detail="The AI response could not be separated into the required sections.",
        )

    return DraftReplyResponse(
        understanding=sections["UNDERSTANDING"].strip(),
        suggested_reply=sections["SUGGESTED_REPLY"].strip(),
        operator_note=sections["OPERATOR_NOTE"].strip(),
        sent=False,
    )
