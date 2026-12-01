import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from sidekick import Sidekick


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    conversation_id: str = Field(min_length=1)
    source: str = "api"
    # Maritime's optional context is opaque and unused. Pydantic ignores extra fields.


def create_app(open_agent=Sidekick.open, timeout_seconds=25):
    @asynccontextmanager
    async def lifespan(app):
        async with open_agent() as agent:
            app.state.agent = agent
            app.state.lock = asyncio.Lock()
            yield

    app = FastAPI(lifespan=lifespan)

    @app.get("/health")
    async def health():
        return {"status": "healthy"}

    @app.post("/chat")
    async def chat(body: ChatRequest):
        try:
            async with asyncio.timeout(timeout_seconds):
                async with app.state.lock:
                    result = await app.state.agent.run(body.message, body.conversation_id)
        except TimeoutError:
            raise HTTPException(504, "The turn exceeded its time budget. Check any requested files before retrying.") from None
        except Exception as exc:
            logging.getLogger(__name__).error("Chat failed (%s)", type(exc).__name__)
            raise HTTPException(502, "The agent could not finish this turn.") from None

        response = result["response"]
        if result["status"] == "limit_reached" and result["evaluation"]:
            response = f"Verification stopped: {result['evaluation']}\n\nLast answer: {response}"
        return {"response": response}

    return app


app = create_app()
