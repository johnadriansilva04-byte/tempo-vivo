// Dev launcher: starts Vite, waits for port 1420, then opens Electron.
const { spawn } = require("child_process");
const path = require("path");
const http = require("http");

const root = path.resolve(__dirname, "..");

const vite = spawn("npm", ["run", "dev:vite"], {
  cwd: root,
  shell: true,
  stdio: "inherit",
});

function waitForPort(port, tries = 120) {
  return new Promise((resolve, reject) => {
    const attempt = (n) => {
      const req = http.get(`http://localhost:${port}`, () => resolve());
      req.on("error", () => {
        if (n <= 0) return reject(new Error("vite did not start"));
        setTimeout(() => attempt(n - 1), 500);
      });
      req.setTimeout(1000, () => { req.destroy(); attempt(n - 1); });
    };
    attempt(tries);
  });
}

(async () => {
  try {
    await waitForPort(1420);
    const env = { ...process.env, PRACINHA_DEV: "1" };
    delete env.ELECTRON_RUN_AS_NODE; // leaked by Electron-based hosts (e.g. Devin)
    const electron = spawn("npx", ["electron", "."], {
      cwd: root,
      shell: true,
      stdio: "inherit",
      env,
    });
    electron.on("exit", (code) => {
      vite.kill();
      process.exit(code ?? 0);
    });
  } catch (e) {
    console.error(e);
    vite.kill();
    process.exit(1);
  }
})();
