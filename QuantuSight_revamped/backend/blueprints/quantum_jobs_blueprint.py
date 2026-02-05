

## 1) Flask Blueprint — `quantum_jobs_blueprint.py`


# quantum_jobs_blueprint.py
# A self-contained Flask Blueprint you can import into your existing Flask app.
# Requires: qiskit, qiskit-ibm-runtime, matplotlib (Agg), pillow (optional)
# Ensure your IBM Quantum credentials are configured (via environment or saved account).

import os
import io
import uuid
import base64
from werkzeug.utils import secure_filename
from flask import Blueprint, render_template, request, jsonify,  current_app, url_for, send_file

quantum_jobs_bp = Blueprint("quantum_jobs", __name__, url_prefix="/quantum")

# Qiskit imports
from qiskit import QuantumCircuit
from qiskit.circuit.library import XGate
from qiskit.qpy import dump as qpy_dump, load as qpy_load
from qiskit.visualization import circuit_drawer
from qiskit import transpile

# Qiskit Runtime (IBM Quantum)
from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2 as Sampler, EstimatorV2 as Estimator
from qiskit.quantum_info import SparsePauliOp

# Matplotlib headless
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

quantum_jobs_bp = Blueprint("quantum_jobs", __name__, url_prefix="/quantum")

# ---- Config helpers ----
ALLOWED_QPY_EXTENSIONS = {"qpy"}


def _ensure_dirs():
    # Ensure static directories exist under your app's instance/static folder
    base = os.path.join(current_app.root_path, "static", "circuits")
    os.makedirs(base, exist_ok=True)
    return base


def _allowed_qpy(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_QPY_EXTENSIONS


def _draw_and_save(circ: QuantumCircuit, fname_base: str) -> str:
    """Draw the circuit to PNG using mpl drawer and save under /static/circuits.
    Returns the web path e.g. /static/circuits/<file>.png
    """
    out_dir = _ensure_dirs()
    image_path = os.path.join(out_dir, f"{fname_base}.png")
    # Use circuit_drawer with 'mpl' for higher quality; close figure to avoid memory leak
    fig = circuit_drawer(circ, output="mpl")
    fig.savefig(image_path, bbox_inches="tight", dpi=180)
    plt.close(fig)
    return f"/static/circuits/{fname_base}.png"

# def submit_job():
#     backend = request.form.get("backend")
#     shots = request.form.get("shots")
#     # (Later: build circuit / handle qpy upload here)

#     # For now, just return a dummy response
#     return jsonify({
#         "status": "success",
#         "backend": backend,
#         "shots": shots,
#         "message": "Job submitted successfully!"
#     })
@quantum_jobs_bp.route("/jobs")
def job_form():
    return render_template("quantum_job.html")

# @quantum_jobs_bp.route("/api/create-job", methods=["POST"])
# def create_job():
#     backend = request.form.get("backend")
#     shots = request.form.get("shots")
#     circuit_name = request.form.get("circuit_name", "user_circuit")

#     # TODO: build circuit / load qpy / submit to IBM Quantum
#     # For now return dummy response
#     dummy_job_id = "JOB-" + os.urandom(3).hex()

#     return jsonify({
#         "job_id": dummy_job_id,
#         "status": "submitted",
#         "backend": backend,
#         "shots": shots,
#         "image_url": "/static/circuits/sample_circuit.png"  # Optional circuit diagram
#     })




def _build_circuit(num_qubits: int, ops: dict) -> QuantumCircuit:
    """Create a circuit from simple operator options.
    ops keys:
      - h_all: bool
      - bell: bool  (uses qubits 0 and 1)
      - ghz: bool   (creates GHZ over all qubits)
      - x_indices: list[int]   (apply X to these qubits)
      - cx_pairs: list[[int,int]]  (apply CX control->target for each pair)
    """
    qc = QuantumCircuit(num_qubits, name=ops.get("name", "user_circuit"))

    if ops.get("h_all"):
        for q in range(num_qubits):
            qc.h(q)

    if ops.get("bell") and num_qubits >= 2:
        qc.h(0)
        qc.cx(0, 1)

    if ops.get("ghz") and num_qubits >= 2:
        qc.h(0)
        for i in range(1, num_qubits):
            qc.cx(0, i)

    for idx in ops.get("x_indices", []) or []:
        if 0 <= idx < num_qubits:
            qc.x(idx)

    for pair in ops.get("cx_pairs", []) or []:
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            c, t = int(pair[0]), int(pair[1])
            if 0 <= c < num_qubits and 0 <= t < num_qubits and c != t:
                qc.cx(c, t)

    return qc


# @quantum_jobs_bp.route("/api/create-job", methods=["POST"])
# def create_job():
#     """Create a job on IBM Quantum (Sampler) from either a built circuit or an uploaded QPY file.
#     Accepts multipart/form-data or JSON.
#     Fields:
#       mode: 'builder' or 'qpy'
#       backend: string (e.g., 'ibm_quito', 'ibmq_qasm_simulator', etc.)
#       shots: int
#       # builder mode
#       num_qubits: int
#       ops[h_all]: 'on' or missing
#       ops[bell], ops[ghz]
#       x_indices: comma-separated ints
#       cx_pairs: e.g. '0-1,1-2'
#       circuit_name: optional
#       # qpy mode
#       qpy_file: file input of .qpy
#     Returns JSON with job details and image_url of the drawn circuit.
#     """
#     try:
#         data = request.form if request.form else request.json
#         if data is None:
#             return jsonify({"error": "No data provided"}), 400

#         mode = (data.get("mode") or "builder").lower()
#         backend_name = data.get("backend") or "ibmq_qasm_simulator"
#         shots = int(data.get("shots") or 1024)


#         # Build or load circuit
#         if mode == "qpy":
#             if "qpy_file" in request.files:
#                 f = request.files["qpy_file"]
#                 if f.filename == "" or not _allowed_qpy(f.filename):
#                     return jsonify({"error": "Please upload a .qpy file"}), 400
#                 filename = secure_filename(f.filename)
#                 # Load circuit(s) from uploaded QPY into memory
#                 with io.BytesIO(f.read()) as buf:
#                     buf.seek(0)
#                     circuits = list(qpy_load(buf))
#                 if not circuits:
#                     return jsonify({"error": "No circuits found in QPY"}), 400
#                 circuit = circuits[0]
#             else:
#                 return jsonify({"error": "qpy_file is required for mode=qpy"}), 400
#         else:
#             # builder mode
#             num_qubits = int(data.get("num_qubits") or 2)
#             circuit_name = data.get("circuit_name") or "user_circuit"

#             # Parse simple op flags
#             h_all = bool(data.get("h_all"))
#             bell = bool(data.get("bell"))
#             ghz = bool(data.get("ghz"))

#             # Parse X indices: "0,2,3"
#             x_indices = []
#             raw_x = data.get("x_indices") or ""
#             if raw_x.strip():
#                 for tok in raw_x.split(","):
#                     tok = tok.strip()
#                     if tok.isdigit():
#                         x_indices.append(int(tok))

#             # Parse CX pairs: "0-1,1-2"
#             cx_pairs = []
#             raw_cx = data.get("cx_pairs") or ""
#             if raw_cx.strip():
#                 for tok in raw_cx.split(","):
#                     tok = tok.strip()
#                     if "-" in tok:
#                         a, b = tok.split("-", 1)
#                         if a.strip().isdigit() and b.strip().isdigit():
#                             cx_pairs.append([int(a), int(b)])

#             ops = {
#                 "h_all": h_all,
#                 "bell": bell,
#                 "ghz": ghz,
#                 "x_indices": x_indices,
#                 "cx_pairs": cx_pairs,
#                 "name": circuit_name,
#             }
#             circuit = _build_circuit(num_qubits, ops)

#         #Draw circuit and save PNG
#         fname_base = str(uuid.uuid4())
#         image_url = _draw_and_save(circuit, fname_base)

#         # Submit job to IBM Quantum using Sampler
#         # Configure Service from environment if available
#         # Recommended env vars: IBM_QUANTUM_CHANNEL=ibm_quantum, IBM_QUANTUM_INSTANCE=hub/group/project
#         # channel = os.getenv("IBM_QUANTUM_CHANNEL", "ibm_quantum")
    

#         service = QiskitRuntimeService(channel="ibm_quantum_platform")
#         sampler = Sampler(mode=backend_name, options={"shots": shots})

#         # Run the job
#         job = sampler.run([circuit])

#         return jsonify({
#             "ok": True,
#             "job_id": job.job_id(),
#             "backend": backend_name,
#             "shots": shots,
#             "image_url": image_url,
#             "mode": mode,
#             "circuit_name": getattr(circuit, "name", None),
#         }), 200

#     except Exception as e:
#         return jsonify({"error": str(e)}), 500

#circuit rendering on dashboard

def _draw_and_save(circuit, fname_base):
    save_dir = os.path.join(current_app.static_folder, "circuits")
    os.makedirs(save_dir, exist_ok=True)
    path = os.path.join(save_dir, f"{fname_base}.png")
    circuit.draw("mpl")
    plt.savefig(path, dpi=200, bbox_inches="tight")
    plt.close()
    return url_for("static", filename=f"circuits/{fname_base}.png")

#circuit rendering on dashboard

def _ensure_circuits_dir():
    save_dir = os.path.join(current_app.static_folder, "circuits")
    os.makedirs(save_dir, exist_ok=True)
    return save_dir

def _extract_circuit_from_job(job):
    """
    Try common job.inputs shapes and return a QuantumCircuit, or None.
    Handles:
      - job.inputs['pubs'][0][0] being a QuantumCircuit
      - job.inputs['circuits'] or similar containing base64 QPY strings
    """
    inputs = getattr(job, "inputs", None)
    if not inputs:
        return None

    # If inputs is not a dict, try to convert
    try:
        # many runtime job.inputs are dict-like
        pubs = inputs.get("pubs") if isinstance(inputs, dict) else None
        if pubs and len(pubs) > 0 and len(pubs[0]) > 0:
            circ_obj = pubs[0][0]
            if isinstance(circ_obj, QuantumCircuit):
                return circ_obj
    except Exception:
        pass

    # Try other keys that might contain base64 QPY or serialized circuits
    candidates = []
    if isinstance(inputs, dict):
        for key in ("circuits", "qpy", "circuit", "program"):
            if key in inputs:
                candidates = inputs.get(key)
                break

    if not candidates:
        return None

    # candidates might be list or single string
    if isinstance(candidates, str):
        candidates = [candidates]

    for item in candidates:
        if not item:
            continue
        # If it looks base64, try decode and load as QPY
        try:
            b = base64.b64decode(item)
            with io.BytesIO(b) as buf:
                buf.seek(0)
                circuits = list(qpy_load(buf))
                if circuits:
                    return circuits[0]
        except Exception:
            # not base64 qpy; continue
            pass

    return None


def _draw_and_save_svg(circuit: QuantumCircuit, fname_base: str) -> str:
    """Draw circuit with circuit_drawer (mpl) and save as SVG under static/circuits.
       Returns the URL path (url_for('static', ...))."""
    save_dir = _ensure_circuits_dir()
    fname = f"{fname_base}.svg"
    path = os.path.join(save_dir, fname)

    # If already exists, return immediately
    if os.path.exists(path):
        return url_for("static", filename=f"circuits/{fname}")

    # draw (returns a matplotlib Figure)
    fig = circuit_drawer(circuit, output="mpl")
    # figure might be a Figure; ensure save works
    try:
        fig.savefig(path, format="svg", bbox_inches="tight")
    except Exception:
        # fallback: save PNG if svg fails
        png_path = os.path.join(save_dir, f"{fname_base}.png")
        fig.savefig(png_path, dpi=180, bbox_inches="tight")
        plt.close(fig)
        return url_for("static", filename=f"circuits/{fname_base}.png")
    finally:
        plt.close(fig)

    return url_for("static", filename=f"circuits/{fname}")


@quantum_jobs_bp.route("/api/get-circuit-image/<job_id>", methods=["GET"])
def get_circuit_image(job_id):
    """
    Returns JSON with image_url for the circuit associated with job_id.
    Query param: format=svg|png  (default svg)
    """
    fmt = (request.args.get("format") or "svg").lower()
    try:
        # Initialize service (or reuse existing global if you have one)
        # Use the same channel string you configured in app3.py (match that)
        service = QiskitRuntimeService(channel=os.getenv("IBM_QUANTUM_CHANNEL", "ibm_quantum_platform"))

        # fetch job
        job = service.job(job_id)

        # try to extract circuit
        circuit = _extract_circuit_from_job(job)
        if circuit is None:
            return jsonify({"ok": False, "error": "No circuit found in job inputs"}), 404

        # use job_id as filename base so it's persistent per job
        fname_base = job_id

        # Draw & save (prefer SVG)
        if fmt == "png":
            # if user specifically requested png, we can draw as mpl and save png
            save_dir = _ensure_circuits_dir()
            png_name = f"{fname_base}.png"
            png_path = os.path.join(save_dir, png_name)
            if not os.path.exists(png_path):
                fig = circuit_drawer(circuit, output="mpl")
                fig.savefig(png_path, dpi=180, bbox_inches="tight")
                plt.close(fig)
            img_url = url_for("static", filename=f"circuits/{png_name}")
        else:
            img_url = _draw_and_save_svg(circuit, fname_base)

        return jsonify({"ok": True, "image_url": img_url}), 200

        return jsonify({"ok": True, "image_url": img_url}), 200

    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@quantum_jobs_bp.route("/api/get-circuit-qasm/<job_id>", methods=["GET"])
def get_circuit_qasm(job_id):
    """
    Returns JSON with the raw QASM string for the circuit associated with job_id.
    """
    try:
        service = QiskitRuntimeService(channel=os.getenv("IBM_QUANTUM_CHANNEL", "ibm_quantum_platform"))
        job = service.job(job_id)

        circuit = _extract_circuit_from_job(job)
        if circuit is None:
            return jsonify({"ok": False, "error": "No circuit found in job inputs"}), 404

        # Use qasm2 export for Qiskit 1.x compatibility
        import qiskit.qasm2
        qasm_str = qiskit.qasm2.dumps(circuit)
        return jsonify({"ok": True, "qasm": qasm_str}), 200

    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500





@quantum_jobs_bp.route("/api/create-job", methods=["POST"])
def create_job():
    try:
        data = request.form if request.form else request.json
        if data is None:
            return jsonify({"error": "No data provided"}), 400

        mode = (data.get("mode") or "builder").lower()
        backend_name = data.get("backend") or "ibmq_qasm_simulator"
        shots = int(data.get("shots") or 1024)
        job_type = (data.get("job_type") or "sampler").lower()
        observables_str = data.get("observables") or ""

        if mode == "qpy":
            if "qpy_file" in request.files:
                f = request.files["qpy_file"]
                if f.filename == "" or not _allowed_qpy(f.filename):
                    return jsonify({"error": "Please upload a .qpy file"}), 400
                with io.BytesIO(f.read()) as buf:
                    buf.seek(0)
                    circuits = list(qpy_load(buf))
                if not circuits:
                    return jsonify({"error": "No circuits found in QPY"}), 400
                circuit = circuits[0]
            else:
                return jsonify({"error": "qpy_file is required for mode=qpy"}), 400
        else:
            # Builder mode
            # Check if we have the new JSON circuit format
            circuit_json = data.get("circuit")
            if circuit_json:
                # --- New Drag-and-Drop Builder Logic ---
                nqubits = int(circuit_json.get('nqubits', 2))
                nsteps = int(circuit_json.get('nsteps', 1))
                cells = circuit_json.get('cells', [])

                qc = QuantumCircuit(nqubits, nqubits)  # Create with classical bits

                # Helper: build a quick lookup by (row, col)
                grid_lookup = {}
                for cell in cells:
                    key = (int(cell['row']), int(cell['col']))
                    grid_lookup[key] = cell

                from math import pi

                # Iterate columns in time order
                for col in range(nsteps):
                    # 1. Handle CX pairs first (multi-qubit gates)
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

                    # 2. Handle Single-qubit gates
                    for r in range(nqubits):
                        cell = grid_lookup.get((r, col))
                        if not cell:
                            continue
                        g = cell.get('gate')
                        if g == 'cx':
                            continue
                        
                        if g == 'h': qc.h(r)
                        elif g == 'x': qc.x(r)
                        elif g == 'y': qc.y(r)
                        elif g == 'z': qc.z(r)
                        elif g == 'rx': qc.rx(pi/4, r)
                        elif g == 'ry': qc.ry(pi/4, r)
                        elif g == 'rz': qc.rz(pi/4, r)
                        elif g == 'measure': qc.measure(r, r)
                
                # If no measurements, add them at the end
                if not any(cell.get('gate') == 'measure' for cell in cells):
                     qc.measure_all()
                
                circuit = qc
                circuit.name = data.get("name") or "visual_circuit"

            else:
                # --- Legacy Text-Input Logic (Fallback) ---
                num_qubits = int(data.get("num_qubits") or 2)
                circuit_name = data.get("circuit_name") or "user_circuit"

                h_all = bool(data.get("h_all"))
                bell = bool(data.get("bell"))
                ghz = bool(data.get("ghz"))

                x_indices = [int(x) for x in (data.get("x_indices") or "").split(",") if x.strip().isdigit()]
                cx_pairs = []
                for tok in (data.get("cx_pairs") or "").split(","):
                    if "-" in tok:
                        a, b = tok.split("-", 1)
                        if a.strip().isdigit() and b.strip().isdigit():
                            cx_pairs.append([int(a), int(b)])

                ops = {"h_all": h_all, "bell": bell, "ghz": ghz,
                       "x_indices": x_indices, "cx_pairs": cx_pairs,
                       "name": circuit_name}
                circuit = _build_circuit(num_qubits, ops)

        # --- Save image ---
        fname_base = str(uuid.uuid4())
        image_url = _draw_and_save(circuit, fname_base)

        # --- Submit to IBM Quantum ---
        service = QiskitRuntimeService(channel="ibm_quantum_platform")
        backend = service.backend(backend_name)
        transpiled_circuit = transpile(circuit, backend=backend, optimization_level=3)

        if job_type == "estimator":
            # --- ESTIMATOR MODE ---
            # Parse observables "IZ, XI, ZZ"
            if not observables_str.strip():
                 # Default to Z on all qubits if none provided
                 obs_list = ["Z" * circuit.num_qubits]
            else:
                 obs_list = [s.strip() for s in observables_str.split(",") if s.strip()]
            
            # Create SparsePauliOp
            # We must map these logical ops to the physical layout from transpilation
            # otherwise Estimator complains about mismatch (e.g. 2 qubits vs 127)
            logical_observables = [SparsePauliOp.from_list([(o, 1)]) for o in obs_list]
            
            mapped_observables = []
            if transpiled_circuit.layout:
                # 'initial_layout' is a Layout object mapping virtual Qubits -> physical indices (integers)
                # or possibly virtual Qibit -> physical Qubit?
                # The safest way for apply_layout is to provide a LIST of physical indices
                # corresponding to logical qubit 0, 1, 2...
                layout_obj = transpiled_circuit.layout.initial_layout
                
                # Get the virtual qubits in order of the original circuit (usually qargs)
                # But safer to just iterate range(circuit.num_qubits) if we assume standard register
                
                # Let's build the list of physical indices for logical q[0], q[1], ...
                # layout_obj[v_bit] returns the physical bit index (int) or physical Qubit?
                # Qiskit 1.0+: Layout behaves like a dict.
                
                # We need to construct the list `[p0, p1, ...]` where `pi` is the physical index for logical `qi`.
                physical_qubits_indices = []
                virtual_bits = layout_obj.get_virtual_bits() # dict {vbit: pbit}
                
                # Depending on Qiskit version, vbit might be Qubit and pbit might be Qubit or int
                # Let's robustly find the index
                
                # Sort virtual bits by their register index to ensure we get q[0], q[1]... order
                # NOTE: This assumes a single QuantumRegister for simplicity, or we rely on circuit.qubits order
                
                for v_qubit in circuit.qubits:
                     # Get the physical bit/qubit mapped to this virtual qubit
                     if v_qubit in virtual_bits:
                         p_bit = virtual_bits[v_qubit]
                         # If p_bit is a Qubit object, get its index in the backend/transpiled circuit?
                         # Actually transpiled_circuit.qubits might help, but let's try to interpret p_bit
                         
                         if isinstance(p_bit, int):
                             physical_qubits_indices.append(p_bit)
                         else:
                             # It's a Qubit object, find its index in the transpiled circuit's qubits (or backend)
                             # Usually backend.qubits logic? 
                             # Simpler: transpiled_circuit.find_bit(p_bit).index might work if it exists in the output
                             # But simpler yet: Qiskit's apply_layout handles a list of integers.
                             # If we have a Layout object where values are Qubits, we need their indices.
                             
                             # Let's try to just get the integer index property if it exists, or look it up
                             # in the transpiled circuit's qregs? No, transpiled circuit has physical qubits.
                             # If we simply pass the list of SIZE num_qubits, apply_layout might expect indices.
                             
                             # Attempt to find index in the layout's physical register?
                             physical_qubits_indices.append(transpiled_circuit.qubits.index(p_bit))
                     else:
                        # Should not happen if full layout exists, but default to identity?
                        physical_qubits_indices.append(circuit.qubits.index(v_qubit))

                for op in logical_observables:
                    mapped_op = op.apply_layout(physical_qubits_indices, transpiled_circuit.num_qubits)
                    mapped_observables.append(mapped_op)
            else:
                # Fallback if no layout (e.g. simulator without mapping)
                mapped_observables = logical_observables

            estimator = Estimator(mode=backend)
            # EstimatorV2 run() takes an iterable of PUBs: (circuit, observables)
            pub = (transpiled_circuit, mapped_observables)
            job = estimator.run([pub])
            
            msg_program = "estimator"

        else:
            # --- SAMPLER MODE ---
            sampler = Sampler(mode=backend, options={"default_shots": shots})
            job = sampler.run([transpiled_circuit])
            msg_program = "sampler"

        return jsonify({
            "ok": True,
            "job_id": job.job_id(),
            "backend": backend_name,
            "shots": shots,
            "image_url": image_url,
            "mode": mode,
            "program": msg_program, # Explicitly return program type
            "circuit_name": getattr(circuit, "name", None),
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

@quantum_jobs_bp.route("/api/qpy-preview", methods=["POST"])
def preview_qpy():
    try:
        if "qpy_file" not in request.files:
            return jsonify({"error": "No file uploaded"}), 400
            
        f = request.files["qpy_file"]
        if f.filename == "" or not _allowed_qpy(f.filename):
            return jsonify({"error": "Invalid QPY file"}), 400

        with io.BytesIO(f.read()) as buf:
            buf.seek(0)
            circuits = list(qpy_load(buf))
        
        if not circuits:
            return jsonify({"error": "No circuits found"}), 400
        
        circuit = circuits[0]
        fname_base = f"preview_{uuid.uuid4()}"
        image_url = _draw_and_save(circuit, fname_base)
        
        return jsonify({
            "ok": True,
            "image_url": image_url,
            "n_qubits": circuit.num_qubits,
            "n_clbits": circuit.num_clbits,
            "ops": len(circuit.data)
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@quantum_jobs_bp.route("/api/ping", methods=["GET"])
def ping():
    return jsonify({"status": "quantum blueprint alive"})


