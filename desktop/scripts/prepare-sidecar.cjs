// Verifies the PyInstaller sidecar build exists before electron-builder runs.
const fs = require("fs");
const path = require("path");

const exe = path.resolve(__dirname, "..", "..", "core", "dist", "pracinha-core", "pracinha-core.exe");

if (!fs.existsSync(exe)) {
  console.error(
    [
      "",
      "Sidecar Python não encontrado:",
      `  ${exe}`,
      "",
      "Gere antes com (no PowerShell, dentro de core/):",
      "  uv sync --python 3.12",
      "  uv run pyinstaller --noconfirm --name pracinha-core --onedir main.py ^",
      "    --add-data \"prompts;prompts\" ^",
      "    --collect-all faster_whisper --collect-all ctranslate2 --collect-all edge_tts",
      "",
    ].join("\n")
  );
  process.exit(1);
}

console.log("[Pracinha] sidecar encontrado:", exe);
