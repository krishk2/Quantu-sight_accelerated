import sys
import os
import json

# Add backend to path
sys.path.append(os.path.join(os.getcwd(), 'backend'))

try:
    from app import app
    
    client = app.test_client()
    
    # Payload with 2 CX gates in the same column
    # 4 Qubits. Q0, Q1, Q2, Q3.
    # Step 0: H on 0, H on 2. 
    # Step 1: CX(0, 1), CX(2, 3).
    # Expected: Q1 is entangled with Q0, Q3 entangled with Q2.
    # If CX(2,3) is missing, Q3 remains 0 (since it was init to 0 and never touched).
    
    payload = {
        "backend": "aer",
        "circuit": {
            "nqubits": 4,
            "nsteps": 2,
            "cells": [
                {"row": 0, "col": 0, "gate": "h"},
                {"row": 2, "col": 0, "gate": "h"},
                # Column 1: Two CX pairs
                {"row": 0, "col": 1, "gate": "cx", "role": "control"},
                {"row": 1, "col": 1, "gate": "cx", "role": "target"},
                {"row": 2, "col": 1, "gate": "cx", "role": "control"},
                {"row": 3, "col": 1, "gate": "cx", "role": "target"}
            ]
        }
    }
    
    res = client.post('/simulate', json=payload)
    if res.status_code != 200:
        print(f"FAIL: Status code {res.status_code}")
        print(res.data)
        sys.exit(1)
        
    data = res.json
    counts = data.get("counts", {})
    print("Counts:", counts)
    
    # Check if Q3 (MSB or LSB depending on Qiskit) is ever 1.
    # Qiskit: Q3 Q2 Q1 Q0 (Little Endian)
    # If CX(2,3) works, Q3 becomes 1 when Q2 is 1 (50% chance).
    # So valid states: 
    # Q0=0,1 (H) -> Q1=Q0 (CX) -> pairs 00, 11
    # Q2=0,1 (H) -> Q3=Q2 (CX) -> pairs 00, 11
    # Global states: 0000, 0011, 1100, 1111. (Ignoring order for a moment)
    
    # If CX(2,3) MISSING:
    # Q2=0,1. Q3=0.
    # Global states: 0000, 0011 (Q3Q2=00 or 01 - Wait Q3 is 0 always).
    # If Q3 is 0, then we see states like 00xx, 00xx.
    # We will NEVER see 1xxx (Q3=1).
    
    found_q3_high = False
    for k in counts.keys():
        # k is binary string? "0000" etc? usually simplistic aer returns hex or bin?
        # The app.py uses `simple_counts = {k: int(v)...}` 
        # and `get_counts()` usually returns "0101" keys.
        
        # Determine bit position of Q3. 
        # By default Qiskit is Little Endian. q0 is right. q3 is left.
        # k = "1111". k[0] is q3.
        
        # Pad key just in case
        bin_str = k.zfill(4)
        if bin_str[0] == '1': # Q3 is 1
            found_q3_high = True
            
    if found_q3_high:
        print("PASS: Q3 went high, so CX(2,3) executed.")
    else:
        print("FAIL: Q3 never high, CX(2,3) was likely dropped.")

except ImportError as e:
    print(f"ImportError: {e}")
except Exception as e:
    print(f"Error: {e}")
