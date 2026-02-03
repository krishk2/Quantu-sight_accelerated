import logging
import os
import threading
import time
from dotenv import load_dotenv
from qiskit_ibm_runtime import QiskitRuntimeService
from flask import request, Blueprint, jsonify
import requests
from pathlib import Path

rotate_bp = Blueprint("rotation", __name__)

load_dotenv()

# Global variables
IBM_API_TOKEN = os.getenv("IBM_API_TOKEN", "").strip()
RUNNER_API_KEY = os.getenv("RUNNER_API_KEY", "").strip()
ACCOUNT_ID = os.getenv("ACCOUNT_ID", "").strip()
SERVICE_IAM_ID = os.getenv("SERVICE_IAM_ID", "").strip()
IBM_API_KEY_ID = os.getenv("IBM_API_KEY_ID", "").strip()

rotation_status = {"status": "idle", "last_rotation": None, "error": None}
rotation_lock = threading.Lock()
watcher_thread = None


def _mask_secret(s: str, show=4):
    """Return a masked version of secret `s`, showing only first/last `show` chars."""
    if not s:
        return ""
    if len(s) <= show * 2:
        return "*" * len(s)
    return f"{s[:show]}...{s[-show:]}"


# Log masked env values at import so it's clear what was loaded (safe, masked)
try:
    logging.info(f"Loaded env — RUNNER_API_KEY={_mask_secret(RUNNER_API_KEY)}, IBM_API_TOKEN={_mask_secret(IBM_API_TOKEN)}, IBM_API_KEY_ID={IBM_API_KEY_ID}")
except Exception:
    pass

def get_admin_token():
    """Get an IAM admin token using your runner API key."""
    try:
        logging.info("Getting admin token...")
        res = requests.post(
            "https://iam.cloud.ibm.com/identity/token",
            data={
                "grant_type": "urn:ibm:params:oauth:grant-type:apikey",
                "apikey": RUNNER_API_KEY,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=30
        )
        try:
            res.raise_for_status()
        except requests.exceptions.HTTPError as http_err:
            # Log full response body to help diagnose 400/4xx errors from IAM
            logging.error(f"❌ Admin token request failed: {res.status_code} {res.text}")
            # Log whether RUNNER_API_KEY is present and masked (do NOT log full secret)
            try:
                logging.error(f"RUNNER_API_KEY present (masked): {_mask_secret(RUNNER_API_KEY)}")
            except Exception:
                pass
            raise

        logging.info("✅ Admin token obtained successfully")
        return res.json().get("access_token")
    except Exception as e:
        logging.error(f"❌ Failed to get admin token: {str(e)}")
        raise

def get_user_info(admin_token):
    """Get current user information to determine IAM ID."""
    try:
        logging.info("Getting user information...")
        response = requests.get(
            "https://iam.cloud.ibm.com/v1/apikeys/details",
            headers={
                "Authorization": f"Bearer {admin_token}",
                "Content-Type": "application/json"
            },
            timeout=30
        )
        response.raise_for_status()
        user_info = response.json()
        logging.info(f"✅ User info obtained: {user_info.get('iam_id', 'N/A')}")
        return user_info
    except Exception as e:
        logging.error(f"❌ Failed to get user info: {str(e)}")
        return None

def create_new_key(admin_token):
    """Create a new IBM Cloud API key."""
    try:
        logging.info("Creating new API key...")
        
        # Get user info to determine the correct IAM ID
        user_info = get_user_info(admin_token)
        
        # Try different approaches for API key creation
        attempts = [
            # Attempt 1: Simple user-level key (no IAM ID specified)
            {
                "name": f"quantum-auto-{int(time.time())}",
                "description": "Auto-rotated key for quantum dashboard"
            },
            # Attempt 2: With account ID but no IAM ID
            {
                "name": f"quantum-acc-{int(time.time())}",
                "description": "Account-level quantum key",
                "account_id": ACCOUNT_ID
            } if ACCOUNT_ID else None,
            # Attempt 3: With IAM ID from user info
            {
                "name": f"quantum-iam-{int(time.time())}",
                "description": "IAM-level quantum key",
                "iam_id": user_info.get("iam_id") if user_info else None
            } if user_info and user_info.get("iam_id") else None
        ]
        
        # Remove None attempts
        attempts = [attempt for attempt in attempts if attempt is not None]
        
        last_error = None
        for i, attempt_body in enumerate(attempts):
            try:
                logging.info(f"Attempt {i+1}/{len(attempts)}: {attempt_body}")
                
                response = requests.post(
                    "https://iam.cloud.ibm.com/v1/apikeys",
                    json=attempt_body,
                    headers={
                        "Authorization": f"Bearer {admin_token}",
                        "Content-Type": "application/json"
                    },
                    timeout=30
                )
                
                if response.status_code == 201:
                    key_data = response.json()
                    logging.info(f"✅ New API key created: {key_data['id']}")
                    return key_data
                else:
                    last_error = f"Attempt {i+1} failed: {response.status_code} - {response.text}"
                    logging.warning(last_error)
                    
            except Exception as e:
                last_error = f"Attempt {i+1} exception: {str(e)}"
                logging.warning(last_error)
        
        # If all attempts failed, try one final simple attempt
        logging.info("Final attempt: simple API key creation")
        final_body = {
            "name": f"quantum-final-{int(time.time())}",
            "description": "Quantum dashboard API key"
        }
        
        response = requests.post(
            "https://iam.cloud.ibm.com/v1/apikeys",
            json=final_body,
            headers={
                "Authorization": f"Bearer {admin_token}",
                "Content-Type": "application/json"
            },
            timeout=30
        )
        
        if response.status_code == 201:
            key_data = response.json()
            logging.info(f"✅ New API key created on final attempt: {key_data['id']}")
            return key_data
        else:
            error_msg = f"All API key creation attempts failed. Last error: {last_error}"
            logging.error(error_msg)
            raise Exception(error_msg)
            
    except Exception as e:
        logging.error(f"❌ Failed to create new key: {str(e)}")
        raise

def update_env_file(new_key, new_id):
    """Update .env file with new API token and ID."""
    try:
        env_path = Path(".env")
        lines = []
        
        if env_path.exists():
            with open(env_path, "r") as f:
                lines = f.readlines()
        
        # Remove existing IBM_API_TOKEN and IBM_API_KEY_ID lines
        new_lines = []
        for line in lines:
            if not line.startswith("IBM_API_TOKEN=") and not line.startswith("IBM_API_KEY_ID="):
                new_lines.append(line.strip())
        
        # Add or update the API key entries
        new_lines.append(f"IBM_API_TOKEN={new_key}")
        new_lines.append(f"IBM_API_KEY_ID={new_id}")
        
        with open(env_path, "w") as f:
            f.write("\n".join(new_lines) + "\n")
        
        # Update global variables
        global IBM_API_TOKEN
        IBM_API_TOKEN = new_key
        
        # Reload environment
        load_dotenv(override=True)
        
        logging.info("✅ Updated .env file with new API key")
        
    except Exception as e:
        logging.error(f"❌ Failed to update .env file: {str(e)}")
        raise

def test_api_key(token):
    """Test if the API key is valid by trying to initialize service."""
    try:
        IBM_INSTANCE_CRN = os.getenv("IBM_INSTANCE_CRN", "").strip()
        save_args = {
            "channel": "ibm_quantum_platform",
            "token": token,
            "overwrite": True
        }
        if IBM_INSTANCE_CRN:
            save_args["instance"] = IBM_INSTANCE_CRN
            
        QiskitRuntimeService.save_account(**save_args)
        
        init_args = {"channel": "ibm_quantum_platform"}
        if IBM_INSTANCE_CRN:
            init_args["instance"] = IBM_INSTANCE_CRN
            
        test_service = QiskitRuntimeService(**init_args)
        # Try a simple operation
        backends = test_service.backends()
        logging.info(f"✅ API key test passed. Available backends: {len(backends)}")
        return True
    except Exception as e:
        error_msg = str(e).lower()
        # Check if it's an authentication error
        if any(keyword in error_msg for keyword in ['auth', 'token', 'expired', 'invalid', '401', '403']):
            logging.error(f"❌ API key is expired or invalid: {str(e)}")
            return False
        else:
            logging.error(f"❌ API key test failed (non-auth error): {str(e)}")
            return False

def is_service_working():
    """Check if the current service is working."""
    try:
        from app import service
        if not service:
            return False
        
        # Try to list backends - this will fail if token is expired
        backends = service.backends()
        return True
    except Exception as e:
        error_msg = str(e).lower()
        # Check if it's an authentication error
        if any(keyword in error_msg for keyword in ['auth', 'token', 'expired', 'invalid', '401', '403']):
            logging.warning(f"🔑 Service authentication failed (likely expired): {str(e)}")
            return False
        else:
            # Other errors (network, etc.) - don't trigger rotation
            logging.warning(f"⚠️ Service check failed (non-auth error): {str(e)}")
            return True  # Don't rotate for non-auth errors

def auto_rotate():
    """Automatically rotate the IBM Quantum API key."""
    global rotation_status, IBM_API_TOKEN
    
    if rotation_lock.locked():
        logging.info("Rotation already in progress, skipping...")
        return rotation_status
        
    with rotation_lock:
        try:
            logging.info("🔄 Starting automatic API key rotation...")
            rotation_status = {"status": "in_progress", "last_rotation": None, "error": None}
            
            # Validate required credentials
            if not RUNNER_API_KEY:
                error_msg = "RUNNER_API_KEY not set in environment"
                logging.error(error_msg)
                rotation_status = {"status": "failed", "error": error_msg}
                return rotation_status
            
            # Get admin token
            admin_token = get_admin_token()
            
            # Create new API key
            new_key_data = create_new_key(admin_token)
            new_api_key = new_key_data["apikey"]
            new_api_key_id = new_key_data["id"]
            
            # Test the new key
            if not test_api_key(new_api_key):
                error_msg = "New API key validation failed"
                logging.error(error_msg)
                rotation_status = {"status": "failed", "error": error_msg}
                return rotation_status
            
            # Update environment file
            update_env_file(new_api_key, new_api_key_id)
            
        # Update global service in main app
            try:
                from app import service as global_service
                import app
                
                IBM_INSTANCE_CRN = os.getenv("IBM_INSTANCE_CRN", "").strip()
                save_args = {
                    "channel": "ibm_quantum_platform",
                    "token": new_api_key,
                    "overwrite": True
                }
                if IBM_INSTANCE_CRN:
                    save_args["instance"] = IBM_INSTANCE_CRN
                    
                QiskitRuntimeService.save_account(**save_args)
                
                init_args = {"channel": "ibm_quantum_platform"}
                if IBM_INSTANCE_CRN:
                    init_args["instance"] = IBM_INSTANCE_CRN
                    
                app.service = QiskitRuntimeService(**init_args)
                logging.info("✅ Global service updated with new API key")
            except Exception as e:
                logging.warning(f"Could not update global service: {e}")
            
            logging.info("🎉 API key rotation completed successfully")
            rotation_status = {
                "status": "success", 
                "last_rotation": time.time(), 
                "error": None,
                "new_key_id": new_api_key_id
            }
            
            return rotation_status
            
        except requests.exceptions.Timeout:
            error_msg = "API key rotation timed out"
            logging.error(error_msg)
            rotation_status = {"status": "failed", "error": error_msg}
            return rotation_status
        except Exception as e:
            error_msg = f"API key rotation failed: {str(e)}"
            logging.error(error_msg)
            rotation_status = {"status": "failed", "error": error_msg}
            return rotation_status

def rotation_watcher():
    """Background watcher that checks service status and rotates if expired."""
    logging.info("🔄 Rotation watcher started - monitoring API key status")
    check_interval = 300  # Check every 5 minutes
    
    while True:
        try:
            time.sleep(check_interval)
            
            current_status = rotation_status.get("status")
            
            # Don't check if rotation is already in progress
            if current_status == "in_progress":
                continue
                
            # Check if service is working
            if not is_service_working():
                logging.warning("🔑 API key appears to be expired - triggering auto-rotation...")
                auto_rotate()
            else:
                logging.debug("✅ API key is still valid")
                
        except Exception as e:
            logging.error(f"Rotation watcher error: {e}")
            time.sleep(60)  # Wait 1 minute before retrying on error

def start_rotation_watcher():
    """Start the background rotation watcher thread."""
    global watcher_thread
    try:
        if watcher_thread and watcher_thread.is_alive():
            logging.info("Rotation watcher already running")
            return
            
        watcher_thread = threading.Thread(target=rotation_watcher, daemon=True)
        watcher_thread.start()
        logging.info("✅ Rotation watcher started successfully")
    except Exception as e:
        logging.error(f"❌ Failed to start rotation watcher: {e}")

# ==================== ROUTES ====================

@rotate_bp.route("/rotate", methods=["POST"])
def api_rotate():
    """Manual rotation endpoint."""
    try:
        result = auto_rotate()
        
        if result["status"] == "success":
            return jsonify({
                "message": "API key rotated successfully",
                "last_rotation": result["last_rotation"],
                "new_key_id": result.get("new_key_id")
            })
        else:
            return jsonify({
                "error": "Rotation failed",
                "details": result.get("error")
            }), 500
            
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@rotate_bp.route("/rotation-status", methods=["GET"])
def api_rotation_status():
    """Get current rotation status."""
    return jsonify(rotation_status)

@rotate_bp.route("/test-rotation", methods=["GET"])
def api_test_rotation():
    """Test rotation endpoint."""
    return jsonify({
        "message": "Rotation endpoint working", 
        "runner_key_configured": bool(RUNNER_API_KEY),
        "account_id_configured": bool(ACCOUNT_ID)
    })

@rotate_bp.route("/manual-rotate", methods=["POST"])
def manual_rotate():
    """Manual API key rotation with provided key."""
    try:
        data = request.get_json()
        if not data or "new_api_key" not in data:
            return jsonify({"error": "new_api_key is required"}), 400
        
        new_api_key = data["new_api_key"]
        new_api_key_id = data.get("new_api_key_id", f"manual-{int(time.time())}")
        
        # Test the new key first
        if not test_api_key(new_api_key):
            return jsonify({"error": "Provided API key is invalid"}), 400
        
        # Update environment file
        update_env_file(new_api_key, new_api_key_id)
        
        # Update global service
        try:
            from app import service as global_service
            import app
            QiskitRuntimeService.save_account(
                channel="ibm_quantum_platform", 
                token=new_api_key, 
                overwrite=True
            )
            app.service = QiskitRuntimeService(channel="ibm_quantum_platform")
        except Exception as e:
            logging.warning(f"Could not update global service: {e}")
        
        return jsonify({
            "message": "API key updated manually",
            "new_key_id": new_api_key_id
        })
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@rotate_bp.route("/debug/service-status", methods=["GET"])
def debug_service_status():
    """Debug endpoint to check service status."""
    try:
        from app import service
        service_working = is_service_working()
                
        return jsonify({
            "service_initialized": service is not None,
            "service_working": service_working,
            "ibm_token_set": bool(IBM_API_TOKEN),
            "ibm_token_masked": _mask_secret(IBM_API_TOKEN),
            "ibm_api_key_id": IBM_API_KEY_ID if 'IBM_API_KEY_ID' in globals() else None,
            "runner_key_set": bool(RUNNER_API_KEY),
            "runner_key_masked": _mask_secret(RUNNER_API_KEY),
            "account_id_set": bool(ACCOUNT_ID),
            "rotation_status": rotation_status
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500