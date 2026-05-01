from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from twilio.rest import Client
from dotenv import load_dotenv
import os
import shutil
import re
import logging

# Load environment variables from .env file
load_dotenv()

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Ensure required directories exist
os.makedirs("uploads", exist_ok=True)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

@app.get("/")
def serve_ui():
    from fastapi.responses import FileResponse
    return FileResponse("static/index.html")

# ─── Config ──────────────────────────────────────────────
ACCOUNT_SID  = os.getenv("TWILIO_ACCOUNT_SID", "")
AUTH_TOKEN   = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM  = os.getenv("TWILIO_PHONE_NUMBER", "")
SERVER_URL   = os.getenv("SERVER_URL", "http://localhost:8000")  # ngrok URL in prod
AUDIO_FILE   = "uploads/reminder.mp3"  # uploaded audio lives here

# Log configuration status on startup
logger.info("=" * 60)
logger.info("STARTUP: Checking Twilio Configuration")
logger.info("=" * 60)
logger.info(f"ACCOUNT_SID set: {bool(ACCOUNT_SID)}")
logger.info(f"AUTH_TOKEN set: {bool(AUTH_TOKEN)}")
logger.info(f"TWILIO_FROM set: {bool(TWILIO_FROM)}")
logger.info(f"SERVER_URL: {SERVER_URL}")
logger.info(f"AUDIO_FILE path: {AUDIO_FILE}")
logger.info("=" * 60)

# ─── Call log (in-memory for demo) ───────────────────────
call_log = []


def get_client():
    logger.info("Attempting to create Twilio client...")
    if not ACCOUNT_SID:
        logger.error("TWILIO_ACCOUNT_SID not set in environment variables")
        raise HTTPException(status_code=400, detail="Twilio credentials not configured. ACCOUNT_SID missing. Check your .env file.")
    if not AUTH_TOKEN:
        logger.error("TWILIO_AUTH_TOKEN not set in environment variables")
        raise HTTPException(status_code=400, detail="Twilio credentials not configured. AUTH_TOKEN missing. Check your .env file.")
    logger.info("Twilio credentials found. Creating client...")
    return Client(ACCOUNT_SID, AUTH_TOKEN)


def validate_phone(number: str) -> str:
    """Ensure number is E.164 format like +919876543210"""
    cleaned = re.sub(r"[\s\-\(\)]", "", number)
    if not cleaned.startswith("+"):
        cleaned = "+" + cleaned
    if not re.match(r"^\+\d{7,15}$", cleaned):
        raise HTTPException(status_code=400, detail="Invalid phone number. Use E.164 format e.g. +919876543210")
    return cleaned


# ─── Routes ──────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "audio_ready": os.path.exists(AUDIO_FILE)}


@app.get("/debug")
def debug():
    """Debug endpoint to check configuration and environment"""
    return {
        "twilio_configured": bool(ACCOUNT_SID and AUTH_TOKEN and TWILIO_FROM),
        "account_sid_set": bool(ACCOUNT_SID),
        "auth_token_set": bool(AUTH_TOKEN),
        "twilio_from_set": bool(TWILIO_FROM),
        "server_url": SERVER_URL,
        "audio_file": AUDIO_FILE,
        "audio_exists": os.path.exists(AUDIO_FILE),
        "uploads_dir_exists": os.path.isdir("uploads"),
        "account_sid_first_chars": ACCOUNT_SID[:5] + "..." if ACCOUNT_SID else "NOT SET",
        "auth_token_first_chars": AUTH_TOKEN[:5] + "..." if AUTH_TOKEN else "NOT SET",
    }


@app.post("/upload-audio")
async def upload_audio(file: UploadFile = File(...)):
    """Upload the 30-sec reminder audio file"""
    logger.info(f"Audio upload requested: {file.filename}")
    if not file.filename.endswith((".mp3", ".wav", ".ogg")):
        logger.warning(f"Invalid file type: {file.filename}")
        raise HTTPException(status_code=400, detail="Only mp3, wav, or ogg files allowed")
    
    dest = f"uploads/reminder{os.path.splitext(file.filename)[1]}"
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    
    global AUDIO_FILE
    AUDIO_FILE = dest
    logger.info(f"Audio uploaded successfully: {dest}")
    return {"message": "Audio uploaded successfully", "filename": dest}


@app.post("/make-call")
async def make_call(phone_number: str = Form(...)):
    """Trigger an outbound call to the given phone number"""
    logger.info(f"Make call request: {phone_number}")
    
    if not os.path.exists(AUDIO_FILE):
        logger.error(f"Audio file not found: {AUDIO_FILE}")
        raise HTTPException(status_code=400, detail="No audio file uploaded yet. Upload your recording first.")
    
    to_number = validate_phone(phone_number)
    logger.info(f"Phone validated: {to_number}")
    
    try:
        client = get_client()
        logger.info(f"Twilio client created successfully")
        logger.info(f"Making call to {to_number} from {TWILIO_FROM}")
        
        call = client.calls.create(
            to=to_number,
            from_=TWILIO_FROM,
            url=f"{SERVER_URL}/twiml",
            status_callback=f"{SERVER_URL}/call-status",
            status_callback_method="POST",
        )
        entry = {
            "sid": call.sid,
            "to": to_number,
            "status": call.status,
            "timestamp": str(call.date_created or "pending"),
        }
        call_log.insert(0, entry)
        logger.info(f"Call created successfully. SID: {call.sid}")
        return {"success": True, "call_sid": call.sid, "status": call.status, "to": to_number}
    except HTTPException as he:
        logger.error(f"HTTP Exception during call: {he.detail}")
        raise
    except Exception as e:
        logger.error(f"Exception during call creation: {type(e).__name__}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/twiml")
async def twiml():
    """TwiML instructions: play audio then hang up"""
    audio_url = f"{SERVER_URL}/{AUDIO_FILE}"
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Play>{audio_url}</Play>
</Response>"""
    return Response(content=xml, media_type="application/xml")


@app.post("/call-status")
async def call_status(
    CallSid: str = Form(None),
    CallStatus: str = Form(None),
    To: str = Form(None),
):
    """Twilio webhook — updates call log with live status"""
    for entry in call_log:
        if entry["sid"] == CallSid:
            entry["status"] = CallStatus
            break
    return {"received": True}


@app.get("/call-log")
def get_call_log():
    return call_log


@app.get("/config-status")
def config_status():
    return {
        "twilio_configured": bool(ACCOUNT_SID and AUTH_TOKEN and TWILIO_FROM),
        "audio_ready": os.path.exists(AUDIO_FILE),
        "server_url": SERVER_URL,
    }
