"""Opt-in loopback fixture with real contention for campaign verification."""
import asyncio
from typing import Literal

from fastapi import FastAPI

app = FastAPI(title="Controlled local campaign fixture")
worker = asyncio.Semaphore(1)
behavior = "contention"


@app.get("/products")
async def products():
    # All requests share one service slot. No knowledge of VUs or verdicts.
    async with worker:
        await asyncio.sleep(25 if behavior == "stall" else 0.09)
        return [{"id": 1, "name": "Campaign demo product"}]


@app.post("/fixture/mode")
async def set_mode(mode: Literal["contention", "stall"]):
    global behavior
    behavior = mode
    return {"mode": mode}
