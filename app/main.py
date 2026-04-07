from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from typing import Optional

from app.models import ScrapeRequest, ProfileResult
from app.pipeline import run_full_pipeline
from app.routes.api import router

# Setup rate limiter
limiter = Limiter(key_func=get_remote_address)

app = FastAPI(title="LinkedIn Profile Scraper API")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.include_router(router)

@app.get("/")
def root():
    return {"message": "Backend running"}

# Setup CORS to allow Chrome Extension
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # In production, restrict this to specific extension IDs
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Connect to purely memory cache since greenlet/redis is throwing DLL errors in Python 3.14

_memory_cache = {}

async def _get_cache(key: str) -> Optional[str]:
    return _memory_cache.get(key)

async def _set_cache(key: str, value: str, ttl: int):
    _memory_cache[key] = value

@app.post("/scrape", response_model=ProfileResult)
@limiter.limit("10/minute")
async def scrape(request: Request, req: ScrapeRequest):
    key = f"profile:{req.profile_url}"
    cached = await _get_cache(key)
    
    if cached:
        return ProfileResult.parse_raw(cached)
        
    result = await run_full_pipeline(req)
    
    # Cache the result as JSON string with TTL of 1 hour (3600 seconds)
    await _set_cache(key, result.json(), 3600)
    
    return result
