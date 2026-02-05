
import os

file_path = r"c:/Users/Krish/Documents/QuantuSight_submission/quantum_with_html_sep-6/backend/templates/index.html"

with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

# Locate the function body again to update the RENDERER part
# We assume the parser is good (from previous fix). 
# We target the DOM GENERATION section.

start_marker = "// --- DOM GENERATION ---"
# We'll replace from here to the end of the function
end_marker = "console.log(\"Schematic Circuit Rendered.\");"

start_idx = content.find(start_marker)
end_idx = content.find(end_marker)

if start_idx == -1 or end_idx == -1:
    print("Could not find DOM Generation block.")
    exit(1)

new_renderer_logic = """// --- DOM GENERATION ---
            // Create rows
            const rowElements = [];
            const ROW_HEIGHT = 48; // 40px + 8px margin per CSS

            for(let i=0; i<numQubits; i++) {
                const row = document.createElement('div');
                row.className = 'circuit-row';
                
                const label = document.createElement('div');
                label.className = 'qubit-label';
                label.innerText = `q[${i}]`;
                
                const wire = document.createElement('div');
                wire.className = 'circuit-wire';
                wire.style.minWidth = `${totalWidth}px`;
                
                row.appendChild(label);
                row.appendChild(wire);
                container.appendChild(row);
                rowElements.push(wire);
            }

            // Render Gates
            placedGates.forEach(gate => {
                const q1 = gate.qubits[0];
                if (q1 >= numQubits) return;

                const leftPos = START_OFFSET + gate.step * STEP_WIDTH;
                
                // Common positioning helper
                const centerStyle = "top: 50%; transform: translateY(-50%);";

                // Multi-qubit (CX)
                if (gate.qubits.length > 1) {
                    const q2 = gate.qubits[1]; 
                    if (q2 >= numQubits) return;

                    const minQ = Math.min(q1, q2);
                    const qDist = Math.abs(q1 - q2);

                    // 1. Control
                    const controlEl = document.createElement('div');
                    controlEl.className = 'gate gate-cx-control';
                    controlEl.innerText = '●';
                    controlEl.style.position = 'absolute';
                    controlEl.style.left = `${leftPos + 9}px`; 
                    controlEl.style.cssText += centerStyle; // Center on wire
                    rowElements[q1].appendChild(controlEl);

                    // 2. Target
                    const targetEl = document.createElement('div');
                    targetEl.className = 'gate gate-cx-target';
                    targetEl.innerText = '⊕';
                    targetEl.style.position = 'absolute';
                    targetEl.style.left = `${leftPos + 4}px`;
                    targetEl.style.cssText += centerStyle; // Center on wire
                    rowElements[q2].appendChild(targetEl);
                    
                    // 3. Connector Line
                    const connector = document.createElement('div');
                    connector.style.position = 'absolute';
                    connector.style.left = `${leftPos + 15}px`;
                    connector.style.width = '2px';
                    connector.style.backgroundColor = 'rgba(255,255,255,0.5)';
                    connector.style.zIndex = '1';
                    
                    // Height is distance * row_height
                    connector.style.height = `${qDist * ROW_HEIGHT}px`; 
                    
                    if (q1 < q2) {
                        // Control is above Target -> Line goes DOWN from Control
                        connector.style.top = '50%'; 
                        rowElements[q1].appendChild(connector);
                    } else {
                        // Control is below Target -> Line goes DOWN from Target (to Control)
                        // Or UP from Control? 
                        // Simpler: Always draw DOWN from the higher (smaller index) qubit
                        // Parent is rowElements[minQ]
                        
                        // We need to attach to the upper wire
                        // But we are in the loop for 'gate'. 
                        // Logic: connector is attached to the UPPER wire (minQ) and covers height.
                        
                        // Re-do connector logic:
                        // Attach to minQ wire.
                        // connector.style.top = '50%';
                        // connector.style.height = ...
                    }
                } 
            });
            
            // Re-loop for cleaner connector logic (or just fix above)
            placedGates.forEach(gate => {
                 if (gate.qubits.length > 1) {
                    const q1 = gate.qubits[0];
                    const q2 = gate.qubits[1];
                    if (q1 >= numQubits || q2 >= numQubits) return;
                    
                    const leftPos = START_OFFSET + gate.step * STEP_WIDTH;
                    const minQ = Math.min(q1, q2);
                    const qDist = Math.abs(q1 - q2);
                    
                    const connector = document.createElement('div');
                    connector.style.position = 'absolute';
                    connector.style.left = `${leftPos + 15}px`;
                    connector.style.width = '2px';
                    connector.style.backgroundColor = 'rgba(255,255,255,0.5)';
                    connector.style.zIndex = '5'; // Below gates (10)
                    
                    connector.style.top = '50%';
                    connector.style.height = `${qDist * ROW_HEIGHT}px`;
                    
                    // Append to the upper wire
                    rowElements[minQ].appendChild(connector);
                 }
            });

            // Re-render single gates (clearing previous partial loop above)
            // Actually, let's restart the loop cleanly.
             
            """

# Rewriting the loop logic fully
final_renderer_block = """// --- DOM GENERATION ---
            const rowElements = [];
            const ROW_HEIGHT = 48; // 40px + 8px margin

            for(let i=0; i<numQubits; i++) {
                const row = document.createElement('div');
                row.className = 'circuit-row';
                const label = document.createElement('div');
                label.className = 'qubit-label';
                label.innerText = `q[${i}]`;
                const wire = document.createElement('div');
                wire.className = 'circuit-wire';
                wire.style.minWidth = `${totalWidth}px`;
                row.appendChild(label);
                row.appendChild(wire);
                container.appendChild(row);
                rowElements.push(wire);
            }

            placedGates.forEach(gate => {
                const q1 = gate.qubits[0];
                if (q1 >= numQubits) return;
                const leftPos = START_OFFSET + gate.step * STEP_WIDTH;
                const centerStyle = "top: 50%; transform: translateY(-50%);";

                if (gate.qubits.length > 1) {
                    const q2 = gate.qubits[1];
                    if (q2 >= numQubits) return;
                    
                    const minQ = Math.min(q1, q2);
                    const qDist = Math.abs(q1 - q2);

                    // Connector (attached to upper wire)
                    const connector = document.createElement('div');
                    connector.style.position = 'absolute';
                    connector.style.left = `${leftPos + 15}px`;
                    connector.style.width = '2px';
                    connector.style.backgroundColor = 'white';
                    connector.style.zIndex = '5';
                    connector.style.top = '50%'; 
                    connector.style.height = `${qDist * ROW_HEIGHT}px`;
                    rowElements[minQ].appendChild(connector);

                    // Control Dot (on q1)
                    const controlEl = document.createElement('div');
                    controlEl.className = 'gate gate-cx-control';
                    controlEl.innerText = ''; // Dot only via CSS radius
                    controlEl.style.position = 'absolute';
                    controlEl.style.left = `${leftPos + 9}px`;
                    controlEl.style.cssText += centerStyle;
                    rowElements[q1].appendChild(controlEl);

                    // Target Cross (on q2)
                    const targetEl = document.createElement('div');
                    targetEl.className = 'gate gate-cx-target';
                    targetEl.innerText = '+';
                    targetEl.style.display = 'flex';
                    targetEl.style.alignItems = 'center';
                    targetEl.style.justifyContent = 'center';
                    targetEl.style.position = 'absolute';
                    targetEl.style.left = `${leftPos + 4}px`;
                    targetEl.style.cssText += centerStyle;
                    rowElements[q2].appendChild(targetEl);

                } else {
                    // Single Gate
                    const el = document.createElement('div');
                    const isMeasure = gate.type === 'measure';
                    el.className = `gate gate-` + (['h','x','y','z','rx','ry','rz','measure'].includes(gate.type) ? gate.type : 'default');
                    if (isMeasure) el.className += ' gate-measure';
                    
                    el.innerText = gate.type.toUpperCase();
                    if (gate.params) el.title = `${gate.type}(${gate.params})`;
                    else el.title = gate.type;
                    
                    el.style.position = 'absolute';
                    el.style.left = `${leftPos}px`;
                     el.style.cssText += centerStyle;
                    
                    rowElements[q1].appendChild(el);
                }
            });
            
            """

# Construct new content
new_content = content[:start_idx] + final_renderer_block + content[end_idx:]

with open(file_path, "w", encoding="utf-8") as f:
    f.write(new_content)

print("Successfully replaced DOM Generation logic.")
