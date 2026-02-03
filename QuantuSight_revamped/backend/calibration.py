# iblueprint/calibration.py

import logging
import os
import numpy as np
import csv
from flask import Blueprint, request, jsonify, render_template, send_file
from qiskit_ibm_runtime import QiskitRuntimeService
from dotenv import load_dotenv

# Load environment variables and initialize service
load_dotenv()
try:
    service = QiskitRuntimeService()
except Exception:
    logging.exception("Failed to initialize QiskitRuntimeService")
    service = None

# Create blueprint
calibration_bp = Blueprint("calibration", __name__)

# ✅ Define this FIRST
def get_qubit_prop(props, qubit, *names):
    """Try multiple property names safely and return first valid value"""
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

# ✅ Route 1
@calibration_bp.route("/calibration/<backend_name>")
def calibration_dynamic(backend_name):
    if not service:
        return render_template("error.html", message="IBM service not initialized")

    try:
        backend = service.backend(backend_name)
        props = backend.properties()

        # Build per-qubit data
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

        # Coupling map
        connections = []
        for edge in backend.configuration().coupling_map:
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

# ✅ Route 2: CSV Download
@calibration_bp.route("/download_calibration/<backend_name>")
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
