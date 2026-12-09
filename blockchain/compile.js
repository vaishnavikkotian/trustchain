// Rebuild ProductRegistry.json:  npm install solc@0.8.24 && node blockchain/compile.js
const fs = require("fs"), path = require("path"), solc = require("solc");
const source = fs.readFileSync(path.join(__dirname, "contracts", "ProductRegistry.sol"), "utf8");
const out = JSON.parse(solc.compile(JSON.stringify({
  language: "Solidity",
  sources: { "ProductRegistry.sol": { content: source } },
  settings: { evmVersion: "paris", optimizer: { enabled: true, runs: 200 },
              outputSelection: { "*": { "*": ["abi", "evm.bytecode.object"] } } },
})));
if ((out.errors || []).some(e => e.severity === "error")) throw new Error(JSON.stringify(out.errors, null, 2));
const c = out.contracts["ProductRegistry.sol"].ProductRegistry;
fs.writeFileSync(path.join(__dirname, "ProductRegistry.json"),
  JSON.stringify({ abi: c.abi, bytecode: "0x" + c.evm.bytecode.object }));
console.log("Compiled ProductRegistry.json");
