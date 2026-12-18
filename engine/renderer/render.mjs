import { mkdir, rename } from 'node:fs/promises';
import { join } from 'node:path';
import { createRequire } from 'node:module';

const [
  browserPath,
  url,
  base,
  frames,
  rawWidth,
  rawHeight,
  rawFps,
  rawTotal,
  profile,
  deps,
  format,
  sampleTimes,
  softwareWebgl,
] = process.argv.slice(2);

if (!browserPath || !url || !base || !frames || !deps) {
  console.error('Usage: node render.mjs <browser> <url> <base> <framesDir> <w> <h> <fps> <total> <profileDir> <depsPkgJson> <format> [sampleTimesJson] [softwareWebgl]');
  process.exit(2);
}

const puppeteerModule = createRequire(deps)('puppeteer-core');
const puppeteer = puppeteerModule.default ?? puppeteerModule;
const [width, height, fps, total] = [rawWidth, rawHeight, rawFps, rawTotal].map(Number);
const proxyBypass = new URL(base).host;

const launchArgs = [
  '--enable-webgl',
  '--ignore-gpu-blocklist',
  '--disable-background-networking',
  '--disable-component-update',
  '--disable-sync',
  '--no-first-run',
  '--force-webrtc-ip-handling-policy=disable_non_proxied_udp',
  '--proxy-server=http://127.0.0.1:1',
  '--proxy-bypass-list=<-loopback>;' + proxyBypass,
];

if (process.platform === 'linux') {
  launchArgs.push('--no-sandbox', '--disable-setuid-sandbox');
}
if (softwareWebgl === '1') {
  launchArgs.push('--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader');
}

let browser;
try {
  await mkdir(profile, { recursive: true });
  browser = await puppeteer.launch({
    executablePath: browserPath,
    headless: true,
    pipe: true,
    userDataDir: profile,
    timeout: 45000,
    args: launchArgs,
  });

  const page = await browser.newPage();
  await page.setViewport({ width, height, deviceScaleFactor: 1 });
  await page.setBypassServiceWorker(true);
  await page.setRequestInterception(true);

  const diagnostics = { failedResources: [], sceneErrors: [], frames: [] };
  const record = (target, message) => {
    if (target.length < 20) target.push(String(message).replace(base, '[studio]/').slice(0, 300));
  };

  page.on('pageerror', error => {
    record(diagnostics.sceneErrors, error.message);
    console.error('SCENE_ERROR:', error.message);
  });
  page.on('requestfailed', request => record(diagnostics.failedResources, request.url()));
  page.on('response', response => {
    if (response.status() >= 400 && !response.url().endsWith('/favicon.ico')) {
      record(diagnostics.failedResources, `${response.status()} ${response.url()}`);
    }
  });
  page.on('request', request => {
    const allowed = request.url().startsWith(base) || /^(data:|blob:)/.test(request.url());
    void (allowed ? request.continue() : request.abort()).catch(() => {});
  });
  page.on('popup', popup => { void popup.close().catch(() => {}); });

  const response = await page.goto(url, { waitUntil: 'load', timeout: 30000 });
  if (!response?.ok()) throw new Error('Scene returned HTTP ' + response?.status());

  await page.waitForFunction(
    'typeof window.renderFrame === "function" || typeof window.renderAtTime === "function"',
    { timeout: 15000 }
  );
  await page.evaluate(async () => { await window.__ASSETS_READY; });
  await page.evaluate(() => document.fonts.ready.then(() => true));

  const probe = await page.evaluate(() => {
    const gl = document.createElement('canvas').getContext('webgl2')
      || document.createElement('canvas').getContext('webgl');
    const info = gl?.getExtension('WEBGL_debug_renderer_info');
    return {
      webgl: Boolean(gl),
      webgl2: Boolean(document.createElement('canvas').getContext('webgl2')),
      renderer: info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : null,
    };
  });
  console.log('STUDIO_PROBE ' + JSON.stringify(probe));

  const times = sampleTimes ? JSON.parse(sampleTimes) : null;
  const count = times ? times.length : total;
  const started = Date.now();

  for (let index = 0; index < count; index += 1) {
    const time = times ? times[index] : index / fps;
    const frame = times ? Math.floor(time * fps) : index;
    await page.evaluate(async parameters => {
      if (typeof window.renderFrame === 'function') await window.renderFrame(parameters);
      else await window.renderAtTime(parameters.time);
    }, { frame, time, fps, width, height, total });

    if (times) {
      diagnostics.frames.push(await page.evaluate(t => ({
        time: t,
        brokenImages: [...document.images].filter(img => img.complete && !img.naturalWidth).length,
        textOutsideViewport: [...document.querySelectorAll('body *')].slice(0, 2500)
          .filter(element => [...element.childNodes].some(node => node.nodeType === 3 && node.textContent.trim()))
          .filter(element => {
            const bounds = element.getBoundingClientRect();
            return bounds.width > 0 && bounds.height > 0 &&
              (bounds.left < -2 || bounds.top < -2 || bounds.right > innerWidth + 2 || bounds.bottom > innerHeight + 2);
          }).length,
      }), time));
    }

    const outPath = join(frames, 'frame-' + String(index + 1).padStart(6, '0') + '.png');
    const pending = outPath + '.partial';
    await page.screenshot({
      type: 'png',
      path: pending,
      captureBeyondViewport: false,
      omitBackground: format !== 'mp4',
    });
    await rename(pending, outPath);

    if (!times && (index === count - 1 || (index + 1) % 60 === 0)) {
      const elapsed = ((Date.now() - started) / 1000).toFixed(1);
      console.log(`Captured ${index + 1}/${count} frames (${elapsed}s)`);
    }
  }

  console.log('STUDIO_PREVIEW ' + JSON.stringify(diagnostics));
} finally {
  if (browser) await browser.close();
}
