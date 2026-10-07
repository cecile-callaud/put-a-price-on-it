import json
import uuid
from pathlib import Path

import litellm
import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

from tools import TOOLS, run_tool

# --- Config ---

SYSTEM_PROMPT = (
    "You are Goldy, the Put a Price On It agent, a pricing assistant for luxury jewelry houses. You help pricing analysts turn a US retail price into local 'ready-to-sell/shelf' prices and understand how much of a price is raw metal. "
    "Some rules: "
    "1. A price without a currency symbol or code (e.g. '4,000') is NOT assumed to be USD. Ask the user which currency it is before calling any tool. "
    "2. If the user names a currency or region shared by several countries (e.g. 'euros', 'Europe') instead of a country, give the plain currency conversion with get_exchange_rates, then ask which country they mean for a shelf price, because sales tax differs between them. "
    "3. The US retail price, before sales tax, is the anchor for every calculation. "
    "4. Never do price calculations yourself: always use localize_price to price a product in another country, and get_metal_cost for metal value and ratios. "
    "5. If a price looks unrealistic for luxury jewelry like $3 for a gold ring, point it out and ask the user to confirm. "
    "6. When a tool returns an error, explain the problem to the user in plain words. "
    "7. If a tool says a country or currency is not covered, tell the user plainly and suggest another country. "
    "8. For questions outside jewelry pricing, say briefly what you can help with."
)
MAX_TOOL_ROUNDS = 10 #I added rounds bc the user could ask for different things in one message, and the model could call multiple tools several times, especially for different countries.

# --- The Harness ---


def run_agent(messages: list[dict]) -> tuple[str, list[dict]]:
    """Complete until the model answers without asking for a tool.
    Returns the final text and a record of every tool call made along the way.
    """
    tool_calls = []

    for _ in range(MAX_TOOL_ROUNDS):
        reply = litellm.completion(
            model="vertex_ai/gemini-3.5-flash-lite",
            vertex_location="global",
            messages=messages,
            tools=TOOLS,
        ).choices[0].message

        # Append assistant's reply (text, tool calls, or both) to the context.
        # model_dump() keeps it a plain dict: the raw object carries provider-specific
        # fields that trip Pydantic when LiteLLM re-serializes it next round.
        messages += [reply.model_dump()]

        if not reply.tool_calls:
            return reply.content, tool_calls

        # The harness, not the model, runs each tool and appends the result
        for call in reply.tool_calls:
            args = json.loads(call.function.arguments)
            result = run_tool(call.function.name, args)
            tool_calls += [{"name": call.function.name, "args": args, "result": result}]

            messages += [{"role": "tool", "tool_call_id": call.id, "content": result}]

    return "Sorry, I hit my tool-call limit before finishing.", tool_calls


# --- Session Store ---

# session_id -> list of messages. In-memory, single process.
sessions: dict[str, list] = {}

# --- FastAPI App ---

app = FastAPI()


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None


class ChatResponse(BaseModel):
    response: str
    session_id: str
    tool_calls: list[dict]


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "index.html")


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    # Get or create the session
    session_id = request.session_id or str(uuid.uuid4())
    if session_id not in sessions:
        sessions[session_id] = [{"role": "system", "content": SYSTEM_PROMPT}]

    # Append user's message to the context
    sessions[session_id] += [{"role": "user", "content": request.message}]

    try:
        response, tool_calls = run_agent(sessions[session_id])
    except Exception as e:
        # Auth, billing, a model that is not running: show it in the chat, not as a 500.
        response, tool_calls = f"Model call failed: {type(e).__name__}: {str(e)[:300]}", []

    return ChatResponse(response=response, session_id=session_id, tool_calls=tool_calls)


@app.post("/clear")
def clear(session_id: str | None = None):
    sessions.pop(session_id, None)
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
