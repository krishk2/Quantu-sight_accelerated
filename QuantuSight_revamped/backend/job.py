# app.py
from flask import Flask, render_template, request, jsonify
from qiskit import QuantumCircuit
from qiskit_aer import AerSimulator
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import SamplerV2 as Sampler
# Fake providers
from qiskit_ibm_runtime.fake_provider import FakeManilaV2, FakeAthensV2, FakeJakartaV2

import time
import uuid

app = Flask(__name__, template_folder='templates')

# Map backend string -> backend object
FAKE_BACKENDS = {
    "fake_manila": FakeManilaV2,
    "fake_athens": FakeAthensV2,
    "fake_jakarta": FakeJakartaV2,
}

@app.route('/')
def index():
    return render_template('index.html')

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
        # First handle CX pairs: find control & target in this column
        control = None
        target = None
        for r in range(nqubits):
            cell = grid_lookup.get((r,col))
            if cell and cell.get('gate') == 'cx':
                if cell.get('role') == 'control':
                    control = r
                elif cell.get('role') == 'target':
                    target = r

        if control is not None and target is not None:
            qc.cx(control, target)

        # Then apply single-qubit gates in this column (skip CX roles)
        for r in range(nqubits):
            cell = grid_lookup.get((r,col))
            if not cell:
                continue
            g = cell.get('gate')
            # Skip cx since already handled
            if g == 'cx':
                continue
            if g == 'h':
                qc.h(r)
            elif g == 'x':
                qc.x(r)
            elif g == 'y':
                qc.y(r)
            elif g == 'z':
                qc.z(r)
            elif g == 'rx':
                from math import pi
                qc.rx(pi/4, r)
            elif g == 'ry':
                from math import pi
                qc.ry(pi/4, r)
            elif g == 'rz':
                from math import pi
                qc.rz(pi/4, r)
            elif g == 'measure':
                qc.measure(r, r)
            else:
                # unknown gate: ignore
                pass

    # If user didn't explicitly place measurements, measure at the end
    any_meas = any(cell.get('gate') == 'measure' for cell in cells)
    if not any_meas:
        qc.measure(range(nqubits), range(nqubits))

    # choose backend object
    backend_obj = None
    is_fake = False
    if backend_choice == 'aer':
        backend_obj = AerSimulator()
    elif backend_choice in FAKE_BACKENDS:
        backend_obj = FAKE_BACKENDS[backend_choice]()
        is_fake = True
    else:
        # fallback to Aer
        backend_obj = AerSimulator()

    # Transpile / preset pass manager for that backend
    try:
        pm = generate_preset_pass_manager(backend=backend_obj, optimization_level=1)
        isa_qc = pm.run(qc)
    except Exception:
        # if transpile fails for local Aer, fallback to original qc
        isa_qc = qc

    job_id = str(uuid.uuid4())[:8]
    t0 = time.time()
    # Run with Sampler if fake backend, else use AerSimulator run
    try:
        if is_fake:
            sampler = Sampler(mode=backend_obj)
            res = sampler.run([isa_qc]).result()
            # For SamplerV2 result structure, counts under res[0].data.meas.get_counts()
            counts = res[0].data.meas.get_counts()
        else:
            # Aer path: use run
            job = backend_obj.run(isa_qc, shots=1024)
            out = job.result()
            counts = out.get_counts(isa_qc)
    except Exception as e:
        return jsonify({"error": f"execution failed: {str(e)}"}), 500

    t1 = time.time()
    time_ms = int((t1 - t0) * 1000)

    simple_counts = {k: int(v) for k, v in counts.items()}
    shots = sum(simple_counts.values())  # total number of shots

    return jsonify({
        "job_id": job_id,
        "backend": backend_choice,
        "counts": simple_counts,
        "shots": shots,
        "time_ms": time_ms
    })


if __name__ == '__main__':
    app.run(debug=True)
