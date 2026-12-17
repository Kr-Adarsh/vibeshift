// Optional regression check: requires Playwright and a Chromium browser.
const { chromium } = require("playwright");
const { spawn } = require("node:child_process");
const { resolve } = require("node:path");
const assert = require("node:assert/strict");

async function checkNavigation() {
  const key = "local-browser-regression-key";
  const server = spawn(process.env.PYTHON || (process.platform === "win32" ? "py" : "python3"), ["-B", "-u", "-c", `
import time
import vibeshift.app as app
from vibeshift.demo import Demo
from http.server import ThreadingHTTPServer
# Fake Spotify callbacks and delay fixture writes so Back can be tested mid-copy.
app.Spotify = lambda client, role, code, verifier: Demo(role)
original_call = Demo.call
def slow_call(self, *args, **kwargs):
    time.sleep(0.08)
    return original_call(self, *args, **kwargs)
Demo.call = slow_call
server = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
app.HOME = 'http://127.0.0.1:' + str(server.server_port)
app.KEY = '${key}'
print(app.HOME, flush=True)
server.serve_forever()
`], { cwd: resolve(__dirname, "..") });
  let browser;
  try {
    const url = await new Promise((resolve, reject) => {
      server.stdout.once("data", data => resolve(data.toString().trim()));
      server.stderr.once("data", data => reject(Error(data.toString())));
      server.once("error", reject);
      server.once("exit", code => reject(Error(`Test server exited: ${code}`)));
    });
    browser = await chromium.launch({
      executablePath: process.env.CHROMIUM_PATH || undefined,
      headless: true,
      args: ["--no-sandbox"],
    });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    async function api(path, data = {}) {
      const response = await page.request.post(url + path, {
        headers: { Origin: url, "X-Session": key }, data,
      });
      assert.equal(response.status(), 200, path);
      return response.json();
    }
    const preview = () => page.locator("#preview").waitFor({ state: "visible" });
    async function home() {
      await page.waitForURL(url + "/");
      await page.waitForFunction(() => typeof state !== "undefined" && !state.demo);
      assert.equal(await page.locator("#mode").innerText(), "Local session");
      assert.equal(await page.locator("#error").isVisible(), false);
    }

    await page.goto(url + "/#" + key);
    await home();
    await page.getByRole("button", { name: "Try demo", exact: true }).click();
    await page.waitForURL(url + "/demo");
    await preview();
    await page.locator("#review").click();
    assert.equal(await page.locator("#confirm").isVisible(), true);
    await page.goBack();
    await home();
    assert.equal(await page.locator("#client").isEnabled(), true);
    assert.equal(await page.locator("#source").isVisible(), true);
    await page.goForward();
    await preview();
    assert.equal(await page.locator("#confirm").isVisible(), false, "Navigating back must dismiss the old confirmation");
    assert.equal(page.url(), url + "/demo");
    await page.reload();
    await preview();

    // Revalidation of a cached page must not reset the selected checkboxes.
    await page.locator("#full").click();
    const selection = await page.locator("#selection").innerText();
    const restored = page.waitForResponse(response => response.url() === url + "/demo/plan");
    await page.evaluate(() => dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
    await restored;
    assert.equal(await page.locator("#selection").innerText(), selection);

    // Repeated clicks before the first response should submit only one scan.
    let scans = 0;
    await page.route("**/demo/scan", async route => {
      scans++;
      await new Promise(resolve => setTimeout(resolve, 100));
      await route.continue();
    });
    const oldPlan = await page.evaluate(() => plan.key);
    await page.evaluate(() => {
      document.getElementById("scan").click();
      document.getElementById("scan").click();
    });
    await page.waitForFunction(old => typeof plan !== "undefined" && plan && plan.key !== old, oldPlan);
    assert.equal(scans, 1);
    await page.unroute("**/demo/scan");

    let copies = 0;
    await page.route("**/demo/apply", async route => {
      copies++;
      await new Promise(resolve => setTimeout(resolve, 100));
      await route.continue();
    });
    await page.locator("#review").click();
    await page.evaluate(() => {
      document.getElementById("submit").click();
      document.getElementById("submit").click();
    });
    await page.locator("#busy").waitFor({ state: "visible" });
    await page.goBack();
    await home();
    assert.equal(await page.locator("#busy").isVisible(), false);
    await page.goForward();
    await page.locator("#done").waitFor({ state: "visible" });
    assert.equal(copies, 1);
    assert.equal(await page.locator("#outcome").innerText(), "DEMO COMPLETE");
    await page.unroute("**/demo/apply");
    const result = await page.locator("#result").innerText();
    await page.reload();
    await page.locator("#done").waitFor({ state: "visible" });
    assert.equal(await page.locator("#result").innerText(), result);

    // A failed status poll must recover instead of leaving the spinner stuck.
    const snapshot = await api("/demo/status");
    let polls = 0;
    await page.route("**/demo/status", route => {
      polls++;
      if (polls === 1) return route.fulfill({ json: { ...snapshot, phase: "copying", progress: "Connecting", report: [] } });
      if (polls === 2) return route.fulfill({ status: 503, json: { error: "Temporary test outage" } });
      return route.continue();
    });
    await page.locator("#scan").click();
    await page.locator("#error").waitFor({ state: "visible" });
    assert.equal(await page.locator("#error").innerText(), "Temporary test outage");
    await preview();
    assert.ok(polls >= 3);
    assert.equal(await page.locator("#error").isVisible(), false);
    await page.unroute("**/demo/status");

    // If Spotify accepted the operation but its HTTP response was lost, recover
    // through status checks without sending the transfer request again.
    let interruptedCopies = 0;
    await page.route("**/demo/apply", async route => {
      interruptedCopies++;
      await route.fetch();
      await route.abort("failed");
    });
    await page.locator("#full").click();
    await page.locator("#review").click();
    await page.getByRole("button", { name: "Simulate copy", exact: true }).click();
    await page.locator("#error").waitFor({ state: "visible" });
    assert.match(await page.locator("#error").innerText(), /Connection lost/);
    await page.locator("#done").waitFor({ state: "visible" });
    assert.equal(interruptedCopies, 1);
    assert.equal(await page.locator("#error").isVisible(), false);
    await page.unroute("**/demo/apply");
    await page.getByRole("button", { name: "Exit demo", exact: true }).click();
    await home();

    // A pending Spotify login should still finish after reloading the home page.
    for (const role of ["source", "destination"]) {
      const login = await api("/login", { client: "a".repeat(32), role });
      await page.reload();
      await page.waitForFunction(role => typeof pendingRole !== "undefined" && pendingRole === role, role);
      assert.equal(await page.locator("#loginLink").isVisible(), false, "A refresh must not display an empty login link");
      const oauthState = new URL(login.url).searchParams.get("state");
      const callback = await page.request.get(url + "/callback?state=" + encodeURIComponent(oauthState) + "&code=fixture-code");
      assert.equal(callback.status(), 200);
      await page.waitForFunction(role => state.accounts[role]?.id === "demo-" + role, role);
    }
    const connection = await api("/status");
    assert.equal(connection.demo, false);
    assert.equal(Object.keys(connection.accounts).length, 2);

    // Direct demo links, trailing slash, and Exit demo must preserve real accounts.
    await page.goto(url + "/demo/#" + key);
    await preview();
    assert.equal(page.url(), url + "/demo/");
    await page.getByRole("button", { name: "Exit demo", exact: true }).click();
    await home();
    const after = await api("/status");
    assert.deepEqual(after.accounts, connection.accounts);
    assert.equal(after.client, connection.client);
    assert.deepEqual(after.report, []);
    const guest = await browser.newPage();
    await guest.goto(url + "/demo");
    await guest.locator("#error").waitFor({ state: "visible" });
    assert.match(await guest.locator("#error").innerText(), /full link printed in your terminal/);
    assert.deepEqual(errors, []);
    console.log("PASS: Back/Forward, refresh, cached pages, Back during copying, duplicate clicks, polling recovery, lost transfer response, pending login refresh, direct links, isolated real/demo sessions, and complete offline transfer.");
  } finally {
    if (browser) await browser.close();
    server.kill();
  }
}
checkNavigation().catch(error => { console.error(error); process.exitCode = 1; });
