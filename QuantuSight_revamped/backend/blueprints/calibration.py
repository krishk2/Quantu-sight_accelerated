import logging
import os
import threading
import time
from dotenv import load_dotenv
from qiskit_ibm_runtime import QiskitRuntimeService
from flask import request, Blueprint, jsonify
import requests
from pathlib import Path

import numpy as np
import csv
from flask import send_file, render_template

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
    








