import sys
import os

# Add backend to path
sys.path.append(os.path.join(os.getcwd(), 'backend'))

try:
    from blueprints.quantum_jobs_blueprint import _build_circuit
    
    # Test 1: Simple Bell State
    ops = {"bell": True}
    qc = _build_circuit(2, ops)
    
    has_measure = False
    for instr in qc.data:
        if instr.operation.name == 'measure':
            has_measure = True
            break
            
    if not has_measure:
        print("FAIL: Circuit missing measurements (Bell State)")
    else:
        print("PASS: Circuit has measurements")

except ImportError as e:
    print(f"ImportError: {e}")
except Exception as e:
    print(f"Error: {e}")
