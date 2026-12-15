// 哈Gemi Live2D 待机循环录制器（离线工具，桌宠运行时不依赖它）
//
// 用无头 Chrome 打开 langcore-live2d-studio 的 Vite dev server，直接调用引擎自带的
// Live2DWebGLRenderer + Live2DPhysicsEngine，按「虚拟时钟」逐帧渲染透明 PNG：
//   - 所有周期运动（呼吸/摇头/尾巴/引擎内部 timeSec 动效/物理微风）都映射到同一个循环周期 L，
//     先预热若干圈让 Physics3 摆锤进入稳态，再录最后一圈 -> 首尾无缝。
//   - 眨眼在固定时间点触发（单眨 + 一次双眨），结果可复现。
//
// 用法（先在 Live2D 仓库里 `npm run dev -- --port 5173`）：
//   node tools/live2d_idle/record_idle.mjs --engine F:/langcore-live2d-studio --out <帧目录>
// 输出：<帧目录>/base/*.png（完整帧）+ <帧目录>/gaze_<ix>_<iy>/*.png（各视线方向的眼部裁剪）
// 可选：--url http://localhost:5173  --seconds 6  --fps 24  --chrome "C:/.../chrome.exe"

import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
}

const ENGINE = arg('engine', 'F:/langcore-live2d-studio');
const OUT = arg('out', null);
const URL_BASE = arg('url', 'http://localhost:5173');
const LOOP_SECONDS = Number(arg('seconds', '6'));
const FPS = Number(arg('fps', '24'));
const WARMUP_LOOPS = Number(arg('warmup', '6'));
// 眼神方向网格（ParamEyeBallX/Y，范围 -1..1）与眼部裁剪区（渲染像素，覆盖双眼 + 头部摆动余量）
const GAZE_X = [-1, -0.5, 0, 0.5, 1];
const GAZE_Y = [-1, 0, 1];
const EYE_CROP = [240, 340, 384, 168];
const CHROME = arg(
  'chrome',
  [
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  ].find((p) => fs.existsSync(p))
);
if (!OUT) {
  console.error('missing --out <frames dir>');
  process.exit(2);
}
fs.mkdirSync(OUT, { recursive: true });

// 复用 Live2D 仓库里已有的 ws 依赖，不给桌宠项目引入 node_modules
const requireFromEngine = createRequire(path.join(ENGINE, 'package.json'));
const WebSocket = requireFromEngine('ws');

const PORT = 9333 + Math.floor(Math.random() * 400);
const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), 'hagemi-rec-'));
const chrome = spawn(
  CHROME,
  [
    '--headless=new',
    `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${profileDir}`,
    '--force-device-scale-factor=1',
    '--hide-scrollbars',
    '--no-first-run',
    '--ignore-gpu-blocklist',
    '--enable-unsafe-swiftshader',
    'about:blank',
  ],
  { stdio: 'ignore' }
);

async function getPageWsUrl() {
  for (let i = 0; i < 100; i++) {
    try {
      const res = await fetch(`http://127.0.0.1:${PORT}/json/list`);
      const list = await res.json();
      const page = list.find((t) => t.type === 'page');
      if (page) return page.webSocketDebuggerUrl;
    } catch {}
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error('Chrome DevTools endpoint not reachable');
}

let msgId = 0;
const pending = new Map();
function send(ws, method, params = {}) {
  const id = ++msgId;
  ws.send(JSON.stringify({ id, method, params }));
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
}
async function evaluate(ws, expression) {
  const r = await send(ws, 'Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) {
    throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  }
  return r.result.value;
}

// ---- 页面内执行的录制逻辑 ----
const PAGE_SETUP = (cfg) => `(async () => {
  const cfg = ${JSON.stringify(cfg)};
  let vnow = 0;
  performance.now = () => vnow;          // 渲染器内部 timeSec 走虚拟时钟

  const { Live2DWebGLRenderer } = await import('/src/engine/webglRenderer.ts');
  const { Live2DPhysicsEngine } = await import('/src/engine/physics.ts');
  const { createDefaultParams } = await import('/src/types/live2d.ts');
  const { findCharacterPack } = await import('/src/characters/registry.ts');
  const { parseRigManifest } = await import('/src/characters/parseRig.ts');

  const pack = findCharacterPack(cfg.character);
  if (!pack) throw new Error('character pack not found: ' + cfg.character);
  const raw = await (await fetch(pack.rigUrl)).json();
  const manifest = parseRigManifest(raw, pack.id);

  document.documentElement.style.cssText = 'margin:0;background:transparent';
  document.body.innerHTML = '';
  document.body.style.cssText = 'margin:0;background:transparent;overflow:hidden';
  const canvas = document.createElement('canvas');
  canvas.style.cssText = 'display:block;width:' + cfg.canvasW + 'px;height:' + cfg.canvasH + 'px';
  document.body.appendChild(canvas);

  const renderer = new Live2DWebGLRenderer(canvas);
  await renderer.loadRig(manifest, pack.render);
  let physics = new Live2DPhysicsEngine();
  let gaze = { x: 0, y: 0 };
  const physCfg = {
    enabled: true, hairStiffness: 1.0, hairDamping: 0.72, eyeJellyIntensity: 1.15,
    clothIntensity: 1.15, earBounce: 1.1, bustIntensity: 1.0, bustSoftness: 1.0,
    breathEnabled: false, breathSpeed: 1.0, breathAmp: 1.0,   // 呼吸由下面的周期函数接管
    autoBlink: false, blinkInterval: 3.4, ledPulse: true,      // 眨眼改为固定时间点
  };
  const renderOpts = {
    showMeshWireframe: false, showPivots: false, showBounds: false,
    backgroundStyle: 'transparent', zoom: cfg.zoom, panX: 0, panY: cfg.panY,
  };

  const L = cfg.loopSeconds;
  const TAU = Math.PI * 2;
  const A = L / TAU;               // 让「周期化时钟」的最大速度 ≈ 真实时间流速
  const blinks = cfg.blinks;       // 秒
  const BLINK_DUR = 0.19;
  function blinkMult(t) {
    for (const b0 of blinks) {
      const p = (t - b0) / BLINK_DUR;
      if (p >= 0 && p < 1) {
        const closed = p < 0.36 ? Math.sin((p / 0.36) * Math.PI / 2) : Math.cos(((p - 0.36) / 0.64) * Math.PI / 2);
        return Math.max(0, 1 - closed);
      }
    }
    return 1;
  }
  function inputs(t) {
    const ph = TAU * t / L;
    const p = createDefaultParams();
    p.ParamBreath = 0.5 + 0.5 * Math.sin(2 * ph - Math.PI / 2);      // 每圈 2 次呼吸
    p.ParamAngleX = 3.2 * Math.sin(ph);
    p.ParamAngleY = 1.6 * Math.sin(2 * ph - Math.PI / 2 - 0.5);       // 随呼吸轻点头
    p.ParamAngleZ = 2.4 * Math.sin(ph + 0.7);
    p.ParamBodyAngleX = 1.4 * Math.sin(ph - 0.45);
    p.ParamBodyAngleZ = 1.1 * Math.sin(ph + 0.25);
    // 视线固定为某个方向：底图用正视，其余方向只录眼部裁剪，桌宠运行时按鼠标位置叠加
    p.ParamEyeBallX = gaze.x;
    p.ParamEyeBallY = gaze.y;
    p.ParamArmL = 0.035 * Math.sin(2 * ph - 0.4);
    p.ParamArmR = 0.035 * Math.sin(2 * ph + 0.2);
    const m = blinkMult(t);
    p.ParamEyeLOpen *= m;
    p.ParamEyeROpen *= m;
    return p;
  }
  // 周期化：任何 sin(ω·τ) 在 τ = A·sin(2πt/L) 下都以 L 为周期，且全程平滑
  const cyc = (t, off) => off + A * Math.sin(TAU * t / L);

  const SUB = cfg.substeps;
  const dt = 1 / (cfg.fps * SUB);
  let t = 0;
  function step() {
    const tl = t % L;
    vnow = cyc(tl, 100) * 1000;
    physics.elapsed = cyc(tl, 50);  // 物理微风/LED 脉冲同样周期化（update 内部会再 += dt，可忽略）
    const out = physics.update(dt, inputs(tl), physCfg, false);
    // 轻摇尾：在物理结果上叠加一圈 2 次的慢摆
    out.ParamTailSway = Math.max(-1.2, Math.min(1.2, out.ParamTailSway + 0.42 * Math.sin(2 * TAU * tl / L + 0.9)));
    t += dt;
    return out;
  }

  const cropCanvas = document.createElement('canvas');
  const cropCtx = cropCanvas.getContext('2d');

  window.__hagemiRec = {
    frameCount: Math.round(L * cfg.fps),
    // 每个视线方向都从同一初始状态预热，保证除眼睛外的像素（头发物理等）逐帧一致
    start(gx, gy) {
      gaze = { x: gx, y: gy };
      physics = new Live2DPhysicsEngine();
      t = 0;
      const warmSteps = Math.round(cfg.warmupLoops * L * cfg.fps * SUB);
      for (let i = 0; i < warmSteps; i++) step();
      t = 0; // 预热步数正好是整圈，归零只消除浮点累积
      return true;
    },
    // crop = [x, y, w, h]（渲染像素）时只返回该区域；capture=false 时只推进模拟不渲染
    frame(capture, crop) {
      let out;
      for (let s = 0; s < SUB; s++) out = step();
      if (!capture) return null;
      // vnow 停留在最后一个物理子步的时刻，和 out 对应
      renderer.render(out, renderOpts);
      if (!crop) return canvas.toDataURL('image/png');
      cropCanvas.width = crop[2];
      cropCanvas.height = crop[3];
      cropCtx.clearRect(0, 0, crop[2], crop[3]);
      cropCtx.drawImage(canvas, crop[0], crop[1], crop[2], crop[3], 0, 0, crop[2], crop[3]);
      return cropCanvas.toDataURL('image/png');
    },
  };
  return { frameCount: window.__hagemiRec.frameCount };
})()`;

const ws = new WebSocket(await getPageWsUrl(), { maxPayload: 512 * 1024 * 1024 });
ws.on('message', (data) => {
  const msg = JSON.parse(data.toString());
  if (msg.id && pending.has(msg.id)) {
    const { resolve, reject } = pending.get(msg.id);
    pending.delete(msg.id);
    msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
  }
});
await new Promise((r) => ws.once('open', r));

try {
  await send(ws, 'Page.enable');
  await send(ws, 'Runtime.enable');
  // 用 dev server 根目录下的静态文件页面作宿主（相对路径 ./characters/... 才能正确解析）：同源可动态 import 引擎 TS，又不会启动 React 应用
  await send(ws, 'Page.navigate', { url: `${URL_BASE}/manifest.webmanifest` });
  await new Promise((r) => setTimeout(r, 1500));

  const info = await evaluate(
    ws,
    PAGE_SETUP({
      character: 'hagemi',
      canvasW: 864,
      canvasH: 1152,
      zoom: Number(arg('zoom', '0.92')),
      panY: 0,
      loopSeconds: LOOP_SECONDS,
      fps: FPS,
      substeps: 5,
      warmupLoops: WARMUP_LOOPS,
      // 单眨 + 双眨，避开循环接缝
      blinks: [1.55, 4.15, 4.47].map((s) => (s * LOOP_SECONDS) / 6),
    })
  );
  console.log('[rec] setup', info);

  const save = (dir, i, url) => {
    fs.mkdirSync(dir, { recursive: true });
    const b64 = url.slice(url.indexOf(',') + 1);
    fs.writeFileSync(path.join(dir, `f${String(i).padStart(4, '0')}.png`), Buffer.from(b64, 'base64'));
  };

  // 1) 底图：正视，全部帧完整录制
  await evaluate(ws, 'window.__hagemiRec.start(0, 0)');
  for (let i = 0; i < info.frameCount; i++) {
    save(path.join(OUT, 'base'), i, await evaluate(ws, 'window.__hagemiRec.frame(true, null)'));
    if (i % 48 === 0) console.log(`[rec] base frame ${i}/${info.frameCount}`);
  }

  // 2) 眼神：GAZE_X × GAZE_Y 个方向，只录眼部区域，隔帧采样（12fps 足够，24fps 底图复用）
  const gazeMeta = { crop: EYE_CROP, gazeX: GAZE_X, gazeY: GAZE_Y, stride: 2 };
  fs.writeFileSync(path.join(OUT, 'gaze_meta.json'), JSON.stringify(gazeMeta, null, 2));
  for (let iy = 0; iy < GAZE_Y.length; iy++) {
    for (let ix = 0; ix < GAZE_X.length; ix++) {
      const dir = path.join(OUT, `gaze_${ix}_${iy}`);
      await evaluate(ws, `window.__hagemiRec.start(${GAZE_X[ix]}, ${GAZE_Y[iy]})`);
      for (let i = 0; i < info.frameCount; i++) {
        const cap = i % 2 === 0;
        const url = await evaluate(ws, `window.__hagemiRec.frame(${cap}, ${JSON.stringify(EYE_CROP)})`);
        if (cap) save(dir, i / 2, url);
      }
      console.log(`[rec] gaze (${GAZE_X[ix]}, ${GAZE_Y[iy]}) done`);
    }
  }
  console.log('[rec] done ->', OUT);
} finally {
  ws.close();
  chrome.kill();
  setTimeout(() => fs.rmSync(profileDir, { recursive: true, force: true }), 800);
}
