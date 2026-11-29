// @ts-check
const { defineConfig } = require('@playwright/test');
const path = require('path');
const fs = require('fs');
const localPython = path.resolve('.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const python = process.env.GALACTICO_PYTHON || (fs.existsSync(localPython) ? localPython : 'python');
// One port per concurrent run. Two suites sharing 8111 would each believe the
// other's server was theirs, which is the stale-process failure below again.
const port = Number(process.env.GALACTICO_E2E_PORT || 8111);
const base = `http://127.0.0.1:${port}`;
process.env.GALACTICO_URL = process.env.GALACTICO_URL || base;
// The season pages' specs run against the stub hosted app (e2e/season_stub_app.py): the
// hosted app as it ships, its upstreams replaced by invented data, on a port of its own.
const stubPort = Number(process.env.GALACTICO_STUB_PORT || 8112);
const stub = `http://127.0.0.1:${stubPort}`;
process.env.GALACTICO_STUB_URL = process.env.GALACTICO_STUB_URL || stub;

// Two projects. "archive" is every spec written before the season pages, against the full
// local app (the 2017/18 archive needs its corpus); "season" is e2e/season-*.spec.js, against
// the stub, and needs no corpus and no key. A run that names one project starts only that
// project's server (`npx playwright test --project=season` starts the stub alone, so the
// season job needs no corpus); a run that names neither starts both.
const SEASON = /season-.*\.spec\.js$/;
const asked = [];
process.argv.forEach((arg, i) => {
  if (arg.startsWith('--project=')) asked.push(arg.slice('--project='.length));
  else if (arg === '--project' && process.argv[i + 1]) asked.push(process.argv[i + 1]);
});
const wants = name => asked.length === 0 || asked.includes(name);

// Playwright owns the server lifecycle. An earlier run tested against a stale
// uvicorn still holding the previous bundle in an lru_cache, so a fix that was
// present in the artifact appeared to have failed. A test must never depend on a
// process it did not start.
//
// The server keeps an idle connection for an hour. Playwright's API requests
// (page.request) go through one keep-alive agent for the whole run that never
// drops an idle socket itself, while uvicorn closes one after 5 s by default: a
// request written onto a socket reused at that moment met "socket hang up" in
// CI (xi-extensions.spec.js, two requests about 5 s apart in adjacent tests).
const servers = [];
if (wants('archive')) {
  servers.push({
    command: `"${python}" -m uvicorn galactico.api.player_lab:app --port ${port} --log-level warning --timeout-keep-alive 3600`,
    url: `${base}/api/health`,
    reuseExistingServer: false,
    timeout: 120000,
    env: { PYTHONPATH: '.', PYTHONUTF8: '1' },
  });
}
if (wants('season')) {
  servers.push({
    command: `"${python}" e2e/season_stub_app.py`,
    url: `${stub}/__stub/health`,
    reuseExistingServer: false,
    timeout: 120000,
    env: { PYTHONPATH: '.', PYTHONUTF8: '1', GALACTICO_STUB_PORT: String(stubPort) },
  });
}

module.exports = defineConfig({
  testDir: './e2e',
  timeout: 30000,
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: { baseURL: base, screenshot: 'only-on-failure', trace: 'off' },
  projects: [
    { name: 'archive', testIgnore: SEASON, use: { baseURL: base } },
    { name: 'season', testMatch: SEASON, use: { baseURL: stub } },
  ],
  webServer: servers,
});
