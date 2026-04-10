import os
import asyncio
from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from dotenv import load_dotenv

# טעינת משתני סביבה מקובץ .env
load_dotenv()

import anyio
try:
    from uvicorn.protocols.utils import ClientDisconnected
except ImportError:
    # Fallback if uvicorn is not installed or structure is different
    class ClientDisconnected(Exception): pass

from security import verify_api_key
import spotify_client

# הגדרת מנגנון הגבלת קצב (Rate Limiter) - מבוסס על כתובת IP
limiter = Limiter(key_func=get_remote_address)

app = FastAPI(
    title="YTSpot Spotify Resolver API",
    description="Secure internal API for YTSpot Downloader to resolve Spotify links.",
    version="1.0.0",
    docs_url="/docs"
)

# חיבור ה-Rate Limiter לאפליקציה
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

@app.get("/")
async def read_root():
    return {"status": "online", "service": "YTSpot API"}

@app.get("/api/v1/resolve", dependencies=[Depends(verify_api_key)])
@limiter.limit("30/minute") # מקסימום 30 בקשות בדקה לאותו IP
async def resolve_spotify_url(request: Request, url: str):
    """
    מקבל URL של ספוטיפיי (טראק, אלבום, פלייליסט) ומחזיר מטא-דאטה ורשימת שירים.
    """
    if not url.startswith("https://open.spotify.com/"):
        raise HTTPException(status_code=400, detail="Invalid Spotify URL")
    
    try:
        # Resolve URL is now async
        result = await spotify_client.resolve_url(url)
        return {"status": "success", "data": result}
    except (asyncio.CancelledError, ClientDisconnected):
        # Silence traces when server stops or client disconnects
        print(f"DEBUG-SERVER: Request cancelled or client disconnected for URL: {url}")
        return Response(status_code=204)
    except spotify_client.spotipy.exceptions.SpotifyException as e:
        if e.http_status == 429:
            raise HTTPException(status_code=429, detail="Spotify Rate Limit exceeded. Please try again later.")
        elif e.http_status == 403:
            raise HTTPException(status_code=403, detail="Forbidden (403): This content might be private or restricted.")
        elif e.http_status == 404:
            raise HTTPException(status_code=404, detail="Not Found (404): The Spotify URL does not exist.")
        raise HTTPException(status_code=e.http_status or 500, detail=str(e))
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

@app.get("/api/v1/search", dependencies=[Depends(verify_api_key)])
@limiter.limit("30/minute") # מקסימום 30 בקשות בדקה לאותו IP
async def search_spotify_endpoint(request: Request, query: str, limit: int = 15):
    """
    מבצע חיפוש רוחבי בספוטיפיי (שירים, אלבומים, אמנים, פלייליסטים).
    """
    if not query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    
    # הגבלת כמות תוצאות מקסימלית כדי למנוע עומס
    limit = max(1, min(50, limit))
    
    try:
        # Search is now async
        results = await spotify_client.search_spotify(query, limit)
        return {"status": "success", "data": results}
    except (asyncio.CancelledError, ClientDisconnected):
        # Silence traces when server stops or client disconnects
        return Response(status_code=204)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")