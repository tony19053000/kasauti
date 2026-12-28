'use strict';
/* The first moments of a visit. The black screen is the stone. Gold is rubbed on it, and its streak is the line from which कसौटी hangs.
   At the end a line of chalk grows across the stone, and the stone parts along it.
   The strokes are made by rubStreak and grain in app.js, like every other streak on the page. All times are in seconds.
   Whatever fails, the page appears: by end() here, or by the last line of intro.css. */
(() => {
  const root = document.documentElement;
  const SEEN = 'kasauti-intro';
  const wanted = () => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return false;
    if (location.search || location.hash || history.state) return false;  // not a plain visit to the start
    const [entry] = performance.getEntriesByType('navigation');
    if (entry && entry.type === 'back_forward') return false;
    if (sessionStorage.getItem(SEEN)) return false;
    sessionStorage.setItem(SEEN, '1');
    return true;
  };
  try { if (!wanted()) return; } catch { return; }  // a browser without storage: straight to the page
  root.classList.add('intro');

  /* A press on the intro belongs to the intro. The page lies right below it, so the click of this press is swallowed, also if the
     intro ends by itself while the finger is still down. */
  const swallow = (event) => { event.preventDefault(); event.stopImmediatePropagation(); };
  let pressed = false;
  let over = false;
  const press = () => { pressed = true; };
  const click = (event) => { swallow(event); pressed = false; end(); };
  const end = () => {
    if (over) return;
    over = true;
    root.classList.remove('intro');
    window.removeEventListener('resize', lay);
    for (const kind of ['keydown', 'wheel']) window.removeEventListener(kind, end, true);
    for (const kind of ['pointerdown', 'touchstart']) window.removeEventListener(kind, press, true);
    window.removeEventListener('click', click, true);
    if (!pressed) return;
    window.addEventListener('click', swallow, true);
    setTimeout(() => window.removeEventListener('click', swallow, true), 700);
  };
  for (const kind of ['keydown', 'wheel']) window.addEventListener(kind, end, { capture: true, passive: true });
  for (const kind of ['pointerdown', 'touchstart']) window.addEventListener(kind, press, { capture: true, passive: true });
  window.addEventListener('click', click, true);

  const WORD = 'कसौटी';
  const LINE = 'परख, भरोसे से पहले';
  const FACE = '"Eczar Hindi"';
  /* How the pen writes the letters of this font, below and above the line: [start, duration, x, y, x, y ...], in parts of the letter size. */
  const PEN = [
    [0.52, .16, .395, -.60, .395, .10],
    [0.60, .30, .36, -.42, .22, -.41, .10, -.34, .085, -.25, .15, -.16, .26, -.14, .37, -.23, .50, -.35, .62, -.36, .70, -.25, .66, -.13, .50, .02],
    [0.74, .13, 1.04, -.60, 1.04, -.22],
    [0.82, .14, .78, -.33, 1.22, .06],
    [0.89, .13, .78, -.28, 1.39, -.28],
    [0.95, .14, 1.39, -.60, 1.39, .10],
    [1.02, .14, 1.68, -.60, 1.68, .10],
    [1.07, .16, 1.20, -.72, 1.37, -.80, 1.47, -.76, 1.69, -.55],
    [1.13, .18, 1.27, -.95, 1.42, -1.0, 1.53, -.93, 1.61, -.78, 1.70, -.55],
    [1.17, .12, 2.21, -.60, 2.21, -.27],
    [1.24, .26, 2.31, -.355, 2.08, -.355, 1.92, -.24, 1.97, -.09, 2.13, -.03, 2.25, -.05, 2.39, -.17],
    [1.35, .14, 2.54, -.60, 2.54, .10],
    [1.39, .24, 2.25, -.64, 2.15, -.80, 2.2, -.90, 2.32, -.91, 2.43, -.82, 2.54, -.55],
  ];
  const BROAD = .2;    // the width of its stroke
  const LEAVE = 3.2;   // the page starts to be uncovered
  const OPEN = LEAVE + .5;  // the line has reached both edges, and the stone parts
  const END = OPEN + .95;

  const part = (t, from, long) => Math.min(1, Math.max(0, (t - from) / long));
  const soft = (p) => p < .5 ? 4 * p ** 3 : 1 - (2 - 2 * p) ** 3 / 2;
  const hand = (p) => 1 - (1 - p) ** 2.2 * (1 - p * .4);  // leaves fast, slows down
  const sheet = (w, h) => Object.assign(document.createElement('canvas'), { width: Math.ceil(w), height: Math.ceil(h) });

  /* A straight stroke, drawn from one part of its way to another. Its threads arrive one after another, so the front is ragged. */
  function rub(context, picture, { x, y, long, high, tilt = 0, back = false, threads = 30, uneven = .16 }, before, now) {
    const row = picture.height / threads;
    context.save();
    context.translate(x, y);
    context.rotate(tilt);
    if (back) context.scale(-1, 1);
    for (let i = 0; i < threads; i += 1) {
      const late = (grain(i * 7 / threads, 3, 9) * .6 + grain(i * 1.7, 5, 4) * .4) * uneven;
      const [from, to] = [before, now].map((p) => Math.min(1, Math.max(0, p * (1 + uneven) - late)));
      if (to <= from) continue;
      const start = Math.max(0, from - .002);  // no seam between two frames
      context.drawImage(picture, start * picture.width, i * row, (to - start) * picture.width, row,
        (start - .5) * long, (i / threads - .5) * high, (to - start) * long, high / threads + .5);
    }
    context.restore();
  }

  /* The way of the pen as many small steps along a smooth curve, for the threads of the stroke to follow. */
  function way([start, long, ...at], size, step) {
    const points = [];
    for (let i = 0; i < at.length; i += 2) points.push([at[i] * size, at[i + 1] * size]);
    const steps = [];
    points.slice(1).forEach((to, i) => {
      const [a, b, d] = [points[i - 1] || points[i], points[i], points[i + 2] || to];
      const many = Math.ceil(Math.hypot(to[0] - b[0], to[1] - b[1]) / step);
      for (let k = 0; k < many; k += 1) {
        const u = k / many;
        const [x, y] = [0, 1].map((c) => .5 * (2 * b[c] + (to[c] - a[c]) * u + (2 * a[c] - 5 * b[c] + 4 * to[c] - d[c]) * u * u + (3 * b[c] - a[c] - 3 * to[c] + d[c]) * u ** 3));
        const last = steps[steps.length - 1];
        steps.push([x, y, last ? Math.atan2(y - last[1], x - last[0]) : 0]);
      }
    });
    if (steps[1]) steps[0][2] = steps[1][2];
    return { start, long, steps };
  }

  const load = async (url) => {
    const image = new Image();
    image.src = url;
    await image.decode();
    const copy = sheet(image.width, image.height);
    copy.getContext('2d').drawImage(image, 0, 0);
    return copy;
  };

  let view;      // everything that depends on the size of the window
  let made;      // pictures that do not

  async function prepare() {
    const stone = await Promise.all([...getComputedStyle(document.body).backgroundImage.matchAll(/url\("(.*?)"\)/g)].map(([, url]) => load(url)));
    const dust = sheet(256, 256);
    const context = dust.getContext('2d');
    const image = context.createImageData(256, 256);
    for (let i = 3; i < image.data.length; i += 4) image.data[i] = 255 * Math.min(1, Math.max(0, grain(i / 4 % 256 / 3, (i >> 10) / 1.4, 8) * 2 - .5));
    context.putImageData(image, 0, 0);
    const chalk = sheet(60, 60);
    chalk.getContext('2d').fillStyle = getComputedStyle(root).getPropertyValue('--chalk');
    chalk.getContext('2d').fillRect(0, 0, 60, 60);
    return {
      chalk, dust, stone,
      gold: rubStreak(620, 88, ['gold'], 1, 5),
      line: rubStreak(900, 46, ['gold'], 1, 12),
      parting: rubStreak(190, 9.5, ['pale'], 1, 8),
      crack: rubStreak(1400, 11, ['pale'], 1, 8),
    };
  }

  function lay() {
    const { clientWidth: w, clientHeight: h } = document.getElementById('intro');  // without a scroll bar
    const scale = Math.min(2, window.devicePixelRatio || 1);
    const size = Math.min(.23 * w, 83 + .075 * w, .3 * h);  // of the letters
    const small = Math.max(23, size * .17);
    const top = 1.1 * size + 8;
    const [wide, high] = [Math.min(w, 3.5 * size), top + .64 * size + 2 * small].map(Math.round);
    const stone = document.getElementById('intro-stone');
    const front = document.getElementById('intro-front');
    Object.assign(stone, { width: w * scale, height: h * scale });
    Object.assign(front, { width: wide * scale, height: high * scale });
    front.style.width = wide + 'px';
    front.style.height = high + 'px';
    const [left, up] = [(w - wide) / 2, (h - high) / 2].map(Math.round);
    front.style.transform = `translate(${left}px,${up}px)`;

    // The stone of the page, only darker
    const context = stone.getContext('2d');
    context.scale(scale, scale);
    context.fillStyle = getComputedStyle(document.body).backgroundColor;
    context.fillRect(0, 0, w, h);
    for (const picture of made.stone) for (let y = 0; y < h; y += picture.height) for (let x = 0; x < w; x += picture.width) context.drawImage(picture, x, y);
    context.fillStyle = '#0000007a';
    context.fillRect(0, 0, w, h);

    // The letters as a mask for the gold, with a few grains beyond their edge
    const layer = () => { const c = sheet(front.width, front.height).getContext('2d'); c.scale(scale, scale); return c; };
    const text = (c, words, height, y, colour) => {
      c.font = '600 ' + height + 'px ' + FACE;
      c.textAlign = 'center';
      c.fillStyle = colour;
      c.fillText(words, wide / 2, y);
      return c;
    };
    const mask = text(layer(), WORD, size, top, '#000');
    const grains = mask.createPattern(made.dust, 'repeat');
    grains.setTransform(new DOMMatrix().scale(.35));
    mask.strokeStyle = grains;
    mask.lineWidth = size * .014;
    mask.strokeText(WORD, wide / 2, top);
    const start = wide / 2 - mask.measureText(WORD).width / 2;
    const line = text(layer(), LINE, small, top + .56 * size + small, '#000');

    const long = line.measureText(LINE).width + small;

    view = {
      w, h, scale, size, small, top, wide, high, left, up, start, stone, front, mask, line, long,
      ink: layer(), shown: layer(), drawn: 0, open: false,
      pen: PEN.map((stroke) => way(stroke, size, 1.2 / scale)),
    };
  }

  function draw(t) {
    const { w, h, size, small, top, wide, high, start, stone, front, ink, shown } = view;
    const all = (context, picture) => context.drawImage(picture.canvas || picture, 0, 0, wide, high);
    stone.style.opacity = part(t, 0, .5) ** 2;
    const page = front.getContext('2d');
    page.setTransform(view.scale, 0, 0, view.scale, 0, 0);

    if (!view.open) {
      page.clearRect(0, 0, wide, high);
      const y = top - .59 * size;
      // The gold: the letters, inside their mask
      ink.save();
      ink.translate(start, top);
      const broad = BROAD * size / .62;
      view.pen.forEach(({ start: from, long, steps }, number) => {
        const [first, last] = [view.drawn, t].map((time) => Math.round(soft(part(time, from, long)) * steps.length));
        for (let i = first; i < last; i += 1) {
          const [x, at, angle] = steps[i];
          ink.save();
          ink.translate(x, at);
          ink.rotate(angle);
          const there = made.gold.width * .7;  // to and fro along the picture, without its worn ends
          const along = made.gold.width * .15 + Math.abs((i * 1.2 + number * 211) % (2 * there) - there);
          ink.drawImage(made.gold, along, 0, 3, made.gold.height, -1, -broad / 2, 3 / view.scale, broad);
          ink.restore();
        }
      });
      ink.restore();
      shown.globalCompositeOperation = 'copy';
      all(shown, ink);
      shown.globalCompositeOperation = 'destination-in';
      all(shown, view.mask);
      all(page, shown);
      rub(page, made.line, { x: wide / 2, y, long: 3.2 * size, high: .165 * size }, 0, hand(part(t, .3, .38)));
      // Light runs over the gold, once
      const light = part(t, 1.75, .7);
      if (light > 0 && light < 1) {
        const x = (light * 1.5 - .25) * wide;
        const shine = page.createLinearGradient(x - .4 * size, 0, x + .4 * size, .3 * size);
        shine.addColorStop(0, '#fff6d000');
        shine.addColorStop(.5, '#fff6d0a0');
        shine.addColorStop(1, '#fff6d000');
        page.globalCompositeOperation = 'source-atop';
        page.fillStyle = shine;
        page.fillRect(0, 0, wide, high);
        page.globalCompositeOperation = 'source-over';
      }
      // A thin line of chalk between the word and the words below
      rub(page, made.parting, { x: wide / 2, y: top + .36 * size, long: size, high: .05 * size, threads: 4 }, 0, hand(part(t, 1.35, .32)));
      // The words below, uncovered thread by thread
      shown.globalCompositeOperation = 'source-over';
      shown.clearRect(0, 0, wide, high);
      rub(shown, made.chalk, { x: wide / 2, y: top + .56 * size + .7 * small, long: view.long, high: 2 * small }, 0, soft(part(t, 1.47, .53)));
      shown.globalCompositeOperation = 'destination-in';
      all(shown, view.line);
      all(page, shown);
    }

    if (t >= LEAVE) {
      const context = stone.getContext('2d');
      const cut = Math.round(view.up + top + .36 * size);  // the height of the chalk line
      if (!view.open) {
        context.drawImage(front, view.left, view.up, wide, high);
        page.clearRect(0, 0, wide, high);
        document.getElementById('intro').classList.add('open');
        view.open = true;
      }
      if (!view.still) {
        // The chalk line grows to both edges
        const reach = size / 2 + (w / 2 + 20 - size / 2) * soft(part(t, LEAVE, OPEN - LEAVE));
        context.save();
        context.beginPath();
        context.rect(w / 2 - reach, 0, 2 * reach, h);
        context.clip();
        context.drawImage(made.crack, -.02 * w, cut - .026 * size, 1.04 * w, .052 * size);
        context.restore();
        if (t >= OPEN) {
          view.still = sheet(stone.width, stone.height);
          view.still.getContext('2d').drawImage(stone, 0, 0);
        }
      }
      if (view.still) {
        // The stone parts along the line, slowly at first, as something heavy does. The page lies behind it.
        const p = part(t, OPEN, END - OPEN);
        const far = p < .5 ? 8 * p ** 4 : 1 - (2 - 2 * p) ** 4 / 2;
        const [above, below] = [far * (cut + 30), far * (h - cut + 30)];
        const k = view.scale;
        context.clearRect(0, 0, w, h);
        for (const [from, long, y, side] of [[0, cut, -above, 1], [cut, h - cut, cut + below, -1]]) {
          const edge = side > 0 ? y + long : y;
          const shade = context.createLinearGradient(0, edge, 0, edge + side * 26);
          shade.addColorStop(0, '#000000a0');
          shade.addColorStop(1, '#00000000');
          context.fillStyle = shade;
          context.fillRect(0, Math.min(edge, edge + side * 26), w, 26);
          context.drawImage(view.still, 0, from * k, stone.width, long * k, 0, y, w, long);
        }
      }
    }
    view.drawn = t;
  }

  async function play() {
    const font = await Promise.race([document.fonts.load('600 100px ' + FACE, WORD), new Promise((done) => setTimeout(done, 600))]);
    if (!font || !font.length) return end();
    made = await prepare();
    if (over) return;
    lay();
    window.addEventListener('resize', lay);
    let t = 0;
    let last = null;
    const frame = (now) => {
      if (over) return;
      if (last !== null) t += Math.min(.05, (now - last) / 1000);  // a busy moment makes the movement wait, not jump
      last = now;
      if (t >= END) return end();
      try { draw(t); } catch { return end(); }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }
  setTimeout(() => { if (!view) end(); }, 1500);  // a slow connection: the page matters more
  setTimeout(end, 8000);
  document.addEventListener('DOMContentLoaded', () => play().catch(end));
})();
