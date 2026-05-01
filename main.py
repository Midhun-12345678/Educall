from fastapi import FastAPI, UploadFile, File, Form, HTTPException, BackgroundTasks
from fastapi.responses import Response, JSONResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from twilio.rest import Client
from dotenv import load_dotenv
import os
import shutil
import re
import logging
import uuid
import csv
import io
from datetime import datetime
from typing import Optional, List, Dict, Any
import openpyxl
import cloudinary
import cloudinary.uploader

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
    if SHOW_SPLASH_SCREEN:
        return FileResponse("static/splash.html")
    else:
        return FileResponse("static/index.html")

@app.get("/main")
def serve_main_app():
    return FileResponse("static/index.html")

@app.get("/ready")
def ready():
    """Health check endpoint - returns 200 when system is ready"""
    return {"status": "ready", "timestamp": datetime.now().isoformat()}

# ─── Config ──────────────────────────────────────────────
ACCOUNT_SID  = os.getenv("TWILIO_ACCOUNT_SID", "")
AUTH_TOKEN   = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM  = os.getenv("TWILIO_PHONE_NUMBER", "")
SERVER_URL   = os.getenv("SERVER_URL", "http://localhost:8000")
AUDIO_FILE   = "uploads/reminder.mp3"
BULK_CALL_DELAY = int(os.getenv("BULK_CALL_DELAY", "3"))
SHOW_SPLASH_SCREEN = os.getenv("SHOW_SPLASH_SCREEN", "true").lower() == "true"

# Cloudinary configuration
CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME", "")
CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY", "")
CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET", "")

if CLOUDINARY_CLOUD_NAME and CLOUDINARY_API_KEY and CLOUDINARY_API_SECRET:
    cloudinary.config(
        cloud_name=CLOUDINARY_CLOUD_NAME,
        api_key=CLOUDINARY_API_KEY,
        api_secret=CLOUDINARY_API_SECRET,
    )
    logger.info("Cloudinary configured successfully")
else:
    logger.warning("Cloudinary not fully configured. Will use local file storage as fallback.")

# Log configuration status on startup
logger.info("=" * 60)
logger.info("STARTUP: Checking Configuration")
logger.info("=" * 60)
logger.info(f"ACCOUNT_SID set: {bool(ACCOUNT_SID)}")
logger.info(f"AUTH_TOKEN set: {bool(AUTH_TOKEN)}")
logger.info(f"TWILIO_FROM set: {bool(TWILIO_FROM)}")
logger.info(f"SERVER_URL: {SERVER_URL}")
logger.info(f"AUDIO_FILE path: {AUDIO_FILE}")
logger.info(f"BULK_CALL_DELAY: {BULK_CALL_DELAY}s")
logger.info(f"Cloudinary configured: {bool(CLOUDINARY_CLOUD_NAME and CLOUDINARY_API_KEY)}")
logger.info(f"SHOW_SPLASH_SCREEN: {SHOW_SPLASH_SCREEN}")
logger.info("=" * 60)

# ─── In-Memory State ─────────────────────────────────────
call_log = []
jobs = {}  # {job_id: {id, status, total, completed, results, created_at, started_at, cancelled}}
audio_library = {}  # {audio_id: {filename, cloudinary_url, local_url, uploaded_at, size_kb}}


def get_client():
    """Create and return Twilio client"""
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


def upload_to_cloudinary(file_path: str) -> Dict[str, str]:
    """
    Upload audio file to Cloudinary if configured, otherwise return local URL.
    Returns: {local_url: "uploads/...", cloudinary_url: "https://..." or None}
    """
    local_url = file_path
    cloudinary_url = None
    
    if not CLOUDINARY_CLOUD_NAME:
        logger.info(f"Cloudinary not configured. Using local file: {local_url}")
        return {"local_url": local_url, "cloudinary_url": None}
    
    try:
        logger.info(f"Uploading to Cloudinary: {file_path}")
        result = cloudinary.uploader.upload(
            file_path,
            resource_type="video",  # Audio is treated as video
            folder="autocall",
            public_id=os.path.splitext(os.path.basename(file_path))[0],
        )
        cloudinary_url = result.get("secure_url")
        logger.info(f"Cloudinary upload successful: {cloudinary_url}")
        return {"local_url": local_url, "cloudinary_url": cloudinary_url}
    except Exception as e:
        logger.warning(f"Cloudinary upload failed: {str(e)}. Falling back to local file.")
        return {"local_url": local_url, "cloudinary_url": None}


def get_audio_url() -> str:
    """Get audio URL: prefer Cloudinary, fallback to local"""
    # Check if any audio has been uploaded to Cloudinary
    for audio_id, audio in audio_library.items():
        if audio.get("cloudinary_url"):
            logger.info(f"Using Cloudinary URL for audio: {audio_id}")
            return audio["cloudinary_url"]
    
    # Fallback to local file
    local_url = f"{SERVER_URL}/{AUDIO_FILE}"
    logger.info(f"Using local file URL: {local_url}")
    return local_url


def parse_bulk_file(file_content: bytes, filename: str) -> tuple[List[str], List[str]]:
    """
    Parse Excel or CSV file and extract phone numbers.
    Returns: (valid_numbers: List[str], errors: List[str])
    """
    valid_numbers = []
    errors = []
    
    try:
        if filename.endswith(".xlsx"):
            # Parse Excel
            wb = openpyxl.load_workbook(io.BytesIO(file_content))
            ws = wb.active
            
            # Find phone column
            phone_column = None
            for col_idx, cell in enumerate(ws[1]):
                if cell.value:
                    header = str(cell.value).lower().strip()
                    if header in ["phone", "phone_number", "phonenumber", "number", "tel", "telephone"]:
                        phone_column = col_idx + 1
                        logger.info(f"Found phone column at index {col_idx}: {cell.value}")
                        break
            
            if phone_column is None:
                errors.append("No 'phone' or 'Phone Number' column found in Excel file")
                return valid_numbers, errors
            
            # Extract numbers
            for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
                phone = row[phone_column - 1]
                if phone:
                    try:
                        validated = validate_phone(str(phone))
                        valid_numbers.append(validated)
                    except HTTPException as e:
                        errors.append(f"Row {row_idx}: {str(phone)} - {e.detail}")
        
        elif filename.endswith(".csv"):
            # Parse CSV
            text_content = file_content.decode("utf-8")
            reader = csv.DictReader(io.StringIO(text_content))
            
            # Find phone column
            phone_column = None
            if reader.fieldnames:
                for field in reader.fieldnames:
                    if field.lower().strip() in ["phone", "phone_number", "phonenumber", "number", "tel", "telephone"]:
                        phone_column = field
                        logger.info(f"Found phone column: {field}")
                        break
            
            if phone_column is None:
                errors.append("No 'phone' or 'Phone Number' column found in CSV file")
                return valid_numbers, errors
            
            # Extract numbers
            for row_idx, row in enumerate(reader, start=2):
                phone = row.get(phone_column, "")
                if phone:
                    try:
                        validated = validate_phone(phone)
                        valid_numbers.append(validated)
                    except HTTPException as e:
                        errors.append(f"Row {row_idx}: {phone} - {e.detail}")
        
        else:
            errors.append("File must be .xlsx or .csv format")
        
        logger.info(f"Parsed file: {len(valid_numbers)} valid, {len(errors)} errors")
        return valid_numbers, errors
    
    except Exception as e:
        logger.error(f"Error parsing file: {str(e)}")
        errors.append(f"Error parsing file: {str(e)}")
        return valid_numbers, errors


def execute_bulk_job(job_id: str):
    """Background task: execute bulk calling job"""
    import time
    
    job = jobs.get(job_id)
    if not job:
        logger.error(f"Job {job_id} not found")
        return
    
    logger.info(f"Starting bulk job {job_id} with {job['total']} numbers")
    job["status"] = "running"
    job["started_at"] = datetime.now().isoformat()
    
    try:
        client = get_client()
        audio_url = get_audio_url()
        
        for idx, phone in enumerate(job["phone_numbers"]):
            if job["cancelled"]:
                logger.info(f"Bulk job {job_id} cancelled by user")
                job["status"] = "cancelled"
                break
            
            try:
                logger.info(f"[{job_id}] Calling {phone} ({idx + 1}/{job['total']})")
                
                call = client.calls.create(
                    to=phone,
                    from_=TWILIO_FROM,
                    url=f"{SERVER_URL}/twiml",
                    status_callback=f"{SERVER_URL}/call-status",
                    status_callback_method="POST",
                )
                
                result = {
                    "phone": phone,
                    "status": call.status,
                    "call_sid": call.sid,
                    "timestamp": str(call.date_created or datetime.now()),
                    "error": None,
                }
                job["results"].append(result)
                job["completed"] += 1
                
                logger.info(f"[{job_id}] Call created: {call.sid}")
            
            except Exception as e:
                logger.error(f"[{job_id}] Error calling {phone}: {str(e)}")
                result = {
                    "phone": phone,
                    "status": "failed",
                    "call_sid": None,
                    "timestamp": datetime.now().isoformat(),
                    "error": str(e),
                }
                job["results"].append(result)
                job["completed"] += 1
            
            # Delay between calls
            if idx < job["total"] - 1:
                time.sleep(BULK_CALL_DELAY)
        
        if not job["cancelled"]:
            job["status"] = "completed"
            logger.info(f"Bulk job {job_id} completed: {job['completed']}/{job['total']}")
    
    except Exception as e:
        logger.error(f"Error executing bulk job {job_id}: {str(e)}")
        job["status"] = "failed"
        job["error"] = str(e)


# ─── Routes: Single Call (Existing) ──────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "audio_ready": os.path.exists(AUDIO_FILE)}


@app.get("/debug")
def debug():
    """Debug endpoint to check configuration"""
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
        "cloudinary_configured": bool(CLOUDINARY_CLOUD_NAME and CLOUDINARY_API_KEY),
    }


@app.post("/upload-audio")
async def upload_audio(file: UploadFile = File(...)):
    """Upload reminder audio and optionally to Cloudinary"""
    logger.info(f"Audio upload requested: {file.filename}")
    if not file.filename.endswith((".mp3", ".wav", ".ogg")):
        logger.warning(f"Invalid file type: {file.filename}")
        raise HTTPException(status_code=400, detail="Only mp3, wav, or ogg files allowed")
    
    # Save locally
    dest = f"uploads/reminder{os.path.splitext(file.filename)[1]}"
    file_data = await file.read()
    with open(dest, "wb") as f:
        f.write(file_data)
    
    global AUDIO_FILE
    AUDIO_FILE = dest
    
    # Upload to Cloudinary if configured
    urls = upload_to_cloudinary(dest)
    
    # Store in audio library
    audio_id = str(uuid.uuid4())[:8]
    audio_library[audio_id] = {
        "filename": file.filename,
        "local_url": urls["local_url"],
        "cloudinary_url": urls["cloudinary_url"],
        "uploaded_at": datetime.now().isoformat(),
        "size_kb": len(file_data) / 1024,
    }
    
    logger.info(f"Audio uploaded successfully: {dest} (ID: {audio_id})")
    return {
        "message": "Audio uploaded successfully",
        "filename": dest,
        "audio_id": audio_id,
        "cloudinary_url": urls["cloudinary_url"],
    }


@app.post("/make-call")
async def make_call(phone_number: str = Form(...)):
    """Trigger an outbound call"""
    logger.info(f"Make call request: {phone_number}")
    
    if not os.path.exists(AUDIO_FILE):
        logger.error(f"Audio file not found: {AUDIO_FILE}")
        raise HTTPException(status_code=400, detail="No audio file uploaded yet. Upload your recording first.")
    
    to_number = validate_phone(phone_number)
    logger.info(f"Phone validated: {to_number}")
    
    try:
        client = get_client()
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
        error_msg = str(e)
        logger.error(f"Exception during call creation: {type(e).__name__}: {error_msg}")
        
        # Provide helpful error messages
        if "unverified" in error_msg.lower():
            detail = f"Trial account limitation: {to_number} is not verified. Verify this number in Twilio Console → Phone Numbers → Verified Caller IDs."
        elif "invalid" in error_msg.lower() and "phone" in error_msg.lower():
            detail = f"Invalid phone number format: {to_number}. Use E.164 format like +919876543210"
        else:
            detail = error_msg
        
        raise HTTPException(status_code=400, detail=detail)


@app.post("/twiml")
async def twiml():
    """TwiML instructions: play audio then hang up"""
    audio_url = get_audio_url()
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
    """Twilio webhook — updates call log"""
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


# ─── Routes: Bulk Calling ────────────────────────────────

@app.post("/upload-bulk")
async def upload_bulk(file: UploadFile = File(...)):
    """Upload Excel or CSV file for bulk calling"""
    logger.info(f"Bulk upload requested: {file.filename}")
    
    if not file.filename.endswith((".xlsx", ".csv")):
        raise HTTPException(status_code=400, detail="File must be .xlsx or .csv format")
    
    file_content = await file.read()
    valid_numbers, errors = parse_bulk_file(file_content, file.filename)
    
    if not valid_numbers:
        raise HTTPException(status_code=400, detail=f"No valid phone numbers found. Errors: {errors}")
    
    # Create job
    job_id = str(uuid.uuid4())[:12]
    job = {
        "id": job_id,
        "status": "pending",
        "total": len(valid_numbers),
        "completed": 0,
        "results": [],
        "phone_numbers": valid_numbers,
        "created_at": datetime.now().isoformat(),
        "started_at": None,
        "cancelled": False,
        "error": None,
    }
    jobs[job_id] = job
    
    logger.info(f"Bulk job created: {job_id} with {len(valid_numbers)} numbers")
    
    return {
        "job_id": job_id,
        "total_count": len(valid_numbers),
        "preview_numbers": valid_numbers[:10],
        "validation_errors": errors,
    }


@app.post("/bulk-call-start/{job_id}")
async def bulk_call_start(job_id: str, background_tasks: BackgroundTasks):
    """Start bulk calling job"""
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    
    if job["status"] != "pending":
        raise HTTPException(status_code=400, detail=f"Job is already {job['status']}")
    
    logger.info(f"Starting bulk job: {job_id}")
    background_tasks.add_task(execute_bulk_job, job_id)
    
    return {
        "job_id": job_id,
        "status": "running",
        "message": "Bulk call started",
    }


@app.get("/job-status/{job_id}")
def job_status(job_id: str):
    """Get bulk job status and progress"""
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    
    percentage = (job["completed"] / job["total"] * 100) if job["total"] > 0 else 0
    
    return {
        "id": job["id"],
        "status": job["status"],
        "total": job["total"],
        "completed": job["completed"],
        "percentage": round(percentage, 1),
        "results": job["results"],
        "created_at": job["created_at"],
        "started_at": job["started_at"],
    }


@app.post("/bulk-cancel/{job_id}")
def bulk_cancel(job_id: str):
    """Cancel bulk calling job"""
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    
    job["cancelled"] = True
    logger.info(f"Bulk job cancelled: {job_id}")
    
    return {
        "job_id": job_id,
        "status": "cancellation_requested",
        "message": "Job will stop after current call completes",
    }


@app.get("/bulk-results/{job_id}")
def bulk_results(job_id: str):
    """Download bulk call results as CSV"""
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    
    if job["status"] not in ["completed", "cancelled"]:
        raise HTTPException(status_code=400, detail=f"Job is {job['status']}, not ready for download")
    
    # Generate CSV
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Phone", "Status", "Call SID", "Timestamp"])
    
    for result in job["results"]:
        writer.writerow([
            result["phone"],
            result["status"],
            result.get("call_sid", ""),
            result["timestamp"],
        ])
    
    output.seek(0)
    
    logger.info(f"Exporting results for job {job_id}")
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=bulk_results_{job_id}.csv"},
    )


# ─── Routes: Audio Library ───────────────────────────────

@app.get("/list-audio")
def list_audio():
    """Get list of uploaded audio files"""
    return list(audio_library.values())


# ─── Health Check ───────────────────────────────────────

@app.on_event("startup")
async def startup_event():
    logger.info("🚀 Application started successfully")
    logger.info(f"Features enabled: Single Calls, Bulk Calling, Audio Library")
    if CLOUDINARY_CLOUD_NAME:
        logger.info(f"Cloudinary: ENABLED")
    else:
        logger.info(f"Cloudinary: DISABLED (local file fallback)")
