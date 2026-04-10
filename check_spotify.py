import os
import spotipy
import time
from spotipy.oauth2 import SpotifyClientCredentials
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Loading env variables
load_dotenv()

cid = os.getenv('SPOTIPY_CLIENT_ID')
sec = os.getenv('SPOTIPY_CLIENT_SECRET')

print("--- Spotify API Rate-Limit Diagnostic ---")

if not cid or not sec:
    print("\n[ERROR] Missing Spotify credentials in .env!")
    exit(1)

try:
    print("\n[1/2] Authenticating with NO-RETRY policy...")
    # Create a custom session that DOES NOT retry automatically on 429/503
    # This allows us to see the error immediately instead of hanging
    client_credentials_manager = SpotifyClientCredentials(client_id=cid, client_secret=sec)
    
    # We set retries to 0 to catch the 429 immediately
    sp = spotipy.Spotify(
        client_credentials_manager=client_credentials_manager,
        requests_timeout=10,
        retries=0
    )
    print("SUCCESS: Connection established.")

    artist_id = "28jEBK1RysfSUBHFofFflA" # Odia
    print(f"\n[2/2] Fetching Artist info for ID: {artist_id}...")
    
    start_time = time.time()
    try:
        artist = sp.artist(artist_id)
        print(f"SUCCESS: Artist Name is '{artist.get('name')}'")
        print(f"Time taken: {time.time() - start_time:.2f} seconds")
    except spotipy.exceptions.SpotifyException as se:
        print(f"\n!!! SPOTIFY ERROR CAUGHT !!!")
        print(f"Status Code: {se.http_status}")
        print(f"Error Message: {se.msg}")
        if se.http_status == 429:
            print("\n[CONCLUSION] You are definitively RATE LIMITED by Spotify.")
            print("This usually lasts between 30 seconds to 2 hours.")
            print("The previous heavy looping logic caused this.")
        elif se.http_status == 401:
            print("\n[CONCLUSION] Invalid Client ID or Secret.")
        else:
            print(f"\n[CONCLUSION] Spotify returned an error: {se.http_status}")

except Exception as e:
    print(f"\n!!! SYSTEM ERROR !!!")
    print(f"Error Type: {type(e).__name__}")
    print(f"Message: {str(e)}")
