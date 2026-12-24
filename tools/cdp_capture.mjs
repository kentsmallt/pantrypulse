// Minimal Chrome DevTools Protocol driver (Node >= 22 built-in WebSocket, no deps).
// Usage: node tools/cdp_capture.mjs <port> <scenario.json>
import { readFileSync, writeFileSync } from "node:fs";
const [port, scenarioPath] = process.argv.slice(2);
const scenario = JSON.parse(readFileSync(scenarioPath, "utf8"));
const targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
const page = targets.find(t => t.type === "page");
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise(r => ws.addEventListener("open", r));
let id = 0; const pending = new Map(); const errors = [];
ws.addEventListener("message", ev => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  if (m.method === "Runtime.exceptionThrown") errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
  if (m.method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(m.params.type)) errors.push(m.params.type + ": " + m.params.args.map(a => a.value ?? a.description).join(" "));
  if (m.method === "Log.entryAdded" && ["error", "warning"].includes(m.params.entry.level)) errors.push(m.params.entry.level + ": " + m.params.entry.text + " " + (m.params.entry.url || ""));
});
const send = (method, params = {}) => new Promise(res => { const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
const sleep = ms => new Promise(r => setTimeout(r, ms));
await send("Runtime.enable"); await send("Log.enable"); await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: scenario.width || 1920, height: scenario.height || 1080, deviceScaleFactor: 1, mobile: false });
for (const step of scenario.steps) {
  if (step.goto) { await send("Page.navigate", { url: step.goto }); await sleep(step.wait ?? 1500); }
  if (step.eval) { const r = await send("Runtime.evaluate", { expression: step.eval, awaitPromise: true, returnByValue: true }); if (r.result?.exceptionDetails) errors.push("eval: " + JSON.stringify(r.result.exceptionDetails)); else if (step.print) console.log(step.print, JSON.stringify(r.result.result.value)); }
  if (step.wait) await sleep(step.wait);
  if (step.shot) {
    const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: !!step.full });
    writeFileSync(step.shot, Buffer.from(r.result.data, "base64"));
    console.log("shot", step.shot);
  }
}
console.log("console_errors", JSON.stringify(errors));
ws.close();
