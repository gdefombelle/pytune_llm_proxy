from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, HttpUrl
from typing import List, Optional
import hashlib
import json

from pytune_llm.llm_backends.openai_backend import call_openai_llm
from pytune_llm.model_policy import model_for
from redis.asyncio import Redis

router = APIRouter()
redis = Redis(host="localhost", port=6379, decode_responses=True)


class VisionMessage(BaseModel):
    type: str  # "text" ou "image_url"
    text: Optional[str] = None
    image_url: Optional[dict] = None  # {"url": "https://..."}


class VisionRequest(BaseModel):
    model: Optional[str] = None
    prompt: str
    image_urls: List[HttpUrl]
    cache: Optional[bool] = True


def make_cache_key(prompt: str, image_urls: List[str], model: str) -> str:
    raw = json.dumps({"model": model, "prompt": prompt, "images": image_urls}, sort_keys=True)
    return "llmcache:vision:" + hashlib.sha256(raw.encode()).hexdigest()


@router.post("/llm/vision")
async def vision_completion(req: VisionRequest):
    model = model_for("LLM_VISION_MODEL", req.model)
    urls = [str(url) for url in req.image_urls]
    key = make_cache_key(req.prompt, urls, model)

    if req.cache:
        cached = await redis.get(key)
        if cached:
            return {"result": json.loads(cached), "cached": True}

    try:
        messages = [
            {"role": "system", "content": "You are an expert in image understanding."},
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": req.prompt},
                    *[{"type": "input_image", "image_url": url} for url in urls]
                ]
            }
        ]

        response = await call_openai_llm(messages=messages, model=model, vision=True)

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Vision call failed: {str(e)}")

    if req.cache:
        await redis.setex(key, 86400, json.dumps(response))

    return {"result": response, "cached": False}