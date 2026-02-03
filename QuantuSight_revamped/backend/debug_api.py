
import os
import requests
import json
from dotenv import load_dotenv

load_dotenv()

IBM_API_TOKEN = os.getenv("IBM_API_TOKEN", "").strip()

def get_platform_token(api_key):
    try:
        # Authenticate with IBM Quantum Platform (legacy/standard)
        res = requests.post(
            "https://auth.quantum-computing.ibm.com/api/users/loginWithToken",
            json={"apiToken": api_key},
            timeout=10
        )
        res.raise_for_status()
        return res.json().get("id")
    except Exception as e:
        print(f"Auth failed: {e}")
        return None

def fetch_debug_job():
    token = get_platform_token(IBM_API_TOKEN)
    if not token:
        print("Could not obtain access token.")
        return

    # Use the Platform API endpoint
    url = "https://api.quantum-computing.ibm.com/v1/jobs"
    headers = {
        "X-Access-Token": token,
        "Accept": "application/json",
    }

    try:
        resp = requests.get(url, headers=headers, params={"limit": 1, "order": "DESC"}) # Platform uses 'order', not 'descending'? verify.
        with open("debug_output.txt", "w") as f:
            if resp.status_code == 200:
                data = resp.json()
                # Platform API returns { count: N, jobs: [...] } usually
                if isinstance(data, dict):
                     f.write(json.dumps(data, indent=2))
                else:
                     f.write(json.dumps(data, indent=2))
            else:
                f.write(f"Error: {resp.status_code} {resp.text}")
    except Exception as e:
        with open("debug_output.txt", "w") as f:
            f.write(str(e))

if __name__ == "__main__":
    fetch_debug_job()
