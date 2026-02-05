
import os

file_path = r"c:/Users/Krish/Documents/QuantuSight_submission/quantum_with_html_sep-6/backend/templates/index.html"

with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

# Define the start and end of the function to replace
start_marker = "function renderSchematicCircuit(container, qasmStr) {"
end_marker = "console.log(\"Schematic Circuit Rendered.\");"

start_idx = content.find(start_marker)
end_idx = content.find(end_marker)

if start_idx == -1 or end_idx == -1:
    print("Could not find function boundaries.")
    exit(1)

# Find the CLOSING brace of the function.
# The end_marker is inside the function.
# We want to replace from start_marker to the closing brace ~after~ end_marker.
# But simply replacing the body logic is enough.

# Let's replace the PARSER PART specifically.
parser_start = "// --- PARSE QASM ---"
parser_end = "// --- PLACEMENT ALGORITHM (ASAP) ---"

p_start_idx = content.find(parser_start, start_idx)
p_end_idx = content.find(parser_end, start_idx)

if p_start_idx == -1 or p_end_idx == -1:
    print("Could not find parser block.")
    exit(1)

new_parser_logic = """// --- PARSE QASM ---
            const lines = qasmStr.split('\\n');
            let numQubits = 5; 
            const gates = []; 
            
            lines.forEach(line => {
                line = line.trim();
                const qregMatch = line.match(/^qreg\s+\\w+\\[(\\d+)\\];/);
                if (qregMatch) numQubits = parseInt(qregMatch[1]);

                // Filter valid instruction lines
                if (line.includes(";") && !line.startsWith("qreg") && !line.startsWith("creg") && !line.startsWith("OPENQASM") && !line.startsWith("include") && !line.startsWith("barrier")) {
                     const cleanLine = line.replace(';', '').trim();
                     const firstSpace = cleanLine.indexOf(' ');
                     if (firstSpace !== -1) {
                         let gateToken = cleanLine.substring(0, firstSpace);
                         let gateName = gateToken;
                         let params = "";

                         if (gateName.includes('(')) {
                             const p = gateName.split('(');
                             gateName = p[0];
                             params = p[1].replace(')', '');
                         }

                         // Robust Regex for Qubits
                         const MATCH_QUBIT = /q\\[(\\d+)\\]/g;
                         const qubitMatches = [...cleanLine.matchAll(MATCH_QUBIT)];
                         const qubitIndices = qubitMatches.map(m => parseInt(m[1]));
                         
                         if (qubitIndices.length > 0) {
                             gates.push({ type: gateName, qubits: qubitIndices, params: params });
                         }
                     }
                }
            });

            // --- Debug Fallback ---
            if (gates.length === 0) {
                 console.warn("No gates parsed from QASM:", qasmStr);
                 container.innerHTML = `
                    <div class="text-left p-4 code font-mono text-xs text-yellow-500 overflow-auto h-full">
                        <p class="font-bold mb-2">No gates found to render.</p>
                        <p>Raw QASM:</p>
                        <pre class="bg-black/50 p-2 rounded border border-yellow-900 whitespace-pre-wrap break-words">${qasmStr}</pre>
                    </div>
                 `;
                 return;
            }

            if (numQubits > 20) numQubits = 20; // Clamp
            
            """

# Construct new content
new_content = content[:p_start_idx] + new_parser_logic + content[p_end_idx:]

with open(file_path, "w", encoding="utf-8") as f:
    f.write(new_content)

print("Successfully replaced parser logic.")
