// Run from fulfillment/ with web dependencies installed. All traffic stays on localhost.
const assert = require("node:assert/strict");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { once } = require("node:events");

async function listen(server) {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  return server.address().port;
}

async function check() {
  const backend = http.createServer((request, response) => {
    setTimeout(() => response.end("ok"), 31_000);
  });
  const backendPort = await listen(backend);
  const reservation = net.createServer();
  const webPort = await listen(reservation);
  await new Promise((resolve) => reservation.close(resolve));
  const webDir = path.resolve(__dirname, "../web");
  const next = spawn(process.execPath, [
    path.join(webDir, "node_modules/next/dist/bin/next"), "dev", "--webpack",
    "--hostname", "127.0.0.1", "--port", String(webPort),
  ], {
    cwd: webDir,
    env: { ...process.env, INTERNAL_API_URL: `http://127.0.0.1:${backendPort}` },
    stdio: ["ignore", "pipe", "pipe"],
  });
  try {
    const ready = new Promise((resolve, reject) => {
      let output = "";
      for (const stream of [next.stdout, next.stderr]) {
        stream.on("data", (chunk) => {
          output += chunk;
          if (output.includes("Ready in")) resolve();
        });
      }
      next.once("exit", () => reject(new Error("Next.js exited before becoming ready")));
    });
    await Promise.race([
      ready,
      new Promise((_, reject) => setTimeout(() => reject(new Error("Next.js startup timed out")), 20_000).unref()),
    ]);
    const response = await fetch(`http://127.0.0.1:${webPort}/api/v1/chat`, {
      signal: AbortSignal.timeout(40_000),
    });
    assert.equal(response.status, 200);
    assert.equal(await response.text(), "ok");
    console.log("Proxy returned the delayed backend response successfully.");
  } finally {
    next.kill("SIGTERM");
    backend.closeAllConnections();
    backend.close();
  }
}

check().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
