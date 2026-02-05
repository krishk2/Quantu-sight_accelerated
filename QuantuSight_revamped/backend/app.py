# app4.py
import os
import time
import json
import logging
import csv
import pathlib
import uuid
import numpy as np
import requests
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv
from flask import Flask, session, abort, redirect, request, render_template, jsonify, url_for, send_file
from flask_cors import CORS
from pymongo import MongoClient
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash

# Google Auth
from google.oauth2 import id_token
from google_auth_oauthlib.flow import Flow
import cachecontrol
import google.auth.transport.requests

# Qiskit
from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2 as Sampler
from qiskit import QuantumCircuit
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_aer import AerSimulator
# from qiskit.primitives import Sampler # Removed incorrect import

# Blueprints
from blueprints.quantum_jobs_blueprint import quantum_jobs_bp
from blueprints.rotation import rotate_bp, start_rotation_watcher, auto_rotate
from blueprints.local_sim import FAKE_BACKENDS, recognize_algorithm

# Known Backends & Qubit Counts (Active & Retired) to prevent N/A
KNOWN_RETIRED_BACKENDS = {
    # Active
    "ibm_brisbane": 127, "ibm_kyoto": 127, "ibm_osaka": 127, "ibm_sherbrooke": 127,
    "ibm_torino": 133, "ibm_fevr": 127, "ibm_nazca": 127, "ibm_cusco": 127, "ibm_strasbourg": 156,
    "ibm_brisbane": 127, "ibm_kyoto": 127, "ibm_osaka": 127, "ibm_sherbrooke": 127,
    "ibm_torino": 133, "ibm_fevr": 127, "ibm_nazca": 127, "ibm_cusco": 127, "ibm_strasbourg": 156,
    "ibm_kawasaki": 127, "ibm_quebec": 127, "ibm_rensselaer": 127, 
    "ibm_fez": 127, "ibm_marrakesh": 156, # Added requested backends 
    # Retired / Legacy
    "ibmq_manila": 5, "ibmq_quito": 5, "ibmq_belem": 5, "ibmq_lima": 5,
    "ibmq_santiago": 5, "ibmq_bogota": 5, "ibmq_jakarta": 7, "ibmq_guadalupe": 16,
    "ibm_washington": 127, "ibm_ithaca": 65, "ibm_hanoi": 27, "ibm_cairo": 27,
    "ibm_auckland": 27, "ibm_perth": 7, "ibm_lagos": 7, "ibm_nairobi": 7,
    "simulator_statevector": "Sim", "ibmq_qasm_simulator": "Sim", 
    "simulator_stabilizer": "Sim", "simulator_mps": "Sim", "simulator_extended_stabilizer": "Sim"
}

# ===========================
# Configuration & Setup
# ===========================
load_dotenv()

# Environment Variables
IBM_API_TOKEN = os.getenv("IBM_API_TOKEN", "").strip()
ALLOWED_ORIGIN = os.getenv("ALLOWED_ORIGIN", "*")
CACHE_TTL = int(os.getenv("CACHE_TTL", "300"))
RETRIES = int(os.getenv("RETRIES", "4"))
BACKOFF_FACTOR = float(os.getenv("BACKOFF_FACTOR", "1"))
PORT = int(os.getenv("PORT", "5000"))
MONGO_URI = os.getenv("MONGO_URI")
APP_SECRET = os.getenv("APP_SECRET", "super_secret_key")
GOOGLE_CLIENT_ID = os.getenv("CLIENT_ID")
IBM_INSTANCE_CRN = os.getenv("IBM_INSTANCE_CRN", "").strip()

if not MONGO_URI:
    raise Exception("❌ Missing MONGO_URI in .env")

# Logging Setup
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# Database Setup
client = MongoClient(MONGO_URI)
db = client["flask_google_auth"]
users_collection = db["users"]

# Flask App Setup
app = Flask(__name__, template_folder="templates")
app.secret_key = APP_SECRET
os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"  # for localhost development

client_secrets_file = os.path.join(pathlib.Path(__file__).parent, "client_secret.json")

# CORS Setup
# Allow cross-origin requests for /api/* (adjust ALLOWED_ORIGIN in .env for dev)
CORS(app, resources={r"/api/*": {"origins": ALLOWED_ORIGIN}})

# Register Blueprints
app.register_blueprint(quantum_jobs_bp, url_prefix="/quantum")
app.register_blueprint(rotate_bp, url_prefix="/api")

# ===========================
# Service Initialization
# ===========================

# Cache Setup
CACHE_DIR = Path("cache")
CACHE_DIR.mkdir(parents=True, exist_ok=True)
CACHE_FILE = CACHE_DIR / "jobs_cache.json"

service = None

def initialize_quantum_service():
    """Initialize quantum service with retry logic."""
    global service
    
    if not IBM_API_TOKEN:
        logging.warning("No IBM_API_TOKEN set in .env")
        return False
        
    try:
        service_args = {
            "channel": "ibm_quantum_platform",
            "token": IBM_API_TOKEN,
            "overwrite": True
        }
        if IBM_INSTANCE_CRN:
            service_args["instance"] = IBM_INSTANCE_CRN

        QiskitRuntimeService.save_account(**service_args)
        
        init_args = {"channel": "ibm_quantum_platform"}
        if IBM_INSTANCE_CRN:
            init_args["instance"] = IBM_INSTANCE_CRN
            
        service = QiskitRuntimeService(**init_args)
        return True
    except Exception as e:
        logging.error(f"❌ Could not initialize QiskitRuntimeService: {e}")
        
        # Check if it's an authentication error that rotation can fix
        error_msg = str(e).lower()
        if any(keyword in error_msg for keyword in ['auth', 'token', 'expired', 'invalid', '401', '403']):
            logging.info("🔑 Authentication error detected - attempting auto-rotation...")
            try:
                rotation_result = auto_rotate()
                if rotation_result["status"] == "success":
                    # Reload environment and retry
                    load_dotenv(override=True)
                    new_token = os.getenv("IBM_API_TOKEN", "").strip()
                    QiskitRuntimeService.save_account(
                        channel="ibm_quantum_platform", 
                        token=new_token, 
                        overwrite=True
                    )
                    service = QiskitRuntimeService(channel="ibm_quantum_platform")
                    logging.info("✅ QiskitRuntimeService initialized after auto-rotation.")
                    return True
            except Exception as rotation_error:
                logging.error(f"Auto-rotation also failed: {rotation_error}")
            
        return False

# Initialize Service
service_initialized = initialize_quantum_service()

# Start Rotation Watcher
try:
    start_rotation_watcher()
except Exception as e:
    logging.error(f"Failed to start rotation watcher: {e}")

# ===========================
# Auth Decorator
# ===========================
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user' not in session:
            return redirect(url_for('login_page', toast="auth_required"))
        return f(*args, **kwargs)
    return decorated_function

# ===========================
# Helper Functions
# ===========================

# ... (Helper Functions omitted for brevity, keeping file intact) ...

# ===========================
# Routes: Views
# ===========================

@app.route("/")
def index():
    # User requested project starts at Home
    return render_template("home.html", user=session.get('user'))

@app.route("/login")
def login_page():
    if 'user' in session:
        return redirect("/dashboard")
    return render_template("login.html")

@app.route("/home")
def home():
    return render_template("home.html", user=session.get('user'))
# ===========================

def get_qubit_prop(props, qubit, *names):
    """Try multiple property names safely and return first valid value."""
    for name in names:
        try:
            val = props.qubit_property(qubit, name)
            if isinstance(val, tuple):
                return val[0]
            if val is not None:
                return val
        except Exception:
            continue
    return None

def safe_call(obj, attr):
    """Safely get an attribute, calling it if callable."""
    v = getattr(obj, attr, None)
    try:
        return v() if callable(v) else v
    except Exception:
        return None

def _format_creation(dt):
    if not dt:
        return None
    try:
        return dt.strftime("%Y-%m-%d %H:%M:%S%z") if hasattr(dt, "strftime") else str(dt)
    except Exception:
        return str(dt)

def save_cache(data):
    payload = {"timestamp": int(time.time()), "data": data}
    try:
        with open(CACHE_FILE, "w") as f:
            json.dump(payload, f)
        logging.info("Saved cache (%d items)", len(data))
    except Exception as e:
        logging.exception("Failed to save cache: %s", e)

def load_cache():
    if not CACHE_FILE.exists():
        return None
    try:
        with open(CACHE_FILE, "r") as f:
            payload = json.load(f)
        payload["age"] = int(time.time()) - int(payload.get("timestamp", 0))
        return payload
    except Exception as e:
        logging.exception("Failed to load cache: %s", e)
        return None

def extract_counts(res):
    return res[0].data.c.get_counts()

def shrink_counts(counts, top_n=10, normalize=True):
    if not counts:
        return {}
    if not isinstance(counts, dict):
        counts = dict(counts)
    total = sum(counts.values())
    sorted_counts = Counter(counts).most_common()
    top_counts = dict(sorted_counts[:top_n])
    if len(sorted_counts) > top_n:
        others_sum = sum(v for _, v in sorted_counts[top_n:])
        top_counts["others"] = others_sum
    if normalize and total > 0:
        top_counts = {k: v / total for k, v in top_counts.items()}
    return top_counts

def shrink_labels(counts, max_len=16):
    new_counts, label_map = {}, {}
    for k, v in counts.items():
        if k == "others":
            new_label = "others"
        else:
            new_label = k if len(k) <= max_len else k[:max_len//2] + "..." + k[-max_len//2:]
        new_counts[new_label] = v
        label_map[new_label] = k
    return new_counts, label_map

# ===========================
# REST API Helpers
# ===========================

def get_ibm_bearer_token(api_key):
    """Exchange API key for a Bearer token."""
    try:
        res = requests.post(
            "https://iam.cloud.ibm.com/identity/token",
            data={
                "grant_type": "urn:ibm:params:oauth:grant-type:apikey",
                "apikey": api_key,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=10
        )
        res.raise_for_status()
        return res.json().get("access_token")
    except Exception as e:
        logging.error(f"❌ Failed to exchange IBM API Key for Bearer token: {e}")
        return None

def fetch_jobs_via_rest(limit=15, user_token=None):
    """
    Fetch jobs directly via specific region REST API.
    Uses user_token if provided, otherwise falls back to environment token.
    """
    # Prefer user session key, then passed token, then env var
    token_to_use = user_token or session.get('ibm_api_key') or IBM_API_TOKEN
    
    token = get_ibm_bearer_token(token_to_use)
    if not token:
        logging.error("Could not obtain bearer token for REST API.")
        return []

    # Try specific region endpoints where jobs are likely hosted
    # Typically Qiskit Runtime spans regions, but us-east is common.
    # We will try the global/us-east endpoint used by Runtime.
    endpoints = [
        #"https://api.quantum-computing.ibm.com/v1/jobs",
        "https://us-east.quantum-computing.cloud.ibm.com/jobs"
    ]
    
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    
    # If we have an instance CRN, include it (Runtime often needs it)
    if IBM_INSTANCE_CRN:
        headers["Service-CRN"] = IBM_INSTANCE_CRN

    jobs_data = []
    
    for url in endpoints:
        try:
            logging.info(f"Fetching jobs from REST endpoint: {url}")
            resp = requests.get(
                url, 
                headers=headers, 
                params={"limit": limit, "descending": "true"},
                timeout=20
            )
            
            logging.info(f"REST Status: {resp.status_code}")
            if resp.status_code != 200:
                logging.warning(f"REST Error Body: {resp.text}")

            if resp.status_code == 200:
                data = resp.json()
                # API typically returns {"jobs": [...]} or {"data": [...]}
                if "jobs" in data:
                    jobs_data = data["jobs"]
                    break
                elif "data" in data:
                    jobs_data = data["data"]
                    break
        except Exception as e:
            logging.warning(f"Failed to fetch from {url}: {e}")
            continue

    results = []
    for j in jobs_data:
        try:
            # 1. Parse Date
            c_date = j.get("created") or j.get("creation_date")
            
            # 2. Parse Backend & Qubits
            b_val = j.get("backend")
            b_name = b_val if isinstance(b_val, str) else b_val.get("name", "unknown") if isinstance(b_val, dict) else "unknown"
            
            # Strict Qubit Mapping
            qubits = KNOWN_RETIRED_BACKENDS.get(b_name, 127) # Default to 127 for modern if unknown
            if "simulator" in b_name:
                qubits = "Sim"

            # 3. Parse Status
            # Check 'state' object first (from screenshot), then 'status' string
            state_obj = j.get("state", {})
            status_val = state_obj.get("status") if isinstance(state_obj, dict) else j.get("status")
            if not status_val: status_val = "UNKNOWN"
            
            # 4. Parse User
            user_id = j.get("user_id", "Current User")
            
            # 5. Parse Program
            prog_obj = j.get("program", {})
            program_id = prog_obj.get("id") if isinstance(prog_obj, dict) else "qiskit"
            
            # 6. Parse Usage/Cost
            usage = j.get("usage", {})
            q_seconds = usage.get("quantum_seconds", 0)
            cost = j.get("cost", 0)

            results.append({
                "job_id": j.get("id"),
                "backend": b_name,
                "status": str(status_val).upper(),
                "creation_date": str(c_date),
                "shots": 4000,           # Standard default as minimal info in list
                "qubits": qubits,
                "user": user_id,         # New field
                "program": program_id,   # New field
                "usage": f"{q_seconds}s",# New field
                "cost": cost,            # New field
                "execution_time": q_seconds,
                "counts": None, 
                "circuit": "Qiskit Circuit" # Placeholder logic
            })
        except Exception as e:
            logging.warning(f"Error parsing job item: {e}")
            continue
            
    return results[:limit]

# Fallback wrapper
def fetch_with_retries(limit=10, include_counts=False):
    # If include_counts is requested, we might need the SDK or deeper API calls, 
    # but for now we default to REST for the list.
    try:
        return fetch_jobs_via_rest(limit=limit)
    except Exception as e:
        logging.error(f"REST fetch failed: {e}")
        return []

def create_flow(redirect_uri):
    return Flow.from_client_secrets_file(
        client_secrets_file=client_secrets_file,
        scopes=[
            "https://www.googleapis.com/auth/userinfo.profile",
            "https://www.googleapis.com/auth/userinfo.email",
            "openid",
        ],
        redirect_uri=redirect_uri,
    )

# ===========================
# Routes: Views
# ===========================

@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("index.html", user=session.get('user')) # Pass user context

@app.route("/quantum_jobs")
@login_required
def quantum_jobs():
    return render_template("quantum_job.html", user=session.get('user'))

@app.route("/local")
@login_required
def local_sim():
    return render_template("local_sim.html", user=session.get('user'))

@app.route("/calibration")
@login_required
def calibration_page():
    # Default to a known stable backend (switched from osaka to fez per user request)
    return redirect(url_for('calibration_dynamic', backend_name='ibm_fez'))


# ===========================
# Routes: Auth API
# ===========================

@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json()
    email = data.get("email")
    password = data.get("password")

    user = users_collection.find_one({"email": email})
    if not user or not check_password_hash(user.get("password", ""), password):
        return jsonify({"message": "Invalid email or password"}), 401

    # Save session data
    session["google_id"] = user.get("user_oauth_id", str(user["_id"]))
    session["name"] = user["username"]
    session["email"] = user["email"]
    session["user"] = {
        "name": user.get("name", "User"),
        "email": user["email"],
        "id": str(user["_id"])
    }
    # CRITICAL: Load API Key from DB into session
    if user.get("ibm_api_key"):
        session["ibm_api_key"] = user["ibm_api_key"]

    return jsonify({
        "message": "Login successful",
        "api_key": user.get("ibm_api_key") # Send to frontend to decide redirect logic
    })

@app.route("/api/auth/save-api", methods=["POST"])
def save_ibm_api():
    data = request.get_json()
    email = data.get("email")
    api_key = data.get("apiKey")

    if not email or not api_key:
        return jsonify({"message": "Email and API key are required"}), 400

    user = users_collection.find_one({"email": email})
    if not user:
        return jsonify({"message": "User not found"}), 404

    # Update MongoDB record
    users_collection.update_one(
        {"email": email},
        {"$set": {"ibm_api_key": api_key}}
    )

    return jsonify({"message": "IBM Quantum API key saved successfully!"})

@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json()
    username = data.get("username")
    email = data.get("email")
    password = data.get("password")

    if users_collection.find_one({"email": email}):
        return jsonify({"error": "Email already registered"}), 400

    users_collection.insert_one({
        "username": username,
        "email": email,
        "password": generate_password_hash(password),
        "oauth_provider": "local",
    })
    return jsonify({"message": "Registration successful"})

@app.route("/api/user/update", methods=["POST"])
@login_required
def update_profile():
    data = request.get_json()
    new_name = data.get("name")
    new_api_key = data.get("apiKey")
    
    updates = {}
    if new_name:
        updates["username"] = new_name
    if new_api_key:
        updates["ibm_api_key"] = new_api_key
        
    if not updates:
        return jsonify({"message": "No changes provided"}), 400
        
    try:
        user_email = session.get("email")
        users_collection.update_one(
            {"email": user_email},
            {"$set": updates}
        )
        
        # Update session immediately
        if new_name:
            session["name"] = new_name
            session["user"]["name"] = new_name
        if new_api_key:
            session["ibm_api_key"] = new_api_key
            
        return jsonify({"success": True, "message": "Profile updated successfully"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route("/api/auth/google")
def api_google_auth():
    # Use dynamic URL for callback (works on localhost AND production)
    redirect_uri = url_for('google_callback', _external=True)
    
    # Force HTTPS for production (Render/Heroku/etc)
    if not redirect_uri.startswith('https') and 'localhost' not in redirect_uri:
        redirect_uri = redirect_uri.replace('http', 'https')

    flow = create_flow(redirect_uri)
    authorization_url, state = flow.authorization_url()
    session["state"] = state
    return redirect(authorization_url)

@app.route("/api/auth/google/callback")
def google_callback():
    # Use dynamic URL for callback matching
    redirect_uri = url_for('google_callback', _external=True)
    
    # Force HTTPS for production
    if not redirect_uri.startswith('https') and 'localhost' not in redirect_uri:
        redirect_uri = redirect_uri.replace('http', 'https')

    flow = create_flow(redirect_uri)

    # Fetch token
    flow.fetch_token(authorization_response=request.url)
    credentials = flow.credentials

    request_session = requests.session()
    cached_session = cachecontrol.CacheControl(request_session)
    token_request = google.auth.transport.requests.Request(session=cached_session)

    # Verify ID token
    id_info = id_token.verify_oauth2_token(
        id_token=credentials._id_token,
        request=token_request,
        audience=GOOGLE_CLIENT_ID,
    )

    # Upsert user in MongoDB
    user = users_collection.find_one({"user_oauth_id": id_info["sub"]})
    if not user:
        users_collection.insert_one({
            "user_oauth_id": id_info["sub"],
            "username": id_info.get("name"),
            "email": id_info.get("email"),
            "picture": id_info.get("picture"),
            "oauth_provider": "google",
            "ibm_api_key": None  # Key not provided yet
        })
        user = users_collection.find_one({"user_oauth_id": id_info["sub"]})
    else:
        # Update existing user info
        users_collection.update_one(
            {"user_oauth_id": id_info["sub"]},
            {"$set": {
                "username": id_info.get("name"),
                "email": id_info.get("email"),
                "picture": id_info.get("picture"),
            }}
        )

    # Store session
    session["google_id"] = id_info["sub"]
    session["name"] = id_info.get("name")
    session["email"] = id_info.get("email")
    session["user"] = {
        "name": id_info.get("name"),
        "email": id_info.get("email"),
        "picture": id_info.get("picture"),
        "id": str(user["_id"] if user else "")
    }

    # Get IBM API key if exists
    api_key = user.get("ibm_api_key") if user else None
    
    if api_key:
        session["ibm_api_key"] = api_key
        return redirect("/home")
    else:
        return redirect(url_for('login_page') + "?prompt_api=1")

@app.route("/api/get-email")
def get_email():
    return jsonify({"email": session.get("email")})

@app.route("/api/auth/forgot-password", methods=["POST"])
def forgot_password():
    data = request.get_json()
    email = data.get("email")
    user = users_collection.find_one({"email": email})
    if not user:
        return jsonify({"error": "Email not found"}), 404

    # In production → send email with reset token
    return jsonify({"message": "Password reset link sent to email"})

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/api/validate-token", methods=["POST"])
def validate_token_proxy():
    """
    Proxy endpoint to validate IBM Quantum API Key server-side.
    This avoids CORS issues when calling IBM IAM directly from the browser.
    """
    data = request.get_json()
    api_key = data.get("token") or data.get("apiKey")
    
    if not api_key:
        return jsonify({"success": False, "error": "No API key provided"}), 400

    # usage the existing helper which calls requests.post
    bearer = get_ibm_bearer_token(api_key)
    
    if bearer:
        return jsonify({"success": True})
    else:
        return jsonify({"success": False, "error": "Invalid or expired API Key"}), 400


# ===========================
# Routes: API
# ===========================

@app.route("/api/jobs", methods=["GET"])
@login_required
def api_jobs():
    try:
        limit = request.args.get("limit", "15")
        include_counts = request.args.get("include_counts", "false").lower() == "true"

        if limit == "max":
            limit = 50
        else:
            try:
                limit = int(limit)
            except (ValueError, TypeError):
                limit = 15
            
        # Pass current user's token implicitly via session check in helper
        jobs = fetch_with_retries(limit=limit, include_counts=include_counts)
        
        # Add 'fallback' flag if empty and cache exists
        if not jobs:
             cache = load_cache()
             if cache:
                 return jsonify({"data": cache["data"], "last_updated": cache["timestamp"], "fallback": True})

        return jsonify({"data": jobs})

    except Exception as live_exc:
        logging.warning("Live fetch failed: %s — trying cache.", live_exc)
        cached = load_cache()
        if cached:
            is_stale = cached.get("age", 999999) > CACHE_TTL
            return jsonify({
                "data": cached.get("data"),
                "fallback": True,
                "last_updated": cached.get("timestamp"),
                "stale": bool(is_stale),
                "cache_age_seconds": cached.get("age", 0)
            })
        return jsonify({"error": "Live data unavailable and no cached data present."}), 503

@app.route("/api/health", methods=["GET"])
def health_check():
    st = {"server": "ok", "ibm_api": None, "cache_present": CACHE_FILE.exists()}
    st["ibm_api"] = "initialized" if service else "not_initialized"
    
    if service:
        try:
            service.backends()  # Test the service
            st["service_working"] = True
        except:
            st["service_working"] = False
            
    if CACHE_FILE.exists():
        cached = load_cache()
        st["cache_timestamp"] = cached.get("timestamp")
        st["cache_age_seconds"] = cached.get("age")
    return jsonify(st)

@app.route('/api/validate-token', methods=['POST'])
def validate_token_endpoint():
    try:
        data = request.json
        token = data.get('token')
        
        if not token:
            return jsonify({'error': 'No token provided'}), 400
            
        # Attempt to initialize service with new token
        try:
            # We don't save it yet, just verify connectivity
            QiskitRuntimeService(channel="ibm_quantum", token=token)
            return jsonify({'success': True, 'message': 'Token is valid! connection established.'})
        except Exception as e:
            return jsonify({'error': f"Validation failed: {str(e)}"}), 401

    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route("/api/credits", methods=["GET"])
def get_credits():
    try:
        usage = service.usage()
        remaining_seconds = usage.get("usage_remaining_seconds", 0)
        remaining_minutes = round(remaining_seconds / 60, 2)  # convert to minutes
        return jsonify({"remaining_minutes": remaining_minutes})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/job/<job_id>/result", methods=["GET"])
def api_job_result(job_id):
    """Fetch full result (counts, shots, metadata) for a single job with robust SDK handling."""
    if not service:
        return jsonify({"error": "IBM service not initialized"}), 503
    
    # helper for robust attribute access
    def safe_get(obj, attr, default=None):
        try:
            val = getattr(obj, attr, default)
            if callable(val):
                return val()
            return val
        except:
            return default

    # helper to recursively convert numpy types to native python types
    def to_python(obj):
        if isinstance(obj, np.ndarray):
            return to_python(obj.tolist())
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            return float(obj)
        if isinstance(obj, (np.bool_, bool)):
            return bool(obj)
        if isinstance(obj, np.generic): # Catch-all for other numpy scalars
            return str(obj)
        if isinstance(obj, list):
            return [to_python(i) for i in obj]
        if isinstance(obj, dict):
            return {k: to_python(v) for k, v in obj.items()}
        return obj

    try:
        job = service.job(job_id)
        
        # Safe Metadata Extraction
        jid = safe_get(job, "job_id") or safe_get(job, "id") or job_id
        
        # Backend Name
        b_obj = safe_get(job, "backend")
        b_name = safe_get(b_obj, "name", "unknown") if b_obj else "unknown"
        if not isinstance(b_name, str): b_name = str(b_name)
            
        # Status
        status_enum = safe_get(job, "status")
        status_str = safe_get(status_enum, "name") if hasattr(status_enum, "name") else str(status_enum)
        
        # Qubits (Map)
        qubits = KNOWN_RETIRED_BACKENDS.get(b_name, 127)
        if "simulator" in b_name: qubits = "Sim"

        # Creation Date
        raw_date = safe_get(job, "creation_date")
        c_date = _format_creation(raw_date)

        # Usage
        q_seconds = 0
        try:
            metrics = job.metrics()
            usage = metrics.get("usage", {})
            q_seconds = usage.get("quantum_seconds", 0)
        except: pass
            
        # Shots
        shots = 4000
        try:
           inp = job.inputs
           if inp and "pubs" in inp: shots = inp["pubs"][0][2]
        except: pass

        # Program ID
        prog_id = safe_get(job, "program_id", "qiskit")
        
        # Load Result (Expensive part)
        counts = {}
        metadata = {}
        estimator_data = None
        
        try:
            res = job.result()
            logging.info(f"Job Result Type: {type(res)}")
            
            # Check for Estimator V2 format (PUBResult) - Generic Sequence Check
            # PrimitiveResult is a sequence, not necessarily a list
            if hasattr(res, "__len__") and len(res) > 0:
                first_pub = res[0]
                # logging.info(f"First PUB type: {type(first_pub)}, dir: {dir(first_pub)}")
                
                if hasattr(first_pub, "data") and hasattr(first_pub.data, "evs"):
                    # Extract Expectation Values
                    evs = first_pub.data.evs
                    stds = first_pub.data.stds
                    estimator_data = {
                        "values": evs,
                        "stds": stds,
                        "metadata": getattr(first_pub, "metadata", {})
                    }
                elif hasattr(first_pub, "data") and hasattr(first_pub.data, "meas"):
                     counts = first_pub.data.meas.get_counts()
            
            # Fallback Check for Sampler V1/V2 if not caught above
            if not counts and not estimator_data:
                 if hasattr(res, "get_counts"):
                     counts = res.get_counts()

            # Global Metadata
            metadata = getattr(res, "metadata", {})

        except Exception as e:
            logging.warning("Result fetch error (might be ignored for partial data): %s", e)

        response_data = {
            "job_id": jid,
            "backend": b_name,
            "status": status_str.upper(),
            "creation_date": c_date,
            "counts": counts,
            "estimator_data": estimator_data,
            "metadata": metadata,
            "qubits": qubits,
            "shots": shots,
            "usage": f"{q_seconds}s",
            "cost": 0,
            "user": "Current User",
            "program": prog_id,
            "execution_time": q_seconds
        }
        
        # Convert EVERYTHING to python native types
        return jsonify(to_python(response_data))
        
    except Exception as e:
        logging.exception("Failed to fetch job result: %s", e)
        return jsonify({"error": str(e)}), 500

@app.route("/api/job/<job_id>/histogram")
def job_histogram(job_id):
    try:
        job = service.job(job_id)
        res = job.result()
        counts = extract_counts(res)

        shrunk = shrink_counts(counts, top_n=10, normalize=True)
        short_labels, label_map = shrink_labels(shrunk, max_len=16)

        return jsonify({
            "counts": short_labels,
            "label_map": label_map,
            "full_counts": counts,
            "debug_shrunk": shrunk
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ===========================
# Routes: Calibration
# ===========================

@app.route("/download_calibration")
def download_calibration():
    if not service:
        return jsonify({"error": "IBM service not initialized"}), 503

    try:
        # Pick first available backend
        backend_list = service.backends()
        if not backend_list:
            return jsonify({"error": "No backends available"}), 404
        backend_name = backend_list[0].name
        backend = service.backend(backend_name)
        props = backend.properties()

        # CSV headers
        headers = [
            "Qubit", "T1 (us)", "T2 (us)", "Readout assignment error",
            "Prob meas0 prep1", "Prob meas1 prep0", "Readout length (ns)",
            "ID error", "Single-qubit gate length (ns)", "RX error",
            "Z-axis rotation (rz) error", "√x (sx) error",
            "Pauli-X error", "CZ error", "Gate length (ns)", "RZZ error"
        ]

        # Write CSV
        if os.environ.get('VERCEL_REGION'):
             csv_file = "/tmp/calibration.csv"
        else:
             csv_file = "calibration.csv"

        with open(csv_file, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for q in range(len(props.qubits)):
                row = [
                    q,
                    get_qubit_prop(props, q, "T1"),
                    get_qubit_prop(props, q, "T2"),
                    get_qubit_prop(props, q, "readout_assignment_error"),
                    get_qubit_prop(props, q, "prob_meas0_prep1"),
                    get_qubit_prop(props, q, "prob_meas1_prep0"),
                    get_qubit_prop(props, q, "readout_length"),
                    get_qubit_prop(props, q, "id_error"),
                    get_qubit_prop(props, q, "sx_length"),
                    get_qubit_prop(props, q, "rx_error"),
                    get_qubit_prop(props, q, "rz_error"),
                    get_qubit_prop(props, q, "sx_error"),
                    get_qubit_prop(props, q, "x_error"),
                    get_qubit_prop(props, q, "cz_error"),
                    get_qubit_prop(props, q, "gate_length"),
                    get_qubit_prop(props, q, "rzz_error")
                ]
                writer.writerow(row)

        return send_file(csv_file, as_attachment=True)
    except Exception as e:
        logging.exception("Failed to generate calibration CSV: %s", e)
        return jsonify({"error": str(e)}), 500

@app.route("/api/calibration/<backend_name>")
def calibration_data(backend_name):
    try:
        backend = service.backend(backend_name)
        props = backend.properties()
        config = backend.configuration()
        status = backend.status()

        details = {
            "name": backend_name,
            "qubits": config.num_qubits,
            "basis_gates": config.basis_gates,
            "version": getattr(config, "version", "N/A"),
            "status": "Online" if status.operational else "Offline",
            "pending_jobs": status.pending_jobs,
            "backend_version": backend.version,
            "last_update": props.last_update_date.isoformat() if props.last_update_date else None,
        }

        # collect median values
        try:
            details["median_t1"] = float(np.median([
                m.value for q in props.qubits for m in q if m.name == "T1"
            ]))
            details["median_t2"] = float(np.median([
                m.value for q in props.qubits for m in q if m.name == "T2"
            ]))
            details["median_readout_error"] = float(np.median([
                m.value for q in props.qubits for m in q if m.name in ["readout_error","readout_assignment_error"]
            ]))
        except Exception:
            details["median_t1"] = details["median_t2"] = details["median_readout_error"] = None

        # calibration data per qubit (include ALL metrics)
        qubit_data = []
        for i, q in enumerate(props.qubits):
            entry = {"Qubit": i}
            for m in q:  # each Measurement/Calibration param
                entry[m.name] = m.value
            qubit_data.append(entry)

        return jsonify({"details": details, "calibration": qubit_data})

    except Exception as e:
        return jsonify({"error": str(e)})


@app.route("/calibration/<backend_name>")
def calibration_dynamic(backend_name):
    if not service:
        return render_template("error.html", message="IBM service not initialized")

    try:
        backend = service.backend(backend_name)
        props = backend.properties()

        # Build calibration data
        data = []
        for q in range(len(props.qubits)):
            qubit_data = {
                "qubit": q,
                "T1": get_qubit_prop(props, q, "T1"),
                "T2": get_qubit_prop(props, q, "T2"),
                "readout_error": get_qubit_prop(props, q, "readout_assignment_error", "readout_error"),
                "prob_meas0_prep1": get_qubit_prop(props, q, "prob_meas0_prep1"),
                "prob_meas1_prep0": get_qubit_prop(props, q, "prob_meas1_prep0")
            }
            data.append(qubit_data)

        # Stats
        readout_errors = [q["readout_error"] for q in data if q["readout_error"] is not None]
        stats = {
            "median_error": float(np.median(readout_errors)) if readout_errors else None,
            "min_error": float(min(readout_errors)) if readout_errors else None,
            "max_error": float(max(readout_errors)) if readout_errors else None
        }

        # Connections
        connections = []
        coupling_map = backend.configuration().coupling_map
        for edge in coupling_map:
            q0, q1 = edge
            try:
                cz_error = get_qubit_prop(props, (q0, q1), "cx_error", "cz_error")
            except Exception:
                cz_error = None
            connections.append([q0, q1, cz_error or 0.01])

        return render_template(
            "calibration.html",
            backend=backend_name,
            data=data,
            stats=stats,
            connections=connections
        )
    except Exception as e:
        logging.exception("Calibration fetch failed for %s", backend_name)
        return render_template("error.html", message=str(e))

@app.route("/download_calibration/<backend_name>")
def download_calibration_backend(backend_name):
    if not service:
        return jsonify({"error": "IBM service not initialized"}), 503
    try:
        backend = service.backend(backend_name)
        props = backend.properties()

        headers = [
            "Qubit", "T1 (us)", "T2 (us)", "Readout error",
            "Prob meas0 prep1", "Prob meas1 prep0"
        ]

        csv_file = f"calibration_{backend_name}.csv"
        with open(csv_file, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for q in range(len(props.qubits)):
                row = [
                    q,
                    get_qubit_prop(props, q, "T1"),
                    get_qubit_prop(props, q, "T2"),
                    get_qubit_prop(props, q, "readout_assignment_error", "readout_error"),
                    get_qubit_prop(props, q, "prob_meas0_prep1"),
                    get_qubit_prop(props, q, "prob_meas1_prep0"),
                ]
                writer.writerow(row)

        return send_file(csv_file, as_attachment=True)
    except Exception as e:
        logging.exception("CSV generation failed for %s", backend_name)
        return jsonify({"error": str(e)}), 500


# ===========================
# Routes: Simulation
# ===========================

@app.route('/simulate', methods=['POST'])
def simulate():
    payload = request.json
    if not payload:
        return "Missing payload", 400

    circuit_json = payload.get('circuit')
    backend_choice = payload.get('backend', 'aer')

    if not circuit_json:
        return "Missing circuit data", 400

    nqubits = int(circuit_json.get('nqubits', 2))
    nsteps = int(circuit_json.get('nsteps', 1))
    cells = circuit_json.get('cells', [])

    # Create an empty QC with classical bits for measurement
    qc = QuantumCircuit(nqubits, nqubits)

    # Helper: build a quick lookup by (row, col)
    grid_lookup = {}
    for cell in cells:
        key = (int(cell['row']), int(cell['col']))
        grid_lookup[key] = cell

    # Iterate columns in time order, building circuit step-by-step
    for col in range(nsteps):
        # Handle CX pairs
        control = None
        target = None
        for r in range(nqubits):
            cell = grid_lookup.get((r, col))
            if cell and cell.get('gate') == 'cx':
                if cell.get('role') == 'control':
                    control = r
                elif cell.get('role') == 'target':
                    target = r
        if control is not None and target is not None:
            qc.cx(control, target)

        # Single-qubit gates
        for r in range(nqubits):
            cell = grid_lookup.get((r, col))
            if not cell:
                continue
            g = cell.get('gate')
            if g == 'cx':
                continue
            from math import pi
            if g == 'h': qc.h(r)
            elif g == 'x': qc.x(r)
            elif g == 'y': qc.y(r)
            elif g == 'z': qc.z(r)
            elif g == 'rx': qc.rx(pi/4, r)
            elif g == 'ry': qc.ry(pi/4, r)
            elif g == 'rz': qc.rz(pi/4, r)
            elif g == 'measure': qc.measure(r, r)

    # If no measurement, measure all qubits at the end
    any_meas = any(cell.get('gate') == 'measure' for cell in cells)
    if not any_meas:
        qc.measure(range(nqubits), range(nqubits))

    # Determine backend
    backend_obj = None
    is_fake = False
    if backend_choice == 'aer':
        backend_obj = AerSimulator()
    elif backend_choice in FAKE_BACKENDS:
        backend_obj = FAKE_BACKENDS[backend_choice]()
        is_fake = True
    else:
        backend_obj = AerSimulator()

    # Transpile / preset pass manager
    try:
        pm = generate_preset_pass_manager(backend=backend_obj, optimization_level=1)
        isa_qc = pm.run(qc)
    except Exception:
        isa_qc = qc

    # Recognize algorithm
    algorithm_info = recognize_algorithm(isa_qc)

    job_id = str(uuid.uuid4())[:8]
    t0 = time.time()
    # Run simulation
    try:
        if is_fake:
            sampler = Sampler(mode=backend_obj)
            res = sampler.run([isa_qc]).result()
            counts = res[0].data.meas.get_counts()
        else:
            job = backend_obj.run(isa_qc, shots=1024)
            out = job.result()
            counts = out.get_counts(isa_qc)
    except Exception as e:
        return jsonify({"error": f"execution failed: {str(e)}"}), 500

    t1 = time.time()
    time_ms = int((t1 - t0) * 1000)

    simple_counts = {k: int(v) for k, v in counts.items()}
    shots = sum(simple_counts.values())

    return jsonify({
        "job_id": job_id,
        "backend": backend_choice,
        "counts": simple_counts,
        "shots": shots,
        "time_ms": time_ms,
        "algorithm": algorithm_info
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT, debug=True)
