// quantum_job.js - Drag and Drop Builder & Submission Logic

let nQubits = 2;
let nSteps = 5;
let grid = [];
let currentMode = 'builder'; // 'builder' or 'qpy'

document.addEventListener("DOMContentLoaded", () => {
  initGrid();
  setupControls();
  setupModeToggle();

  // Setup file input listener for aesthetic feedback & PREVIEW
  document.getElementById('qpy-file').addEventListener('change', async function (e) {
    const file = e.target.files[0];
    if (!file) return;

    document.getElementById('qpy-filename').textContent = file.name;

    // Trigger Preview
    const previewArea = document.getElementById('qpy-area');
    previewArea.innerHTML = `<div class="text-center"><div class="atom-spinner mb-4 mx-auto"></div><p class="text-gray-400 text-sm">Generating Preview...</p></div>`;

    try {
      const formData = new FormData();
      formData.append('qpy_file', file);

      const res = await axios.post("/quantum/api/qpy-preview", formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      });

      if (res.data.image_url) {
        previewArea.innerHTML = `
                    <div class="relative w-full h-full flex flex-col items-center">
                        <div class="absolute top-2 left-2 bg-black/50 px-2 py-1 rounded text-xs text-gray-300">
                            ${res.data.n_qubits} Qubits • ${res.data.ops} Ops
                        </div>
                        <img src="${res.data.image_url}" class="max-w-full max-h-[350px] object-contain rounded-lg shadow-lg border border-white/5">
                    </div>
                `;
      } else {
        previewArea.innerHTML = `<p class="text-yellow-400">Preview not available</p>`;
      }

    } catch (err) {
      console.error(err);
      previewArea.innerHTML = `
                <div class="text-center text-red-400">
                    <i data-feather="alert-circle" class="mx-auto mb-2"></i>
                    <p class="text-xs">Failed to generate preview</p>
                </div>
             `;
      feather.replace();
    }
  });

  // Submit Handler
  document.getElementById("submitJobBtn").addEventListener("click", submitJob);

  // Initial Drag Setup (for palette items)
  setupPaletteDraggables();
  // Initial Drag Setup (for palette items)
  setupPaletteDraggables();

  // Undo/Redo Keyboard Shortcuts
  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey && e.key === 'z') {
      e.preventDefault();
      undo();
    }
    if (e.ctrlKey && e.key === 'y') {
      e.preventDefault();
      redo();
    }
  });

  // Setup Job Type Toggle
  // Setup Job Type Toggle
  const jobTypeSelect = document.getElementById("job-type");
  const observablesField = document.getElementById("observables-field");
  if (jobTypeSelect && observablesField) {
    jobTypeSelect.addEventListener("change", (e) => {
      if (e.target.value === "estimator") {
        observablesField.classList.remove("hidden");
      } else {
        observablesField.classList.add("hidden");
      }
    });
  }
});

// --- Mode Toggle ---
function setupModeToggle() {
  const btnBuilder = document.getElementById('mode-builder');
  const btnQpy = document.getElementById('mode-qpy');
  const configBuilder = document.getElementById('config-builder');
  const configQpy = document.getElementById('config-qpy');
  const builderArea = document.getElementById('builder-area');
  const qpyArea = document.getElementById('qpy-area');

  btnBuilder.addEventListener('click', () => {
    currentMode = 'builder';
    btnBuilder.className = "flex-1 py-1.5 text-xs font-bold rounded-lg bg-purple-600 text-white shadow transition-all";
    btnQpy.className = "flex-1 py-1.5 text-xs font-bold rounded-lg text-gray-400 hover:text-white transition-all";

    configBuilder.classList.remove('hidden');
    configQpy.classList.add('hidden');
    builderArea.classList.remove('hidden');
    qpyArea.classList.add('hidden');
  });

  btnQpy.addEventListener('click', () => {
    currentMode = 'qpy';
    btnQpy.className = "flex-1 py-1.5 text-xs font-bold rounded-lg bg-purple-600 text-white shadow transition-all";
    btnBuilder.className = "flex-1 py-1.5 text-xs font-bold rounded-lg text-gray-400 hover:text-white transition-all";

    configBuilder.classList.add('hidden');
    configQpy.classList.remove('hidden');
    builderArea.classList.add('hidden');
    qpyArea.classList.remove('hidden');
  });
}

// --- Grid Logic ---
function initGrid() {
  grid = [];
  for (let r = 0; r < nQubits; r++) {
    grid.push(new Array(nSteps).fill(null));
  }
  renderGrid();
}

function renderGrid() {
  const container = document.getElementById('circuit-lines');
  container.innerHTML = '';

  for (let r = 0; r < nQubits; r++) {
    const lineDiv = document.createElement('div');
    lineDiv.className = 'circuit-line';
    // IMPORTANT: wire click detection depends on reliable sizing
    lineDiv.style.position = 'relative';

    const label = document.createElement('div');
    label.className = 'qubit-label';
    label.textContent = `q[${r}]`;
    lineDiv.appendChild(label);

    const bar = document.createElement('div');
    bar.className = 'line-bar';
    bar.dataset.row = r;

    // Add drop listeners explicitly to each bar
    bar.addEventListener('dragover', allowDrop);
    bar.addEventListener('drop', handleDrop);

    lineDiv.appendChild(bar);

    // Render gates
    for (let c = 0; c < nSteps; c++) {
      const cell = grid[r][c];
      if (cell) {
        const gdiv = document.createElement('div');
        gdiv.className = 'placed-gate';
        gdiv.textContent = cell.gate.toUpperCase();

        // Style based on gate type
        if (cell.gate === 'cx') {
          if (cell.role === 'control') {
            gdiv.classList.add('gate-cx-control');
            gdiv.textContent = '●';
          } else {
            gdiv.classList.add('gate-cx-target');
            gdiv.textContent = '⊕';
          }
        } else {
          gdiv.classList.add('gate-' + cell.gate.toLowerCase());
        }

        // Initial position logic (Step width = 60px)
        gdiv.style.left = (c * 60 + 10) + 'px';
        gdiv.title = cell.gate;

        // Remove on click
        gdiv.addEventListener('click', (e) => {
          e.stopPropagation();
          saveState();
          grid[r][c] = null;
          renderGrid(); // Re-render to clear
        });

        bar.appendChild(gdiv);
      }
    }

    container.appendChild(lineDiv);
  }
}

// --- Drag & Drop Handlers ---

function setupPaletteDraggables() {
  document.querySelectorAll('.gate[draggable="true"]').forEach(el => {
    el.addEventListener('dragstart', ev => {
      ev.dataTransfer.setData('text/gate', el.dataset.gate);
      ev.dataTransfer.effectAllowed = "copy";
    });
  });
}

function allowDrop(ev) {
  ev.preventDefault();
}

function handleDrop(ev) {
  ev.preventDefault();
  const gateType = ev.dataTransfer.getData('text/gate');
  if (!gateType) return;

  // Use currentTarget to ensure we get the .line-bar, not a child element
  const bar = ev.currentTarget;
  const row = parseInt(bar.dataset.row);

  // Calculate column based on mouse position relative to the bar
  const rect = bar.getBoundingClientRect();
  const x = ev.clientX - rect.left;

  // Assume 60px per step + 10px padding offset
  let col = Math.floor((x - 10) / 60);

  // Bounds check
  if (col < 0) col = 0;
  if (col >= nSteps) col = nSteps - 1;

  saveState();
  onDropGate(gateType, row, col);
}

function onDropGate(gateType, row, col) {
  if (gateType === 'cx') {
    const column = grid.map(r => r[col]);
    const controlRow = column.findIndex(c => c && c.gate === 'cx' && c.role === 'control');
    const targetRow = column.findIndex(c => c && c.gate === 'cx' && c.role === 'target');

    if (controlRow === -1) {
      // Nothing in column -> Place Control
      grid[row][col] = { gate: 'cx', role: 'control' };
    } else if (controlRow !== -1 && targetRow === -1) {
      // Control exists, no target -> Place Target (if not same row)
      if (row !== controlRow) {
        grid[row][col] = { gate: 'cx', role: 'target' };
      } else {
        // Trying to overwrite control with control? Just ignore or re-place
        grid[row][col] = { gate: 'cx', role: 'control' };
      }
    } else {
      // Both exist or complex state -> Reset column? 
      // Let's just overwrite whatever is there with Control, clearing other CX in col to avoid partial states
      // Clean other CX parts in this column first
      for (let r = 0; r < nQubits; r++) {
        if (grid[r][col] && grid[r][col].gate === 'cx') grid[r][col] = null;
      }
      grid[row][col] = { gate: 'cx', role: 'control' };
    }

  } else {
    grid[row][col] = { gate: gateType };
  }
  renderGrid();
}

// --- Controls ---
function setupControls() {
  document.getElementById('add-qubit').addEventListener('click', () => {
    saveState();
    grid.push(new Array(nSteps).fill(null));
    nQubits++;
    renderGrid();
  });
  document.getElementById('remove-qubit').addEventListener('click', () => {
    if (nQubits > 1) {
      saveState();
      grid.pop();
      nQubits--;
      renderGrid();
    }
  });
  document.getElementById('add-step').addEventListener('click', () => {
    saveState();
    for (let r = 0; r < nQubits; r++) grid[r].push(null);
    nSteps++;
    renderGrid();
  });
  document.getElementById('remove-step').addEventListener('click', () => {
    if (nSteps > 1) {
      saveState();
      for (let r = 0; r < nQubits; r++) grid[r].pop();
      nSteps--;
      renderGrid();
    }
  });
}

// --- Submission ---
function buildCircuitJson() {
  const cells = [];
  for (let r = 0; r < nQubits; r++) {
    for (let c = 0; c < nSteps; c++) {
      const cell = grid[r][c];
      if (cell) {
        cells.push(Object.assign({ row: r, col: c }, cell));
      }
    }
  }
  return { nqubits: nQubits, nsteps: nSteps, cells };
}

async function submitJob() {
  const btn = document.getElementById("submitJobBtn");
  const resultDiv = document.getElementById("jobResult");
  const output = document.getElementById("resultOutput");
  const previewDiv = document.getElementById("circuit-preview");
  const previewImg = document.getElementById("circuit-image");

  btn.disabled = true;
  btn.innerHTML = `<i data-feather="loader" class="animate-spin w-4 h-4"></i> Sending...`;
  feather.replace();

  resultDiv.classList.remove("hidden");
  output.innerHTML = "Validating circuit and submitting to IBM Quantum...";

  try {
    let response;

    if (currentMode === 'qpy') {
      // --- QPY SUBMISSION ---
      const fileInput = document.getElementById('qpy-file');
      const backend = document.getElementById("backend-qpy").value;
      const shots = document.getElementById("shots-qpy").value;

      if (!fileInput.files[0]) throw new Error("Please select a .qpy file");

      const formData = new FormData();
      formData.append('qpy_file', fileInput.files[0]);
      formData.append('mode', 'qpy');
      formData.append('backend', backend);
      formData.append('shots', shots);

      response = await axios.post("/quantum/api/create-job", formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      });

    } else {
      // --- BUILDER SUBMISSION ---
      const backend = document.getElementById("backend").value || "ibm_brisbane";
      const shots = parseInt(document.getElementById("shots").value) || 1024;

      const jobType = document.getElementById("job-type") ? document.getElementById("job-type").value : "sampler";
      const observables = document.getElementById("observables") ? document.getElementById("observables").value : "";

      const circuitPayload = buildCircuitJson();

      response = await axios.post("/quantum/api/create-job", {
        backend,
        shots,
        circuit: circuitPayload,
        mode: "builder",
        job_type: jobType,
        observables: observables
      });
    }

    const data = response.data;

    let html = `
            <div class="space-y-2">
                <p><span class="text-green-400 font-bold">✓ Job Submitted Successfully</span></p>
                <p><strong>Job ID:</strong> <span class="text-purple-300 font-mono">${data.job_id}</span></p>
                <p><strong>Backend:</strong> ${data.backend}</p>
                <p><strong>Shots:</strong> ${data.shots}</p>
                 <a href="/dashboard" class="inline-block mt-2 text-xs bg-white/10 px-2 py-1 rounded hover:bg-white/20 transition">View in Dashboard -></a>
            </div>
        `;

    output.innerHTML = html;

    if (data.image_url) {
      previewImg.src = data.image_url;
      previewDiv.classList.remove("hidden");
    } else {
      previewDiv.classList.add("hidden");
    }

  } catch (err) {
    console.error(err);
    output.innerHTML = `<span class="text-red-400 font-bold">Error:</span> ${err.response?.data?.error || err.message}`;
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<span>Submit Job</span><i data-feather="send" class="w-4 h-4"></i>`;
    feather.replace();
  }
}

// --- Undo / Redo System ---
let historyStack = [];
let redoStack = [];

function saveState() {
  // Deep copy grid
  const gridCopy = JSON.parse(JSON.stringify(grid));
  historyStack.push({
    grid: gridCopy,
    nQubits: nQubits,
    nSteps: nSteps
  });
  // Clear redo stack on new action
  redoStack = [];
}

function restoreState(state) {
  grid = state.grid;
  nQubits = state.nQubits;
  nSteps = state.nSteps;
  renderGrid();
}

function undo() {
  if (historyStack.length === 0) return;

  // Save current state to redo stack
  const currentState = {
    grid: JSON.parse(JSON.stringify(grid)),
    nQubits: nQubits,
    nSteps: nSteps
  };
  redoStack.push(currentState);

  const prevState = historyStack.pop();
  restoreState(prevState);
  showToast("Undo", "info");
}

function redo() {
  if (redoStack.length === 0) return;

  // Save current state to history stack
  const currentState = {
    grid: JSON.parse(JSON.stringify(grid)),
    nQubits: nQubits,
    nSteps: nSteps
  };
  historyStack.push(currentState);

  const nextState = redoStack.pop();
  restoreState(nextState);
  showToast("Redo", "info");
}

// Simple Toast helper if not globally available
function showToast(msg, type = 'info') {
  const t = document.createElement("div");
  t.className = `fixed bottom-4 right-4 px-4 py-2 rounded shadow-lg text-sm font-bold z-50 animate-bounce ${type === 'info' ? 'bg-gray-800 text-white' : 'bg-red-800 text-white'}`;
  t.innerText = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 1000);
}