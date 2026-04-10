import os
import re
import time
import asyncio
import anyio
import requests
import socket
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials
from requests.adapters import HTTPAdapter
from urllib3.util import connection

# ---- Windows Fix (Forced IPv4) ----
def forced_ipv4_family():
    return socket.AF_INET

connection.allowed_gai_family = forced_ipv4_family
# ----------------------------------

auth_manager = SpotifyClientCredentials()
session = requests.Session()
adapter = HTTPAdapter(max_retries=3)
session.mount("https://", adapter)

# Singleton Global Client (mostly for non-artist/playlist calls)
sp = spotipy.Spotify(
    auth_manager=auth_manager,
    requests_session=session,
    retries=3,
    status_forcelist=[429, 500, 502, 503, 504],
    backoff_factor=0.5
)

def get_now():
    return time.strftime("%H:%M:%S")

# ---- Metadata Helpers ----

def format_track(track_obj):
    if not track_obj: return None
    title = track_obj.get("name", "Unknown Title")
    artist = track_obj["artists"][0].get("name", "Unknown Artist") if track_obj.get("artists") else "Unknown Artist"
    duration_sec = (track_obj.get("duration_ms", 0) // 1000) or None
    album_data = track_obj.get("album", {})
    image_url = album_data.get("images", [{}])[0].get("url") if album_data and album_data.get("images") else None
    return {
        "id": track_obj.get("id"),
        "title": title,
        "artist": artist,
        "album": album_data.get("name") or "Unknown Album",
        "album_type": album_data.get("album_type", "single"),
        "track_number": track_obj.get("track_number", 0),
        "duration_sec": duration_sec,
        "image_url": image_url,
        "spotify_url": track_obj.get("external_urls", {}).get("spotify"),
        "yt_query": f"ytsearch1:{artist} {title} audio",
        "type": "track"
    }

def format_album(album_obj):
    if not album_obj: return None
    return {
        "id": album_obj.get("id"),
        "name": album_obj.get("name"),
        "artist": album_obj.get("artists", [{}])[0].get("name") if album_obj.get("artists") else "Unknown Artist",
        "image_url": album_obj.get("images", [{}])[0].get("url") if album_obj.get("images") else None,
        "spotify_url": album_obj.get("external_urls", {}).get("spotify"),
        "total_tracks": album_obj.get("total_tracks"),
        "album_type": album_obj.get("album_type", "album"),
        "type": "album"
    }

def format_artist(artist_obj):
    if not artist_obj: return None
    return {
        "id": artist_obj.get("id"),
        "name": artist_obj.get("name"),
        "image_url": artist_obj.get("images", [{}])[0].get("url") if artist_obj.get("images") else None,
        "spotify_url": artist_obj.get("external_urls", {}).get("spotify"),
        "type": "artist"
    }

def format_playlist(p_obj):
    if not p_obj: return None
    return {
        "id": p_obj.get("id"),
        "name": p_obj.get("name"),
        "owner": p_obj.get("owner", {}).get("display_name"),
        "image_url": p_obj.get("images", [{}])[0].get("url") if p_obj.get("images") else None,
        "total_tracks": p_obj.get("tracks", {}).get("total", 0),
        "type": "playlist"
    }

# ---- High-Performance Core ----

async def safe_get(url, token, params=None):
    """Bypasses SpotiPy for speed and direct control."""
    try:
        resp = await anyio.to_thread.run_sync(
            lambda: requests.get(
                url,
                headers={"Authorization": f"Bearer {token}"},
                params=params,
                timeout=15
            )
        )
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", 5))
            if retry_after > 60:
                print(f"[{get_now()}] FATAL: Rate Limit ban is too large ({retry_after}s). Aborting.")
                return None
            print(f"[{get_now()}] WARN: Rate Limit (429). Wait {retry_after}s.")
            await asyncio.sleep(retry_after)
            return await safe_get(url, token, params)
        if resp.status_code != 200:
            print(f"[{get_now()}] ERROR: {url} returned {resp.status_code}")
            return None
        return resp.json()
    except Exception as e:
        print(f"[{get_now()}] EXCEPTION: {e}")
        return None

async def fetch_all_pages(start_url, token):
    """Generic pagination handler."""
    results = []
    current_url = start_url
    while current_url:
        data = await safe_get(current_url, token)
        if not data: break
        # Handle different response structures
        items = data.get("items") if "items" in data else data
        if "items" in data:
            results.extend(data["items"])
            current_url = data.get("next")
        else:
            # Single object response
            return data
    return results

async def resolve_url(url: str) -> dict:
    """
    Resolve any Spotify URL to metadata and a list of tracks.
    Uses SpotiPy for better reliability and authentication handling.
    """
    match = re.search(r'open\.spotify\.com/(track|album|playlist|artist)/([a-zA-Z0-9]+)', url)
    if not match: raise ValueError("Invalid Spotify URL")
    
    entity_type, entity_id = match.group(1), match.group(2)
    
    metadata = {}
    items = []

    if entity_type == "track":
        data = await anyio.to_thread.run_sync(lambda: sp.track(entity_id))
        metadata = format_track(data)
        items = [metadata] if metadata else []

    elif entity_type == "album":
        album_data = await anyio.to_thread.run_sync(lambda: sp.album(entity_id))
        metadata = format_album(album_data)
        
        # Helper to fetch all tracks for an album
        def _get_album_tracks():
            results = []
            page = sp.album_tracks(entity_id, limit=50)
            while page:
                results.extend(page['items'])
                page = sp.next(page) if page['next'] else None
            return results

        tracks_data = await anyio.to_thread.run_sync(_get_album_tracks)
        for t in tracks_data:
            t["album"] = album_data # Fix missing album context
            items.append(format_track(t))

    elif entity_type == "playlist":
        # ── Step 1: Get playlist metadata from the official API ──────────────────
        p_data = {}
        try:
            fields = "id,name,owner,images,tracks.total"
            p_data = await anyio.to_thread.run_sync(lambda: sp.playlist(entity_id, fields=fields))
            print(f"[{get_now()}] Playlist metadata: {p_data.get('name')!r} ({p_data.get('tracks', {}).get('total', 0)} tracks)")
        except Exception as e:
            print(f"[{get_now()}] WARN: Playlist metadata fetch failed: {e}")
            p_data = {"id": entity_id, "name": "Playlist", "tracks": {"total": 0}}

        metadata = format_playlist(p_data)

        # ── Step 2: Try official tracks endpoint first ───────────────────────────
        def _get_api_tracks():
            results = []
            try:
                page = sp.playlist_items(entity_id, limit=100, offset=0, additional_types=("track",))
                while page:
                    results.extend(page["items"])
                    page = sp.next(page) if page.get("next") else None
            except Exception as e:
                print(f"[{get_now()}] WARN: Official tracks endpoint returned error: {e}. Will use embed fallback.")
                results = None   # Signal to use fallback
            return results

        api_tracks = await anyio.to_thread.run_sync(_get_api_tracks)

        if api_tracks is not None:
            # Official API worked
            for entry in api_tracks:
                if isinstance(entry, dict) and entry.get("track"):
                    items.append(format_track(entry["track"]))
        
        if not items:
            # ── Step 3: Embed page fallback (bypasses auth restrictions) ─────────
            print(f"[{get_now()}] INFO: Using Spotify embed page fallback for playlist {entity_id}...")
            
            def _scrape_embed():
                import re as _re, json as _json
                embed_url = f"https://open.spotify.com/embed/playlist/{entity_id}"
                _headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                }
                try:
                    r = requests.get(embed_url, headers=_headers, timeout=15)
                    r.raise_for_status()
                except Exception as e:
                    print(f"[{get_now()}] ERROR: Embed fetch failed: {e}")
                    return []
                
                m = _re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', r.text, _re.DOTALL)
                if not m:
                    print(f"[{get_now()}] ERROR: Could not find __NEXT_DATA__ in embed page")
                    return []
                
                try:
                    page_data = _json.loads(m.group(1))
                    entity = page_data["props"]["pageProps"]["state"]["data"]["entity"]
                    track_list = entity.get("trackList", [])
                    
                    # Update metadata name if we got a placeholder before
                    if p_data.get("name") == "Playlist":
                        p_data["name"] = entity.get("name") or entity.get("title") or "Playlist"
                        metadata["name"] = p_data["name"]
                    
                    print(f"[{get_now()}] Embed fallback found {len(track_list)} tracks for {entity.get('name')!r}")
                    return track_list
                except (KeyError, TypeError) as e:
                    print(f"[{get_now()}] ERROR: Could not parse __NEXT_DATA__: {e}")
                    return []

            embed_tracks = await anyio.to_thread.run_sync(_scrape_embed)
            
            for t in embed_tracks:
                if not isinstance(t, dict):
                    continue
                # embed format: {uri, title, subtitle (= artist), duration (ms), ...}
                uri = t.get("uri", "")
                track_id = uri.split(":")[-1] if uri else ""
                title = t.get("title") or "Unknown Title"
                artist = t.get("subtitle") or "Unknown Artist"
                duration_ms = t.get("duration") or 0
                
                items.append({
                    "id": track_id,
                    "title": title,
                    "artist": artist,
                    "album": p_data.get("name", ""),
                    "album_type": "playlist",
                    "track_number": 0,
                    "duration_sec": duration_ms // 1000 if duration_ms else None,
                    "image_url": p_data.get("image_url") or (metadata.get("image_url") if metadata else None),
                    "spotify_url": f"https://open.spotify.com/track/{track_id}" if track_id else "",
                    "yt_query": f"ytsearch1:{artist} {title} audio",
                    "type": "track",
                })

        if not items:
            raise spotipy.exceptions.SpotifyException(403, -1, "Could not fetch any tracks. This playlist may be empty or completely private.")


    elif entity_type == "artist":
        artist_data = await anyio.to_thread.run_sync(lambda: sp.artist(entity_id))
        metadata = format_artist(artist_data)
        print(f"[{get_now()}] Fetching discography for {metadata['name']}...")
        
        # Helper to fetch all albums/singles for an artist
        # NOTE: We bypass sp.artist_albums() because SpotiPy sends old parameter names
        # (album_type, country) that Spotify's API rejects. We call the REST API directly.
        # IMPORTANT: Spotify now enforces max limit=10 for this endpoint (was 50 before).
        def _get_artist_albums():
            results = []
            try:
                token = sp.auth_manager.get_access_token(as_dict=False)
                headers = {"Authorization": f"Bearer {token}"}
                url = f"https://api.spotify.com/v1/artists/{entity_id}/albums"
                params = {"include_groups": "album,single", "limit": 10, "offset": 0}
                while url:
                    resp = requests.get(url, headers=headers, params=params, timeout=15)
                    resp.raise_for_status()
                    page = resp.json()
                    results.extend(page.get("items", []))
                    url = page.get("next")
                    params = {}  # next URL already has params embedded
            except Exception as e:
                print(f"[{get_now()}] ERROR: artist_albums fetch failed: {e}")
            return results

        albums_raw = await anyio.to_thread.run_sync(_get_artist_albums)
        
        # De-duplicate by name (case-insensitive)
        seen_names = set()
        unique_albums = []
        for a in albums_raw:
            norm = re.sub(r'\(.*?\)|\[.*?\]', '', a["name"]).strip().lower()
            if norm not in seen_names:
                seen_names.add(norm)
                unique_albums.append(a)

        # Individual fetch full albums
        async def fetch_full_album(album_id):
            try:
                full_album = await anyio.to_thread.run_sync(lambda: sp.album(album_id))
                if not full_album: return []
                album_tracks = []
                for t in full_album.get("tracks", {}).get("items", []):
                    t["album"] = full_album
                    album_tracks.append(format_track(t))
                return album_tracks
            except Exception as e:
                print(f"[{get_now()}] ERROR: Failed to fetch album {album_id}: {e}")
                return []

        batch_results = []
        chunk_size = 5
        for i in range(0, len(unique_albums), chunk_size):
            chunk = unique_albums[i:i+chunk_size]
            results = await asyncio.gather(*(fetch_full_album(a["id"]) for a in chunk))
            batch_results.extend(results)
            await asyncio.sleep(0.3)  # Rate Limit protection delay between bursts
            
        for album_tracks in batch_results:
            items.extend(album_tracks)
        
        # Final duplicate removal by track ID
        unique_items = []
        seen_track_ids = set()
        for itm in items:
            if itm["id"] not in seen_track_ids:
                seen_track_ids.add(itm["id"])
                unique_items.append(itm)
        items = unique_items
        print(f"[{get_now()}] Collected {len(items)} tracks for {metadata['name']}.")

    return {"metadata": metadata, "items": items, "type": entity_type}

async def search_spotify(query: str, limit: int = 15) -> dict:
    # Use SpotiPy for search (stable and supports multi-category)
    results = await anyio.to_thread.run_sync(
        lambda: sp.search(q=query, limit=limit, type='track,album,artist,playlist')
    )
    categorized = {"tracks": [], "albums": [], "artists": [], "playlists": []}
    if "tracks" in results:
        for t in results["tracks"]["items"]:
            f = format_track(t)
            if f: categorized["tracks"].append(f)
    if "albums" in results:
        for a in results["albums"]["items"]:
            f = format_album(a)
            # Only include actual albums, filter out 'single' and 'compilation'
            if f and f.get("album_type") == "album":
                categorized["albums"].append(f)
    if "artists" in results:
        for r in results["artists"]["items"]:
            f = format_artist(r)
            if f: categorized["artists"].append(f)
    if "playlists" in results:
        for p in results["playlists"]["items"]:
            f = format_playlist(p)
            if f: categorized["playlists"].append(f)
    return categorized
