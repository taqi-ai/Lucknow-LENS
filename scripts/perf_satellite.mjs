// Frame-time check of the satellite layer, desktop and phone-sized, against the running dev server.
// Usage: start the dev server (npm run dev), then from the repo root: node scripts/perf_satellite.mjs
import { createRequire } from 'node:module';
const require = createRequire(process.cwd() + '/package.json');
const puppeteer = require('puppeteer-core');

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
// ESRI_EVAL=1 adds the dev-only ?esriEval switch (Esri without an ArcGIS key, localhost dev builds only).
const URL = 'http://localhost:3000/?harness' + (process.env.ESRI_EVAL ? '&esriEval' : '');
const VIEWS = {
  oldcity: { t: [-3900, -2400], az: 0.6, pi: 0.75, d: 900, night: false },
  hazratganj: { t: [-400, 400], az: 2.2, pi: 0.6, d: 700, night: false },
  overview: { t: [0, 0], az: 0.3, pi: 0.9, d: 6000, night: false },
};
const DEVICES = [
  { id: 'desktop', width: 1400, height: 900, dpr: 1, mobile: false, cpu: 1 },
  { id: 'phone-4xCPU', width: 390, height: 844, dpr: 2.75, mobile: true, cpu: 4,
    ua: 'Mozilla/5.0 (Linux; Android 13; SM-A546B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36' },
];

const browser = await puppeteer.launch({
  executablePath: CHROME, headless: 'new',
  args: ['--enable-gpu', '--ignore-gpu-blocklist', '--use-angle=d3d11', '--enable-unsafe-swiftshader=false'],
});
const out = {};
try {
  const only = process.env.PERF_DEVICE;   // e.g. PERF_DEVICE=phone-4xCPU to run one device
  for (const dev of DEVICES.filter((d) => !only || d.id === only)) {
    const page = await browser.newPage();
    await page.setViewport({ width: dev.width, height: dev.height, deviceScaleFactor: dev.dpr, isMobile: dev.mobile, hasTouch: dev.mobile });
    if (dev.ua) await page.setUserAgent(dev.ua);
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e).slice(0, 200)));
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text().slice(0, 200)); });
    await page.goto(URL, { waitUntil: 'domcontentloaded', timeout: 90000 });
    await page.waitForFunction(() => !!(window.__LENS && window.__LENS.setShot), { timeout: 90000 });
    await new Promise((r) => setTimeout(r, 8000));
    const cdp = await page.target().createCDPSession();
    if (dev.cpu > 1) await cdp.send('Emulation.setCPUThrottlingRate', { rate: dev.cpu });
    out[dev.id] = { gpu: await page.evaluate(() => window.__LENS.state().gpu) };
    for (const [name, shot] of Object.entries(VIEWS)) {
      // Satellite (Esri) on vs off.
      const modes = [true, false];
      for (const mode of modes) {
        const sat = typeof mode === 'boolean' ? mode : true;
        const provider = typeof mode === 'string' ? mode : null;
        const r = await page.evaluate(async (s, on, provider) => {
          const L = window.__LENS; L.layers({ satellite: on }); if (provider) await L.imagery(provider);
          L.setShot(s); await new Promise((q) => setTimeout(q, 3000)); L.setShot(s);
          await L.waitSettled(25000); await new Promise((q) => setTimeout(q, 4000));
          const m = await L.measure(4000);
          const st = L.satellite();
          return { fps: m.fps, p50: m.frameMsP50, p95: m.frameMsP95, low1: m.fps1PercentLow, calls: m.drawCalls, tris: m.triangles,
                   textures: m.textures, heapMB: m.jsHeapMB, provider: st.provider, satDrawn: st.drawn, maxZoomDrawn: st.maxZoomDrawn, requests: st.requests, failed: st.failed };
        }, shot, sat, provider);
        const key = typeof mode === 'string' ? mode : sat ? 'sat' : 'nosat';
        out[dev.id][`${name}_${key}`] = r;
        console.log(dev.id, name, key, JSON.stringify(r));
      }
    }
    out[dev.id].errors = errors.slice(0, 10);
    await page.close();
  }
} finally {
  await browser.close();
}
console.log('RESULT ' + JSON.stringify(out));
