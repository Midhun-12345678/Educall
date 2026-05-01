# 🔥 IGNITE — Groups Auto Reminder System

Professional bulk calling system for automated voice reminders using Twilio. Built with FastAPI, supports batch calling via Excel/CSV, real-time progress tracking, and professional deployment splash screen.

---

## ✨ Features

### Core Functionality
- https://educall-8dhx.onrender.com
- **Single Call**: Make individual voice calls with custom audio messages
- **Bulk Calling**: Upload Excel/CSV files with phone numbers, execute bulk calls with configurable delays
- **Audio Management**: Upload custom audio files, automatic Cloudinary hosting with local fallback
- **Real-time Progress**: Live job status updates every 2 seconds with percentage tracking
- **Call History**: Complete call log with status (completed, failed, queued, cancelled)
- **CSV Export**: Download bulk job results as CSV with phone numbers and call status
- **Flexible Column Detection**: Automatically detects phone number columns (Phone, Phone Number, phone_number, etc.)
- **Phone Validation**: Auto-adds +91 country code if missing, converts to E.164 format

### Deployment Features
- **Professional Splash Screen**: Masks Render cold-start latency with animated progress bar
- **START Button**: User-initiated system check before calling begins
- **Auto-detect Live State**: Polls `/ready` endpoint to confirm backend is live
- **Smart Redirect**: Transitions from splash → main app when system ready
- **Toggle-able**: Environment variable to enable/disable splash screen

### UI/UX
- **Dark Theme**: Modern, professional dark interface with blue/green gradient accents
- **Responsive Design**: Works on desktop and mobile
- **Drag-Drop Upload**: Upload audio and bulk files with drag-and-drop
- **Real-time Validation**: Preview of phone numbers before bulk execution
- **Progress Animations**: Smooth animations for progress bars and status indicators

---

## 🏗️ Tech Stack

### Backend
- **FastAPI 0.111.0** - Modern Python web framework
- **Twilio 9.0.5** - Voice calling API
- **Cloudinary 1.40.0** - Cloud audio hosting (optional)
- **openpyxl 3.1.2** - Excel file parsing
- **python-dotenv 1.0.1** - Environment variable management
- **uvicorn 0.29.0** - ASGI server

### Frontend
- **Vanilla JavaScript** - No framework dependencies
- **HTML5/CSS3** - Responsive, dark theme design
- **Fetch API** - Real-time polling and data exchange

### Deployment
- **Render** - Free tier hosting with auto-sleep (15 min inactivity)
- **ngrok** - Local development tunneling (for Twilio callbacks)

---

## 📋 Live State Overview

### Current Endpoints
```
GET  /              → Splash screen (if SHOW_SPLASH_SCREEN=true)
GET  /main          → Main app (index.html)
GET  /ready         → Health check (returns 200 when ready)

POST /upload-audio  → Upload audio files
GET  /list-audio    → List available audio files

POST /make-call     → Single call
GET  /call-log      → Get call history

POST /upload-bulk   → Upload Excel/CSV file
POST /bulk-call-start/{job_id}  → Start bulk calling
GET  /job-status/{job_id}       → Get bulk job progress
POST /bulk-cancel/{job_id}      → Cancel bulk job
GET  /bulk-results/{job_id}     → Download results CSV
```

### Current Features Status
- ✅ Single calling (working, requires verified Twilio trial recipients)
- ✅ Bulk calling (working, supports Excel/CSV)
- ✅ Progress tracking (real-time polling every 2s)
- ✅ Audio upload (local + Cloudinary)
- ✅ Splash screen (deployment-ready)
- ✅ Environment configuration (via .env)
- ✅ Call logging (in-memory, resets on restart)

---

## 🚀 Local Setup

### Prerequisites
- Python 3.8+
- pip (Python package manager)
- Twilio Account (free trial available at twilio.com)
- ngrok (for local development tunneling)

### 1. Clone & Install
```bash
git clone https://github.com/Midhun-12345678/Educall.git
cd Educall
pip install -r requirements.txt
```

### 2. Configure Environment
Create a `.env` file in the root directory:
```env
# Twilio Credentials — from console.twilio.com
TWILIO_ACCOUNT_SID=your_account_sid
TWILIO_AUTH_TOKEN=your_auth_token
TWILIO_PHONE_NUMBER=+1234567890

# Server URL (use ngrok for local dev)
SERVER_URL=https://your-ngrok-url.ngrok-free.app

# Cloudinary (optional, for cloud audio hosting)
CLOUDINARY_CLOUD_NAME=your_cloud_name
CLOUDINARY_API_KEY=your_api_key
CLOUDINARY_API_SECRET=your_api_secret

# Bulk calling settings
BULK_CALL_DELAY=3

# Splash screen toggle
SHOW_SPLASH_SCREEN=true
```

### 3. Get Twilio Credentials
1. Go to [console.twilio.com](https://console.twilio.com)
2. Get Account SID & Auth Token from Dashboard
3. Get/create a Phone Number from Phone Numbers section
4. On trial tier: Verify recipient phone numbers before calling

### 4. Set Up ngrok (for local dev)
```bash
# Download ngrok from ngrok.com
# Run in another terminal:
ngrok http 8000
# Copy the https URL and set SERVER_URL in .env
```

### 5. Run Locally
```bash
python main.py
# Or with uvicorn directly:
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Visit `http://localhost:8000` and click **START** button.

---

## 🌐 Render Deployment

### Prerequisites
- Render account (render.com, free tier available)
- GitHub repository (this repo)
- All environment variables ready

### 1. Create Render Web Service
1. Go to [render.com/dashboard](https://render.com/dashboard)
2. Click "New +" → "Web Service"
3. Connect your GitHub repository
4. Choose branch: `main`
5. Set build command: `pip install -r requirements.txt`
6. Set start command: `uvicorn main:app --host 0.0.0.0 --port 8000`

### 2. Add Environment Variables
In Render dashboard, add these in "Environment":
```
TWILIO_ACCOUNT_SID=your_sid
TWILIO_AUTH_TOKEN=your_token
TWILIO_PHONE_NUMBER=+1234567890
SERVER_URL=https://your-render-app.onrender.com
CLOUDINARY_CLOUD_NAME=your_name
CLOUDINARY_API_KEY=your_key
CLOUDINARY_API_SECRET=your_secret
BULK_CALL_DELAY=3
SHOW_SPLASH_SCREEN=true
```

### 3. Deploy
Click "Create Web Service" → Render will auto-deploy from GitHub.

### 4. Update Twilio Webhook
In Twilio Console → Phone Numbers → Configure:
- Incoming Call Webhook: `https://your-render-app.onrender.com/callback`

### 5. After Deployment
- First request takes ~30s (Render cold start) → Splash screen masks this
- Click START button → System checks if live via `/ready` endpoint
- Progress bar animates while backend wakes up
- Auto-redirects when ready

---

## 📝 How It Works

### Single Call Flow
1. User selects audio file
2. Enters phone number
3. Click "Make Call" button
4. FastAPI sends call request to Twilio
5. Twilio dials the number
6. Audio plays automatically
7. Call logged in history

### Bulk Call Flow
1. User uploads Excel/CSV with phone numbers
2. System parses file, validates phone numbers
3. Shows preview: valid numbers + errors
4. User clicks "Start Bulk Calling"
5. Backend creates a job (UUID)
6. Job status: "pending" → "running" → "completed"/"cancelled"
7. Frontend polls `/job-status/{job_id}` every 2 seconds
8. Progress bar updates (0-100%)
9. Results table shows each call status in real-time
10. User can cancel or download results as CSV

### Splash Screen Flow
1. User visits app
2. Shows professional splash with "IGNITE" branding
3. Displays START button
4. User clicks START
5. Progress bar animates 0-100% over 10 seconds
6. Backend polling `/ready` endpoint every 500ms
7. When `/ready` returns 200 → Auto-redirect to main app
8. Or after 10s → Auto-redirect regardless
9. Main app loads with all features

---

## 🎨 UI Preview

### Splash Screen
- Professional fire emoji logo (animated float)
- "IGNITE - Groups Auto Reminder System" title
- Large START button with gradient
- Progress bar (0-100%) with glow effect
- Status text: "Warming up system" → "✓ Ready to launch"

### Main App
- Dark theme (dark blue/black background)
- Blue gradient accents
- Header with system status
- 3 Main Sections:
  - **Audio Upload**: Drag-drop audio files, preview player
  - **Single Call**: Phone input + call button
  - **Bulk Calling**: File upload + preview table + progress tracking
- **Call Log**: Real-time list of all calls

---

## 📊 File Structure

```
autocall/
├── main.py                  # FastAPI backend with all endpoints
├── static/
│   ├── index.html          # Main app UI
│   ├── splash.html         # Deployment splash screen
├── uploads/                # Local audio storage
├── .env                    # Environment variables (not in git)
├── requirements.txt        # Python dependencies
└── README.md              # This file
```

---

## 🔧 Environment Variables Reference

| Variable | Purpose | Example |
|----------|---------|---------|
| `TWILIO_ACCOUNT_SID` | Twilio account identifier | `ACab172256...` |
| `TWILIO_AUTH_TOKEN` | Twilio authentication token | `a7eacb79bb...` |
| `TWILIO_PHONE_NUMBER` | Your Twilio calling number | `+18148852586` |
| `SERVER_URL` | Public app URL (for callbacks) | `https://app.onrender.com` |
| `CLOUDINARY_CLOUD_NAME` | Cloud storage name | `dkgqaoljt` |
| `CLOUDINARY_API_KEY` | Cloud storage API key | `298953839392...` |
| `CLOUDINARY_API_SECRET` | Cloud storage API secret | `zAdDBa-EW9T...` |
| `BULK_CALL_DELAY` | Seconds between bulk calls | `3` |
| `SHOW_SPLASH_SCREEN` | Enable splash on startup | `true` or `false` |

---

## ⚙️ Configuration Tips

### Twilio Trial Limitations
- Can only call verified phone numbers
- To verify: Twilio Console → Phone Numbers → Verified Caller IDs
- Upgrade to paid for unrestricted calling

### Bulk Call Timing
- Default delay: 3 seconds between calls
- Lower for faster execution, higher to avoid rate limits
- Adjust `BULK_CALL_DELAY` in `.env`

### Cloudinary (Optional)
- Upload to cloud for better reliability
- Falls back to local file if not configured
- Set all 3 variables to enable

### Render Deployment
- Free tier: Auto-sleeps after 15 min inactivity
- Splash screen masks cold-start latency
- Upgrade to paid for always-on service

---

## 🐛 Troubleshooting

| Issue | Solution |
|-------|----------|
| Twilio errors | Verify credentials in .env, check phone numbers are verified on trial |
| Splash screen not showing | Check `.env`: `SHOW_SPLASH_SCREEN=true` |
| Audio upload fails | Ensure `uploads/` directory exists |
| Bulk jobs stuck | Check backend logs, cancel and retry |
| Render taking too long | First request wakes server, splash masks this. Check `/ready` endpoint. |

---

## 📚 API Documentation

### Health Check
```
GET /ready
Response: 200 {"status": "ready", "timestamp": "2026-05-01T..."}
```

### Single Call
```
POST /make-call
Body: {"phone": "+918765432100", "audio_id": "audio_123"}
Response: {"sid": "CA...", "status": "initiated"}
```

### Bulk Upload
```
POST /upload-bulk
Body: multipart/form-data (file: Excel/CSV)
Response: {"job_id": "uuid", "valid_numbers": 45, "errors": [], "preview": [...]}
```

### Job Status
```
GET /job-status/{job_id}
Response: {"status": "running", "total": 50, "completed": 23, "percentage": 46, "results": [...]}
```

---

## 📄 License

This project is open source. Feel free to fork, modify, and deploy!

---

## 👨‍💻 Author

Built with ❤️ for automated calling systems.

---

**Last Updated**: May 1, 2026

---

## How it works

1. You upload your 30-sec audio file via the UI
2. You enter a phone number and click "Call Now"
3. FastAPI calls Twilio API → Twilio dials the number
4. When the call connects, Twilio fetches `/twiml` from your server
5. TwiML tells Twilio to play your audio file
6. Call ends automatically when audio finishes

---

## Deployment (production)

For production, deploy FastAPI to Railway/Render/EC2 and set `SERVER_URL` to your live domain. No ngrok needed.

```bash
# Example: Railway
railway up
```

---

## Phone number format

Always use E.164 format:
- India: `+919876543210`
- US: `+12025551234`

---

## Twilio pricing (approximate)

- Outbound call to India mobile: ~$0.013/min
- Twilio number (US): ~$1.15/month
- Trial account gives $15 free credit

---

## Files

```
autocall/
├── main.py           # FastAPI backend
├── requirements.txt
├── .env.example      # Environment variables template
├── static/
│   └── index.html    # Web UI
└── uploads/          # Your audio files go here
```
