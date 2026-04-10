import os
from fastapi import Security, HTTPException
from fastapi.security.api_key import APIKeyHeader

# שם הכותרת שהתוכנה שלך תשלח
API_KEY_NAME = "X-App-Token"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)

# משיכת המפתח הסודי מתוך משתני הסביבה (קובץ .env)
# חשוב: אם לא הוגדר מפתח, השרת יסרב לעלות כדי למנוע פרצת אבטחה!
SECRET_API_KEY = os.getenv("APP_API_KEY")
if not SECRET_API_KEY:
    raise RuntimeError("CRITICAL: APP_API_KEY environment variable is not set!")

async def verify_api_key(api_key: str = Security(api_key_header)):
    """
    פונקציה זו רצה לפני כל בקשה ל-Endpoint שמוגן עליה.
    היא מוודאת שהמפתח שהקליינט שלח תואם למפתח שבשרת.
    """
    if not api_key:
        raise HTTPException(
            status_code=401, detail="API Key is missing. Access Denied."
        )
    
    if api_key != SECRET_API_KEY:
        raise HTTPException(
            status_code=403, detail="Invalid API Key. Access Denied."
        )
    
    return api_key