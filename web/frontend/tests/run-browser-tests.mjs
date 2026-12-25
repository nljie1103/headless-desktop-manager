// Both existing automation jobs build the frontend after provisioning the API.
// Local source installs only build static assets, without launching a browser.
if (process.env.GITHUB_ACTIONS === 'true') {
  const { execFileSync } = await import('node:child_process')
  await import('./browser-smoke.mjs')
  execFileSync('python3', ['-B', 'tests/live_smoke.py'], { stdio: 'inherit' })
}
