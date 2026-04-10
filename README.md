# YTSpot Spotify API Server

שרת Backend מאובטח המתווך בין תוכנת YTSpot לבין ה-API הרשמי של ספוטיפיי.
מטרת השרת היא להסתיר את ה-API Keys של ספוטיפיי ולמנוע מלקוחות קצה (משתמשי התוכנה) לגשת ישירות לספוטיפיי.

## אבטחה

- **X-App-Token**: השרת דורש קבלת Header בשם `X-App-Token` בכל בקשה. בקשה ללא מפתח זה או עם מפתח שגוי תידחה (401/403).
- **Rate Limiting**: השרת מגביל בקשות ל-30 בקשות בדקה לכל כתובת IP כדי למנוע הצפות ושימוש לרעה.
- **סודות**: מפתחות ספוטיפיי נשמרים בשרת בלבד ולא מועברים לעולם ללקוח הקצה.

## הגדרת סביבה (Environment Variables)

יש ליצור קובץ בשם `.env` בתיקיית השורש של הפרויקט:

```env
# Spotify Developer Credentials
SPOTIFY_CLIENT_ID=your_id
SPOTIFY_CLIENT_SECRET=your_secret

# מפתח אישי שאתה קובע - הלקוח חייב לשלוח אותו ב-Header
APP_API_KEY=your_secure_token_here
```

## הרצה

```bash
# התקנה
pip install -r requirements.txt

# הרצה (שרת יאזין בפורט 8000)
uvicorn main:app --host 0.0.0.0 --port 8000
```

---

## תיעוד API (Endpoints)

### 1. חיפוש קטגוריאלי (`/api/v1/search`)
מבצע חיפוש רוחבי בספוטיפיי ומחזיר תוצאות מחולקות לקטגוריות.

**פרמטרים:**
- `query` (חובה): מונח החיפוש (למשל: "אודיה").
- `limit` (אופציונלי): כמות תוצאות לכל קטגוריה (ברירת מחדל 15, מקסימום 50).

**מבנה תשובה:**
```json
{
  "status": "success",
  "data": {
    "tracks": [...],
    "albums": [...],
    "artists": [...],
    "playlists": [...]
  }
}
```
*כל פריט מכיל `id`, `name`/`title`, `image_url` ו-`spotify_url`.*

### 2. פענוח קישור (`/api/v1/resolve`)
מקבל URL של ספוטיפיי (שיר, אלבום או פלייליסט) ומחזיר את כל השירים בפנים כולל מטא-דאטה של המקור.

**פרמטרים:**
- `url` (חובה): הקישור מספוטיפיי.

**מבנה תשובה:**
```json
{
  "status": "success",
  "data": {
    "metadata": {
      "name": "שם הפלייליסט/אלבום",
      "image_url": "תמונת נושא",
      "total_tracks": 100,
      ...
    },
    "items": [
      {
        "title": "שם השיר",
        "artist": "שם האמן",
        "yt_query": "ytsearch1:...",
        "image_url": "תמונת השיר",
        ...
      }
    ],
    "type": "playlist"
  }
}
```

---

## דוגמה לשימוש (Python Client)

```python
import requests

API_URL = "http://localhost:8000/api/v1"
HEADERS = {"X-App-Token": "your_secure_token_here"}

# דוגמה לחיפוש
response = requests.get(f"{API_URL}/search", params={"query": "אודיה"}, headers=HEADERS)
results = response.json()["data"]

for track in results["tracks"]:
    print(f"Found: {track['title']} - {track['image_url']}")

# דוגמה לפענוח לינק
playlist_url = "https://open.spotify.com/playlist/..."
response = requests.get(f"{API_URL}/resolve", params={"url": playlist_url}, headers=HEADERS)
data = response.json()["data"]

print(f"Resolving: {data['metadata']['name']}")
for item in data['items']:
    print(f"Track: {item['title']} -> {item['yt_query']}")
```
