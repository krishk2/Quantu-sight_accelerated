from flask import Flask, render_template, request, jsonify
from qiskit import QuantumCircuit
from qiskit import QuantumCircuit
try:
    from qiskit_aer import AerSimulator
    from qiskit_ibm_runtime.fake_provider import FakeManilaV2, FakeAthensV2, FakeJakartaV2
    HAS_AER = True
except ImportError:
    AerSimulator = None
    HAS_AER = False
    # Mock fake backends if missing
    FakeManilaV2 = FakeAthensV2 = FakeJakartaV2 = None

from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import SamplerV2 as Sampler
import uuid
import time

app = Flask(__name__, template_folder='templates')

# Map backend string -> backend object
# Map backend string -> backend object
FAKE_BACKENDS = {}
if HAS_AER:
    FAKE_BACKENDS = {
        "fake_manila": FakeManilaV2,
        "fake_athens": FakeAthensV2,
        "fake_jakarta": FakeJakartaV2,
    }
def recognize_algorithm(qc: QuantumCircuit):
    """
    Analyze the QuantumCircuit to detect known quantum algorithms.
    Returns a dict with 'name' and 'description' keys.
    """
    gates = [gate[0].name for gate in qc.data]  # list of gate names in order
    n_qubits = qc.num_qubits

    # Simple pattern detection examples
    # 1. GHZ State
    if gates.count('h') == 1 and gates.count('cx') == n_qubits - 1:
        return {
            "name": "GHZ State",
            "description": "Generates a GHZ entangled state across all qubits."
        }
    # 2. Parameterized / Variational Circuits
    if any(g in gates for g in ['rx','ry','rz']):
        return {
            "name": "Variational / Parameterized Circuit",
            "description": "Contains rotation gates, commonly used in VQE or QAOA."
        }
    # 3. Grover / QFT hint
    if 'h' in gates and 'cx' in gates:
        return {
            "name": "Quantum Algorithm",
            "description": "Circuit contains H and CX gates; could be part of Grover, QFT, or similar."
        }

    # Default
    return {
        "name": "Unknown",
        "description": "Could not automatically determine the algorithm."
    }
