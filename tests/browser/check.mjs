/* Drives the real page in headless Chrome. No packages are needed (Node 22 or newer).
   Usage: node check.mjs <page address> <work folder> <document image> <part>
   Every part is independent, so several can run at the same time. The parts are at the end of this file.
   Run by test_browser.py, which starts its own server. Prints one line for each check. */
import { spawn } from 'node:child_process';
import { copyFileSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { crc32, deflateSync } from 'node:zlib';

const [address, work, image, part] = process.argv.slice(2);
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function until(test, what, tries = 100) {
  for (let i = 0; i < tries; i += 1) {
    try { const value = await test(); if (value) return value; } catch { /* the page may be loading */ }
    await wait(100);
  }
  throw new Error('Timed out waiting for ' + what);
}

/* ---------- Chrome ---------- */
const chrome = spawn('google-chrome', ['--headless=new', '--remote-debugging-port=0', '--no-first-run', '--no-sandbox',
  '--hide-scrollbars', '--user-data-dir=' + join(work, 'profile'), 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
process.on('exit', () => chrome.kill());
const port = await new Promise((resolve, reject) => {
  let words = '';
  chrome.stderr.on('data', (data) => { words += data; const found = /ws:\/\/[^:]+:(\d+)/.exec(words); if (found) resolve(found[1]); });
  chrome.on('exit', () => reject(new Error('Chrome did not start: ' + words)));
});
const tab = await until(async () => (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(({ type }) => type === 'page'), 'a tab');
const socket = new WebSocket(tab.webSocketDebuggerUrl);
await new Promise((resolve) => { socket.onopen = resolve; });
let calls = 0;
let leaveQuestions = 0;
let posts = [];
const waiting = {};
const errors = [];
socket.onmessage = ({ data }) => {
  const message = JSON.parse(data);
  if (message.id) { waiting[message.id](message); delete waiting[message.id]; return; }
  if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.exception?.description);
  if (message.method === 'Page.javascriptDialogOpening') { leaveQuestions += 1; send('Page.handleJavaScriptDialog', { accept: true }); }
  if (message.method === 'Network.requestWillBeSent' && message.params.request.method === 'POST') posts.push(message.params.request.url);
};
const send = (method, params = {}) => new Promise((resolve) => { calls += 1; waiting[calls] = resolve; socket.send(JSON.stringify({ id: calls, method, params })); });
async function run(code) {
  const { result } = await send('Runtime.evaluate', { expression: code, awaitPromise: true, returnByValue: true, userGesture: true });
  if (result.exceptionDetails) throw new Error(code + '\n' + result.exceptionDetails.exception.description);
  return result.result.value;
}
for (const domain of ['Page', 'Runtime', 'Network', 'DOM']) await send(domain + '.enable');
await send('Emulation.setFocusEmulationEnabled', { enabled: true });
// The intro would take the first presses of the other tests. Its own test takes this away again.
const { result: { identifier: noIntro } } = await send('Page.addScriptToEvaluateOnNewDocument', { source: "try { sessionStorage.setItem('kasauti-intro', '1') } catch {}" });

/* ---------- using the page ---------- */
const size = (width, height) => send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
const words = (selector) => run(`document.querySelector(${JSON.stringify(selector)})?.innerText || ''`);
const click = (selector) => run(`document.querySelector(${JSON.stringify(selector)}).click()`);
const settled = () => until(() => run(`!state.controller && document.querySelector('#view-start').hidden`), 'a result');
/* Headless Chrome sometimes never starts a navigation. Then it is stopped and asked once more. */
async function go(url) {
  if (await Promise.race([send('Page.navigate', { url }), wait(10000)])) return;
  console.log('note: the browser did not load the page at once, so it was asked again');
  await send('Page.stopLoading');
  await send('Page.navigate', { url });
}
async function open() {
  await go(address);
  await until(() => run(`document.readyState === 'complete' && document.querySelectorAll('.sample').length >= 5 && document.querySelectorAll('.sample-set').length === 2`), 'the start screen');
}
/* 1 to 5 are the app's own samples. A name is one of the two pages of the final test, which only the recorded app offers. */
const SAMPLES = ['certificate_problem', 'certificate_correct', 'marks_clear', 'marks_blurred', 'letter_problem'];
const pick = (which) => `[...document.querySelectorAll('.sample')].find((one) => one.querySelector('img').getAttribute('src').includes('/${SAMPLES[which - 1] || which}/'))`;
async function sample(which) { await run(`${pick(which)}.click()`); await settled(); }
async function choose(selector, path) {
  const { result: { root } } = await send('DOM.getDocument');
  const { result: { nodeId } } = await send('DOM.querySelector', { nodeId: root.nodeId, selector });
  await send('DOM.setFileInputFiles', { nodeId, files: [path] });
  await wait(200);
}
async function fill(selector, value, submit) {
  await run(`(() => { document.querySelector(${JSON.stringify(selector)}).value = ${JSON.stringify(value)}; document.querySelector(${JSON.stringify(submit)}).click(); })()`);
}
async function step(by) {
  const { result } = await send('Page.getNavigationHistory');
  await send('Page.navigateToHistoryEntry', { entryId: result.entries[result.currentIndex + by].id });
  await wait(500);
}
/* What the checks of one finding said, by its label. "confirms" is a check that confirms the value. */
const verdicts = (label) => run(`state.result.findings.find((f) => f.label === ${JSON.stringify(label)}).steps.filter((step) => ['agrees', 'disagrees', 'cannot_tell'].includes(step.result)).map((step) => (step.confirms === true ? 'confirms' : step.result)).join(' ')`);
const flat = async (selector) => (await words(selector)).replace(/\s+/g, ' ');
/* Whose answers these are: the line under the document. */
const source = () => words('#paper-result .source');
/* The words of the open value, with what screen readers get and what is folded away. */
const opened = (inner = '') => run(`[...document.querySelectorAll('#' + rowOf(findingByKey(state.selected)).key + ' ${inner}')].map((node) => node.textContent).join(' | ')`);
const showValue = (label) => run(`goTo(state.findings.find((finding) => finding.label === ${JSON.stringify(label)}).key)`);
const openChat = () => run(`document.querySelector('#chat').hidden && document.querySelector('#ask-open').click()`);
async function ask(question) {
  await openChat();
  await fill('#ask-question', question, '#ask-send');
  await until(() => run(`!state.controller && !document.querySelector('#talk .waiting')`), 'the answer');
}
/* Gold and "Confirmed" only for what the server accepted, and for all of that. Returns what is wrong. */
const wrongGold = () => run(`state.findings.map((finding, index) => {
  const [accepted, row] = [finding.status === 'accept', document.getElementById(rowOf(finding).key)];
  const said = Boolean(row.querySelector('.status.confirmed')) && row.closest('.table').id === 'table-confirmed';
  const ticks = document.querySelectorAll('.tick.confirmed[data-key="' + finding.key + '"]').length;
  return said === accepted && (accepted ? ticks === boxesOf(finding).length : ticks === 0) ? null : finding.label;
}).filter(Boolean).join()`);
const visible = (view) => run(`!document.querySelector('#view-${view}').hidden`);

let failed = 0;
async function check(name, test) {
  let problem;
  try { const result = await test(); if (result !== true) problem = JSON.stringify(result); } catch (error) { problem = error.message; }
  if (problem) failed += 1;
  console.log((problem ? 'FAIL ' : 'ok   ') + name + (problem ? ': ' + problem : ''));
}
const same = (value, wanted) => value === wanted || { got: value, wanted };
const has = (value, ...parts) => parts.every((part) => (part instanceof RegExp ? part.test(value) : value.includes(part))) || { got: value, wanted: parts.map(String) };

const matching = join(work, 'matching.csv');
writeFileSync(matching, 'roll_number,name,marks\n9,Ravi Kulkarni,40\n14,Asha Verma,72\n');
const large = join(work, 'large.csv');
writeFileSync(large, 'roll_number,name,marks\n' + 'x'.repeat(2 * 1024 * 1024));

/* ---------- several documents together ---------- */
const documents = join(image, '..', '..', 'bundle', 'samples');
const shownSet = () => until(() => run(`!state.controller && !document.querySelector('#view-set').hidden`), 'the comparison', 600);
async function set(number) { await run(`document.querySelectorAll('.sample-set')[${number - 1}].click()`); await shownSet(); }
async function chooseAll(files) {
  const { result: { root } } = await send('DOM.getDocument');
  const { result: { nodeId } } = await send('DOM.querySelector', { nodeId: root.nodeId, selector: '#file' });
  await send('DOM.setFileInputFiles', { nodeId, files });
  await wait(200);
}
/* One detail that is shown large: [[short name, value, "odd" or ""], ...], the question or "Please check", and the sentence. */
const detail = (label) => run(`(() => { const block = [...document.querySelectorAll('.detail')].find((one) => one.querySelector('h2').textContent === ${JSON.stringify(label)});
  return JSON.stringify([[...block.querySelectorAll('.detail-papers li')].map((one) => [one.querySelector('.paper-title').textContent, one.querySelector('.paper-value').textContent, one.className]), (block.querySelector('.detail-ask') || { textContent: 'asks nothing' }).textContent, block.querySelector('.detail-sentence').textContent]); })()`);
/* The headline, the counts, the blocks and the lists are those of the server, and no value is hidden. Gives what is wrong. */
const wrongCounts = () => run(`(() => {
  const { reply, across, unjudged } = sets.current;
  const server = (outcome) => reply.across.filter((item) => item.outcome === outcome).length;
  const shown = (selector) => document.querySelectorAll(selector).length;
  const wrong = [];
  if (across.length !== reply.across.length + unjudged.length || shown('.detail, .detail-row') !== across.length) wrong.push('rows');
  if (shown('.detail.differs') !== server('differs')) wrong.push('differs');
  if (shown('.agrees-list .detail-row') !== server('agrees')) wrong.push('agrees');
  if (shown('.single-list .detail-row') !== server('single')) wrong.push('single');
  if (shown('.detail.check') - unjudged.filter(({ outcome }) => outcome === 'check').length + shown('.twice-list .detail-row') !== server('check')) wrong.push('check');
  const said = document.querySelector('#set-counts').innerText.replace(/\\s+/g, ' ');
  if (server('agrees') && !said.includes(server('agrees') + ' detail')) wrong.push('count of agrees');
  const n = shown('.detail.differs, .detail.unjudged');
  if (n && !document.querySelector('.strangers') && !document.querySelector('#set-title').innerText.startsWith(n + ' detail')) wrong.push('headline');
  const page = document.querySelector('#view-set').textContent;
  for (const { label, values } of across) if (!page.includes(label) || !values.every(({ value }) => page.includes(short(value)))) wrong.push(label);
  return wrong.join();
})()`);
/* A plain grey picture, which no reader has an answer for. */
function greyPicture(size) {
  const chunk = (name, data) => {
    const body = Buffer.concat([Buffer.from(name), data]);
    const [length, sum] = [Buffer.alloc(4), Buffer.alloc(4)];
    length.writeUInt32BE(data.length);
    sum.writeUInt32BE(crc32(body));
    return Buffer.concat([length, body, sum]);
  };
  const head = Buffer.alloc(13);
  head.writeUInt32BE(size, 0);
  head.writeUInt32BE(size, 4);
  head[8] = 8;  // 8 bits, one channel
  const row = Buffer.concat([Buffer.from([0]), Buffer.alloc(size, 180)]);
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', head), chunk('IDAT', deflateSync(Buffer.concat(Array(size).fill(row)))), chunk('IEND', Buffer.alloc(0))]);
}
/* Changes the next replies about several documents, to show what the samples do not have. */
const changeReply = (change) => run(`(() => { const real = window.fetch; window.fetch = async (path, options) => {
  const reply = await real(path, options);
  if (path !== '/api/bundle') return reply;
  const data = await reply.json(); (${change})(data);
  return new Response(JSON.stringify(data), { status: 200 });
}; })()`);


/* ---------- one document in windows of every size ---------- */
async function sizeChecks(width, height) {
  await size(width, height);
  await check(`${width}x${height}: the verdict is on the screen, nothing overflows and no word is cut off`, async () => {
    for (const number of ['test_two_misreads', 'test_wrong_total', 1, 2, 3, 4, 5]) {
      await open();
      await sample(number);
      const seen = await run(`(() => {
        const title = document.querySelector('#result-title').getBoundingClientRect();
        const covered = document.elementFromPoint(title.left + 5, title.top + title.height / 2);
        const cut = [...document.querySelectorAll('#stone :is(.status, .piece-label, .piece-value, .button, .page-link, h2)')].filter((node) => node.checkVisibility() && (node.scrollWidth > node.clientWidth + 1 || node.getBoundingClientRect().right > innerWidth)).map((node) => node.innerText);
        return { inside: title.top >= 0 && title.bottom <= innerHeight, title: covered && covered.id, wide: document.documentElement.scrollWidth - innerWidth, cut };
      })()`);
      if (!seen.inside || seen.title !== 'result-title' || seen.wide > 0 || seen.cut.length) return { number, ...seen };
    }
    return true;
  });
  if (width >= 1200) await check(`${width}x${height}: a problem and the buttons to decide it are on the first screen`, async () => {
    for (const number of ['test_two_misreads', 'test_wrong_total', 1, 3, 5]) {
      await open();
      await sample(number);
      const low = await run(`Math.max(...[...document.querySelectorAll('.choices .button')].map((button) => button.getBoundingClientRect().bottom)) - innerHeight`);
      if (low > 0 || await run('scrollY') !== 0) return { number, low };
    }
    return true;
  });
  await check(`${width}x${height}: proof is in view at every zoom, and starts in view when it cannot fit`, async () => {
    let marked = 0;
    for (const number of [3, 5]) {
      await open();
      await sample(number);
      for (const key of await run(`state.findings.filter((finding) => boxesOf(finding).length).map((finding) => finding.key)`)) {
        marked += 1;
        for (const zoom of [1, 2, 4]) {
          const cut = await run(`(() => {
            select(${JSON.stringify(key)}); setZoom(${zoom});
            const view = document.querySelector('#viewport').getBoundingClientRect();
            const ring = ringNow().getBoundingClientRect();
            const fits = ring.width <= view.width - 48 && ring.height <= view.height - 48;
            const start = ring.left >= view.left - 1 && ring.top >= view.top - 1;
            return !start || (fits && (ring.right > view.right + 1 || ring.bottom > view.bottom + 1));
          })()`);
          if (cut) return { number, key, zoom };
        }
      }
    }
    return marked >= 14 || { marked };  // details whose position is not known have no place to show
  });
  await check(`${width}x${height}: keyboard focus is never hidden, and the line about the answers stays`, async () => {
    await open();
    await sample(3);
    await until(() => run(`!document.querySelector('.arriving')`), 'the page to arrive');
    for (const back of [false, true]) {
      for (let i = 0; i < 45; i += 1) {
        const keys = { key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9, modifiers: back ? 8 : 0 };
        await send('Input.dispatchKeyEvent', { type: 'keyDown', ...keys });
        await send('Input.dispatchKeyEvent', { type: 'keyUp', ...keys });
        const hidden = await run(`(() => {
          const node = document.activeElement;
          if (!node || node === document.body || node.classList.contains('skip')) return null;
          const area = (document.querySelector('label[for="' + node.id + '"].button') || node).getBoundingClientRect();
          const x = Math.min(innerWidth - 1, area.left + area.width / 2);
          // Not right at the edge: tall letters of the next line reach a little into this one.
          for (const y of [area.top + 7, Math.min(area.bottom, innerHeight) - 7]) {
            const top = document.elementFromPoint(x, y);
            if (!top || !(node.contains(top) || top.contains(node) || (node.closest('#viewport') && top.closest('#viewport')))) return (node.id || node.className) + ' ' + node.innerText.slice(0, 40) + ' under ' + (top && (top.id || top.className));
          }
          return null;
        })()`);
        if (hidden) return { i, back, hidden };
      }
    }
    return run(`document.querySelector('#paper-result .source').checkVisibility()`);
  });
}


/* ---------- the parts ---------- */
const parts = {
  /* Choosing, sending and going back */
  async start() {
    await size(1440, 900);
    await open();
    await check('a sample ignores what is in the form, and names its own typed file', async () => {
      await choose('#file', matching);
      await sample(3);
      return has(await words('#stone'), 'The paper and the typed file are different.', 'compared with 3_marks_records.csv', 'The paper says 72, but the typed file says 28.');
    });
    await check('the form is empty after an investigation', async () => {
      await click('#start-over');
      await until(() => visible('start'), 'the start screen');
      return same(await run(`document.querySelector('#records-box').hidden && !state.records`), true);
    });
    await check('an own typed file is used and named, and is not used again', async () => {
      await choose('#file', image);
      await choose('#file', matching);
      await click('#form [type=submit]');
      await settled();
      const first = has(await words('#stone'), 'No problem found.', 'compared with matching.csv');
      await step(-1);
      await choose('#file', image);
      await click('#form [type=submit]');
      await settled();
      return first === true ? same([await words('#result-doc'), await run('state.result.records_name')].join(), '3_marks_clear.png,') : first;
    });
    await check('a clean result says what was checked and promises nothing', async () => {
      const all = await words('#stone');
      if (/correct|everything|all right|valid/i.test(all)) return { all };
      await showValue('Section A, Marks given');
      return has(await opened(), 'Accept', '21 + 24 + 27 = 72', 'How this was checked');
    });
    await open();
    await sample(3);
    await check('a question the document does not answer is not blamed on the photo, stays text, and costs nothing', async () => {
      await ask('<img src=x onerror=window.BAD=1> capital of France?');
      const all = await words('#talk');
      if (/photo/.test(all) || await run(`Boolean(window.BAD) || document.querySelectorAll('#talk img').length > 0`)) return { all };
      const told = has(all, 'Kasauti', 'No clear answer was found.', '<img src=x');
      if (told !== true) return told;
      if (await run(`Boolean(document.querySelector('#talk .value'))`)) return 'an answer was invented';
      await click('#chat-close');
      return has(await words('#findings'), 'The paper says 72, but the typed file says 28.');
    });
    await check('Back returns to the start, and Forward shows the result again', async () => {
      await open();
      await sample(3);
      await click('section.check .choices button');
      await step(-1);
      if (!await visible('start')) return 'Back did not show the start screen';
      await step(1);
      return await visible('result') ? has(await words('section.check'), 'The mistake is in the typed file.', 'Change 28 to 72 in your typed file.') : 'Forward did not show the result';
    });
    await check('refreshing asks first when a result would be lost', async () => {
      const before = leaveQuestions;
      await send('Page.reload');
      await until(() => run(`!state.lastRequest && document.readyState === 'complete' && document.querySelectorAll('.sample').length >= 5`), 'the new page');  // not the old one
      return same(leaveQuestions - before, 1);
    });
    await check('a photo that lies on its side is shown and measured the same way up', async () => {
      await open();
      return run(`(async () => {
        const data = await (await fetch('/api/samples/marks_clear/image')).blob();
        const side = document.createElement('canvas');
        side.width = 400; side.height = 1000;  // the upright picture is 1000 wide and 400 high
        const pen = side.getContext('2d');
        pen.fillStyle = 'white';
        pen.fillRect(0, 0, 400, 1000);
        pen.drawImage(await createImageBitmap(data), 0, 0, 400, 1000);
        const jpeg = new Uint8Array(await (await new Promise((done) => side.toBlob(done, 'image/jpeg'))).arrayBuffer());
        const note = [255, 225, 0, 34, 69, 120, 105, 102, 0, 0, 77, 77, 0, 42, 0, 0, 0, 8, 0, 1, 1, 18, 0, 3, 0, 0, 0, 1, 0, 6, 0, 0, 0, 0, 0, 0];
        const photo = new File([jpeg.slice(0, 2), new Uint8Array(note), jpeg.slice(2)], 'photo.jpg', { type: 'image/jpeg' });
        const shown = new Image();
        shown.src = URL.createObjectURL(photo);
        await shown.decode();
        const form = new FormData();
        form.append('file', photo);
        const { document: found } = await (await fetch('/api/investigate', { method: 'POST', body: form })).json();
        const sizes = [shown.naturalWidth, shown.naturalHeight, found.width, found.height].join();
        return sizes === '1000,400,1000,400' || { sizes };
      })()`);
    });
    await check('using the zoom buttons does not move the page, and the document stays beside the lists', async () => {
      await size(1440, 900);
      await open();
      await sample(3);
      await run('scrollTo(0, 260)');
      for (const button of ['#zoom-in', '#zoom-in', '#zoom-out']) await click(button);
      return same(await run(`[Math.round(scrollY), document.querySelector('#paper-result').getBoundingClientRect().top >= 0, state.zoom].join()`), '260,true,1.5');
    });
  },
  /* What the five samples say with Patram’s real answers */
  async answers() {
    await size(1440, 900);
    const everything = `document.querySelector('#view-result').textContent + [...document.querySelectorAll('[aria-label]')].map((node) => node.getAttribute('aria-label')).join(' ')`;
    await check('the single samples show Patram’s real answers, and say so', async () => {
      await open();
      const start = same(await run(`document.querySelector('#sample-notice').hidden`), true);  // no answers yet, so no line about them
      if (start !== true) return start;
      for (const number of [1, 2, 3, 4, 5]) {
        await open();
        await sample(number);
        const all = await run(everything);
        const bad = /[Pp]repared|[Ss]ample answer|Sample mode|\.\.(?!\.)|undefined|null|NaN/.exec(all);
        if (bad || await source() !== 'Read by Patram on December 23, 2026' || !(await run('reportJson()')).includes('recorded on a GPU on December 23, 2026')) return { number, bad: bad && all.slice(Math.max(0, bad.index - 40), bad.index + 40) };
        const wrong = await wrongGold();
        if (wrong) return { number, wrong: 'gold is not exactly where the server accepted the value: ' + wrong };
      }
      return true;
    });
    await check('the headline, the counts and the lists are those of the server, and every value can be reached', async () => {
      for (const number of ['test_two_misreads', 'test_wrong_total', 1, 2, 3, 4, 5]) {
        await open();
        await sample(number);
        const seen = await run(`(async () => {
          const form = new FormData();
          form.append('sample_id', state.lastRequest.sampleId);
          const { findings } = await (await fetch('/api/investigate', { method: 'POST', body: form })).json();
          const misread = ({ outcome, suggestion, conflict }) => outcome === 'problem' && suggestion && suggestion.target !== 'Typed file' && !conflict;
          const misreadCauses = new Set(findings.filter(misread).map(({ cause }) => cause));
          const isMisread = (finding) => misread(finding) || (finding.outcome === 'problem' && misreadCauses.has(finding.cause));
          const causes = (list) => new Set(list.map(({ cause }, index) => cause || index)).size;
          const problems = findings.filter((finding) => finding.outcome === 'problem' && !isMisread(finding));
          const accepted = findings.filter(({ status }) => status === 'accept').length;
          const n = { problems: causes(problems), misreads: causes(findings.filter(isMisread)), accepted, check: findings.length - accepted - problems.length };
          const [only] = problems;
          // One problem alone is named. Its words are checked one by one in the part "problems".
          const title = n.problems === 1 && !n.misreads ? { 'Date of birth': 'The dates do not fit.', 'Total, Marks given': 'The paper and the typed file are different.' }[only.label] || 'The total does not add up.' : [n.problems ? n.problems + (n.problems > 1 ? ' problems' : ' problem') : '', n.misreads ? n.misreads + ' misreading' : ''].filter(Boolean).join(' and ') || 'No problem';
          const end = title.endsWith('.') ? '' : ' found.';
          const counts = [n.accepted ? n.accepted + ' confirmed' : '', n.check ? n.check + ' to check' : ''].filter(Boolean).join(' • ');
          const lost = state.findings.filter((finding) => {
            goTo(finding.key);
            const row = document.getElementById(rowOf(finding).key);
            return !row.classList.contains('open') || !row.checkVisibility() || !row.textContent.includes(finding.answer || 'No answer');
          }).map(({ label }) => label);
          return { wanted: title + end + ' | ' + counts, got: document.querySelector('#result-title').innerText + ' | ' + document.querySelector('#counts').innerText.replace(/\\s+/g, ' '),
            rows: document.querySelectorAll('#table-confirmed .finding').length === accepted && document.querySelectorAll('#table-check .finding').length === n.check && document.querySelectorAll('.finding.problem').length === n.problems, lost };
        })()`);
        if (seen.wanted !== seen.got || !seen.rows || seen.lost.length) return { number, ...seen };
      }
      return true;
    });
    await check('every value says Accept, Review or Abstain, as the engine decided, beside the friendly words', async () => {
      await open();
      await sample(4);
      const seen = await run(`state.findings.map((f) => [f.status, document.querySelector('#' + f.key + ' .finding-head > .visually-hidden:last-child').textContent.split(', ')[1], document.querySelector('#' + f.key + ' .finding-head').textContent.includes(statusWords(f)) && statusWords(f)].join())`);
      if (!seen.includes('accept,Accept,Passed') || !seen.includes('review,Review,Not independently checked') || seen.some((one) => { const [status, word] = one.split(','); return status !== word.toLowerCase(); })) return seen;
      return has(await run('reportCsv()'), '"Status","Outcome"', '"Accept","Passed"', '"Review","Not independently checked"');
    });
    await check('a document that Patram never read does not claim his answers, also after Back and Forward', async () => {
      const grey = join(work, 'never_read.png');
      writeFileSync(grey, greyPicture(200));
      await open();
      await choose('#file', grey);
      await run(`document.querySelector('#form').requestSubmit()`);
      await settled();
      const read = async () => {
        const all = await run(`document.querySelector('#paper-result .source').textContent + '. ' + reportCsv() + reportJson()`);
        const bad = /real answers|Read by Patram|Only the sample documents/.exec(all + await run(`document.querySelector('#view-result').textContent`));
        return bad ? { bad: bad[0] } : await source() !== 'Patram has not read this document' ? { source: await source() } : has(all, 'Patram has not read this document.', '"Abstain","No clear answer"', 'Not read by Patram', 'no saved answers for this document');
      };
      const first = await read();
      if (first !== true) return first;
      await step(-1);
      await step(1);
      const again = await read();
      if (again !== true) return again;
      await sample(1);
      return has(await source(), 'Read by Patram on December 23, 2026');
    });
    await check('an upload that fails shows no line about whose answers these are', async () => {
      const { result: { identifier } } = await send('Page.addScriptToEvaluateOnNewDocument', { source: `{ const real = window.fetch; window.fetch = (path, options) => path === '/api/investigate' ? Promise.resolve(new Response('{"error":{"code":"broken","message":"It broke."}}', { status: 500 })) : real(path, options); }` });
      await open();
      await choose('#file', image);
      await run(`document.querySelector('#form').requestSubmit()`);
      await until(() => run(`document.querySelector('#working-title').innerText === 'The check did not finish'`), 'the failure');
      const hidden = await run(`document.querySelector('#sample-notice').hidden && ![...document.querySelectorAll('.source')].some((line) => line.checkVisibility())`);
      await run(`[...document.querySelectorAll('#working-actions button')].find((one) => one.innerText === 'Go back').click()`);
      await wait(500);
      const back = await run(`document.querySelector('#sample-notice').hidden && !document.querySelector('#view-start').hidden`);
      await send('Page.removeScriptToEvaluateOnNewDocument', { identifier });
      return same([hidden, back].join(), 'true,true');
    });
    await check('a document that could not be read says so once, with one step on: the samples', async () => {
      const grey = join(work, 'never_read_2.png');
      writeFileSync(grey, greyPicture(200));
      await open();
      await choose('#file', grey);
      await run(`document.querySelector('#form').requestSubmit()`);
      await settled();
      const said = has(await words('#view-result'), 'This document could not be read.', 'Kasauti does not guess', 'Patram has not read this document', 'How this was checked');
      if (said !== true) return said;
      if (await run(`document.querySelectorAll('.table').length > 0 || document.querySelector('#counts').checkVisibility()`)) return 'there is an empty table';
      await click('#result-action');
      await until(() => run(`!document.querySelector('#view-start').hidden && document.querySelector('#samples').checkVisibility()`), 'the samples');
      return same(await run('document.activeElement.id'), 'samples-title');
    });
    await check('a failure says what happened, that nothing was checked, and offers the one step that helps', async () => {
      const seen = [];
      for (const [status, code, message] of [[502, 'reader_failed', 'Patram could not be reached.'], [400, 'bad_records', 'The typed file has no roll numbers.'], [413, 'too_large', 'This image is larger than 15 MB.'], [415, 'bad_image', 'This is not an image.'], [502, 'reader_failed', "Patram's reply could not be understood. Please try again."], [0, '', '']]) {
        await open();
        await run(`(() => { const real = window.fetch; window.fetch = (path, options) => path !== '/api/investigate' ? real(path, options) : ${status} ? Promise.resolve(new Response(JSON.stringify({ error: { code: '${code}', message: ${JSON.stringify(message)} } }), { status: ${status} })) : Promise.reject(new TypeError('offline')); })()`);
        await choose('#file', image);
        await run(`document.querySelector('#form').requestSubmit()`);
        await until(() => run(`document.querySelector('#working-actions .main') && !state.controller`), 'the failure');
        const all = await words('.working');
        const told = has(all, message.includes('understood') ? 'It may be blank, or a picture without text.' : message || 'Check your connection', 'Nothing has been checked.');
        if (told !== true) return told;
        seen.push([await words('#working-title'), await run(`[...document.querySelectorAll('#working-actions .main')].map((one) => one.innerText).join()`)].join(': '));
        await run(`[...document.querySelectorAll('#working-actions button')].pop().click()`);
        await until(() => visible('start'), 'the start screen');
      }
      return same(seen.join(' | '), 'The check did not finish: Try again | The typed file cannot be used: Choose the files again | This file is too large: Choose another file | This document cannot be checked: Choose another file | Patram could not read this page: Choose another file | Kasauti cannot be reached: Try again');
    });
    await check('a page of the final test: the misread mark is caught, the misread roll number is not hidden, and the day is said', async () => {
      await open();
      const first = same(await run(`[...document.querySelectorAll('.sample img')].slice(0, 2).map((one) => one.getAttribute('src').split('/')[3]).join()`), 'test_two_misreads,test_wrong_total');
      if (first !== true) return first;
      await sample('test_two_misreads');
      const seen = await run(`JSON.stringify(state.findings.map((f) => [f.label, f.answer, f.status, f.suggestion && f.suggestion.to]))`);
      const facts = has(seen, '["Question 4, Marks","14","review","19"]', '["Roll number","8897","review",null]');
      if (facts !== true) return facts;
      const top = await words('#view-result');
      await showValue('Question 4, Marks');
      await wait(300);
      const said = has(top + await opened(), 'The roll number is not in the typed file.', 'The paper says 8897.', 'Read by Patram on December 24, 2026', '1 problem and 1 misreading found.', 'The first reading was 14. A closer look shows 19.', '3 + 5 + 20 + 19 + 18 = 65');
      if (said !== true) return said;
      const report = has(await run('reportCsv() + reportJson()'), 'answers saved on December 24, 2026');
      if (report !== true) return report;
      const accepted = await run(`state.findings.filter((f) => f.status === 'accept').map((f) => f.answer).join()`);
      if (/14|19|8897|8887/.test(accepted)) return { accepted };
      await run(`document.querySelector('#' + state.selected + ' .choices button').click()`);
      return same(await run(`state.findings.find((f) => f.label === 'Question 4, Marks').status + Object.keys(state.choices).length`), 'review1');
    });
    await check('another page of the final test can be uploaded and is read from the saved replies', async () => {
      await open();
      await choose('#file', join(image, '..', '..', 'evaluation', 'new_final', 'data', 'handwriting', 'images', 'hand-NC11-4.png'));
      await run(`document.querySelector('#form').requestSubmit()`);
      await settled();
      return has(await words('#view-result'), 'Jai Suri', '2813', 'December 24, 2026');
    });
    await check('the letter: Patram read both names alike, and letter by letter they differ', async () => {
      await open();
      await sample(5);
      const first = has(await opened(), 'A name is written in two ways.', 'Patram first read both as Mr. Rahul Sharma. Letter by letter, they differ.', 'Letter by letter, a close-up says Mr. Rahul Sharna, not Mr. Rahul Sharma.');
      if (first !== true) return first;
      const seen = await run(`(() => { const open = document.querySelector('.finding.open');
        return [[...open.querySelectorAll('.sum-row mark')].map((node) => node.textContent).join('/'), [...open.querySelectorAll('.sum-label span')].map((node) => node.textContent).join('+'), document.querySelectorAll('.ring.problem:not(.faint)').length].join(); })()`);
      const both = same(seen, 'm/n,Addressed to+Dear,2');
      if (both !== true) return both;
      // Each value shows its own place.
      await run(`document.querySelectorAll('.finding.open .sum-row')[1].click()`);
      return same(await run(`[document.querySelectorAll('.finding.open .sum-piece .cutting').length, document.querySelectorAll('.finding.open .sum-row')[1].getAttribute('aria-pressed'), document.activeElement.className].join()`), '1,true,sum-row red');
    });
    await check('both problems of the letter are named on the first screen', async () => {
      await open();
      await sample(5);
      const seen = await run(`[...document.querySelectorAll('.finding.problem .finding-head')].map((head) => head.getBoundingClientRect().bottom < innerHeight).join()`);
      return seen === 'true,true' ? has(await words('#findings'), 'A name is written in two ways.', 'Two dates do not match.') : { seen };
    });
    await check('a date whose position is not known is quoted, and never shown with the picture of the other date', async () => {
      await run(`document.querySelectorAll('.finding.problem .finding-head')[1].click()`);
      const seen = [];
      for (const row of [0, 1]) { await run(`document.querySelectorAll('.finding.open .sum-row')[${row}].click()`); seen.push(await run(`(() => { const piece = document.querySelector('.finding.open .sum-piece'); return [document.querySelector('.finding.open .sum-row[aria-pressed=true] b').textContent, Boolean(piece.querySelector('.cutting')), piece.querySelector('q')?.textContent].join(); })()`)); }
      return same(seen.join(' | '), '28 August 2025,false,Please confirm your place by 28 August 2025. | 25 August 2025,true,');
    });
    await check('the blurred mark sheet says calmly what a person has to look at', async () => {
      await open();
      await sample(4);
      const red = await run(`document.querySelectorAll('#view-result :is(.problem, .broken)').length`);
      if (red) return { red };
      return has(await words('#result-title') + ' ' + await flat('#counts'), 'No problem found.', '4 confirmed • 7 to check');
    });
    await check('the certificates: an age of 6 is a problem, and an age of 21 is not', async () => {
      await open();
      await sample(1);
      const bad = has(await words('#view-result'), 'The dates do not fit.', 'With these dates, somebody finished at the age of 6. That is not believable.', '12 May 2015', '30 June 2021');
      if (bad !== true) return bad;
      await open();
      await sample(2);
      await showValue('Date of birth');
      const good = has(await flat('#view-result') + await opened(), 'No problem found.', 'an age of 21 at graduation, which is possible', '2 confirmed • 1 to check');
      return good === true ? same([await opened('.finding-answer'), await run(`document.querySelectorAll('.ring.confirmed').length`)].join(), '12 May 2000,1') : good;
    });
    await check('with recorded answers a known detail can be asked for, and a new question gets no invented answer', async () => {
      await open();
      await sample(3);
      const before = await run('JSON.stringify(state.result)');
      await openChat();
      await run(`[...document.querySelectorAll('#ask-known button')].find((button) => button.textContent === 'Roll number').click()`);
      await until(() => run(`Boolean(document.querySelector('#talk .value'))`), 'the answer');
      const found = has(await flat('#talk'), 'Roll number Patram 14', 'Confirmed');
      if (found !== true) return found;
      if (!await run(`document.querySelector('#talk .piece .cutting') && Boolean(document.querySelector('.ring.own'))`)) return 'its place is not shown';
      await ask('What is the colour of the ink?');
      const none = has(await words('#talk'), 'Kasauti', 'No clear answer was found.', 'Patram’s answers were recorded before this question was asked');
      if (none !== true) return none;
      if (await run('JSON.stringify(state.result)') !== before) return 'the question changed the result of the document';
      return has(await run('reportCsv()'), '"Roll number","Roll number","14"', '"What is the colour of the ink?"');
    });
    for (const [width, height] of [[1440, 900], [390, 844], [320, 640]]) await check(`${width}x${height}: the button at the top opens the chat, and closing it in any way returns to the findings as they were`, async () => {
      const key = async (name, code) => { for (const type of ['keyDown', 'keyUp']) await send('Input.dispatchKeyEvent', { type, key: name, code: name, windowsVirtualKeyCode: code, ...(name === 'Enter' ? { text: '\r' } : {}) }); };
      const now = () => run(`[document.querySelector('#ask-open').getAttribute('aria-expanded'), document.querySelector('#chat').checkVisibility(), document.querySelector('#findings').checkVisibility(), document.activeElement.id].join()`);
      const [opened_, closed] = ['true,true,false,ask-question', 'false,false,true,ask-open'];
      await size(width, height);
      await open();
      await sample(4);
      if (await run(`[...document.querySelectorAll('#view-result input')].some((input) => input.checkVisibility())`)) return 'a text box stands there before anybody asks';
      await showValue('Section A, Maximum');
      await run(`document.querySelector('.how-checked').open = true; [...document.querySelectorAll('.choices button')].pop().click(); document.querySelector('.typing input').value = '7'; scrollTo(0, 90)`);
      const place = () => run(`[Math.round(scrollY), document.querySelector('.how-checked').open, document.querySelector('.typing input').value, state.selected].join()`);
      const before = await place();
      const ways = { Escape: () => key('Escape', 27), 'the close button': () => click('#chat-close'), 'a second click': () => click('#ask-open') };
      for (const [way, close] of Object.entries(ways)) {
        await run(`document.querySelector('#ask-open').focus({ preventScroll: true })`);
        await key('Enter', 13);
        const inside = same(await now(), opened_);
        if (inside !== true) return { way, ...inside };
        await close();
        const back = same([await now(), await place()].join(' '), closed + ' ' + before);
        if (back !== true) return { way, ...back };
      }
      if (!await run(`document.querySelector('#ask-count').hidden`)) return 'it counts questions that nobody asked';
      const { label, answer } = await run(`(({ label, answer }) => ({ label, answer }))(state.findings.find((finding) => finding.outcome === 'accepted' && boxesOf(finding).length))`);
      await ask(label);
      // The marked place stays in sight beside or above the answer.
      const seen = await run(`(() => { const [ring, chat] = [document.querySelector('.ring.own').getBoundingClientRect(), document.querySelector('#chat').getBoundingClientRect()];
        return ring.top >= 0 && ring.bottom <= innerHeight && (ring.right < chat.left || ring.bottom < chat.top) && document.documentElement.scrollWidth <= innerWidth; })()`);
      if (!seen) return 'the marked place is not in sight';
      await key('Escape', 27);
      const kept = same([await place(), await run(`document.querySelector('#ask-open').textContent.replace(/\\s+/g, ' ').trim()`)].join(' '), before + ' Ask about this page1 question asked');
      if (kept !== true) return kept;
      await click('#ask-open');
      return has(await flat('#talk'), `${label} Patram ${answer}`);
    });
    await size(1440, 900);
    await open();
    await sample(3);
    await ask('Roll number');
    await ask('What is the colour of the ink?');
    await check('a question that fails says so and keeps the words, and Back and Forward keep the answers', async () => {
      await run(`window.before = window.fetch; window.fetch = () => Promise.resolve(new Response('{"error":{"code":"reader_failed","message":"Patram could not be reached."}}', { status: 502 }))`);
      await ask('Subject');
      await run('window.fetch = window.before');
      const said = has(await words('#talk'), 'There is no answer. Patram could not be reached.');
      if (said !== true) return said;
      const kept = same(await run(`document.querySelector('#ask-question').value`), 'Subject');
      if (kept !== true) return kept;
      await step(-1);
      await step(1);
      const shown = await run(`document.querySelector('#ask-count').firstChild.textContent`);
      if (shown !== '2') return { shown };
      return same(await run('here().answers.length'), 2);
    });
    await check('nothing moves by itself after the page has arrived, and nothing at all for people who want less movement', async () => {
      const moving = () => run(`document.getAnimations().filter((one) => one.playState === 'running').length`);
      await open();
      await sample(1);
      if (!await moving()) return 'the page does not arrive with a movement';
      await wait(2500);
      const still = await moving();
      await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] });
      await open();
      await sample(1);
      const calm = [await moving()];
      await showValue('Completion date');
      calm.push(await moving(), await run(`getComputedStyle(document.querySelector('.ring .hand')).strokeDashoffset`));
      await send('Emulation.setEmulatedMedia', { features: [] });
      return same([still, ...calm].join(), '0,0,0,0px');
    });
    await check('on a phone the document does not cover the findings', async () => {
      await size(390, 844);
      await open();
      await sample(4);
      const seen = await run(`[...document.querySelectorAll('#findings .finding-head')].map((head) => {
        head.scrollIntoView({ block: 'center', behavior: 'instant' });
        const area = head.getBoundingClientRect();
        return head.contains(document.elementFromPoint(area.left + 20, area.top + area.height / 2)) && document.querySelector('#paper-result').getBoundingClientRect().bottom < area.top;
      }).every(Boolean)`);
      await size(1440, 900);
      return seen;
    });
  },
  /* What a person decides about a value that was not accepted, and why the others were */
  async checks() {
    await size(1440, 900);
    const show = showValue;
    /* The open value. One that needs no list, because it is the only problem, is open too. */
    const NOW = `document.querySelector('#' + rowOf(findingByKey(state.selected)).key)`;
    const press = (label) => run(`(() => { const button = [...${NOW}.querySelectorAll('.check button')].find((one) => one.innerText === ${JSON.stringify(label)}); if (!button) throw new Error('no button: ' + ${JSON.stringify(label)}); button.click(); })()`);
    const buttons = () => run(`[...${NOW}.querySelectorAll('.choices button')].map((one) => one.innerText).join(' | ')`);
    const type = async (value) => {
      if (!await run(`${NOW}.querySelector('.typing').checkVisibility()`)) await press('Type it myself');
      await run(`(() => { const form = ${NOW}.querySelector('.typing'); form.querySelector('input').value = ${JSON.stringify(value)}; form.requestSubmit(); })()`);
    };
    const key = async (name, code) => { for (const kind of ['keyDown', 'keyUp']) await send('Input.dispatchKeyEvent', { type: kind, key: name, code: name, windowsVirtualKeyCode: code, ...(name === 'Enter' ? { text: '\r' } : {}) }); };
    /* Changes what the next investigation says, for what the samples do not have. */
    const change = (edit) => run(`(() => { const real = window.fetch; window.fetch = async (path, options) => {
      const reply = await real(path, options);
      if (path !== '/api/investigate') return reply;
      const data = await reply.json(); (${edit})(data);
      return new Response(JSON.stringify(data), { status: 200 });
    }; })()`);
    const row = async (label) => JSON.parse(await run('reportJson()')).findings.find((finding) => finding.label === label);

    await check('the start page asks for a document first, and keeps the samples behind a button', async () => {
      await open();
      const told = has(await words('#view-start'), 'Patram reads. Kasauti checks.', 'Drop your document here', 'How it works', 'What it can find', 'It does not find every mistake.', /2,037\s+values read by Patram/, /\b25\s+of them misread by Patram/, /\n0\s+of those 25 confirmed by Kasauti/, 'Without it, 1 of the 25 was confirmed.');
      if (told !== true) return told;
      const all = await words('body');
      if (/not connected|cannot be read|recorded earlier/.test(all)) return { all };
      const seen = (selector) => run(`document.querySelector('${selector}').checkVisibility()`);
      for (const [width, height] of [[1440, 900], [390, 844]]) {
        await size(width, height);
        if (!await run(`document.querySelector('#show-samples').getBoundingClientRect().bottom <= innerHeight`)) return { width, below: 'the button for the samples' };
        if (await seen('#samples') || await seen('#form [type=submit]')) return { width, open: 'something that has no use yet' };
      }
      await size(1440, 900);
      await click('#show-samples');
      const samples = same(await run(`document.activeElement.id + document.querySelector('#samples').checkVisibility() + document.querySelector('#show-samples').getAttribute('aria-expanded')`), 'samples-titletruetrue');
      if (samples !== true) return samples;
      await choose('#file', image);
      return await seen('#form [type=submit]') && !await seen('#show-samples') && !await run(`Boolean(document.querySelector('#question'))`) || 'the button is missing after choosing a file, or a question is asked too early';
    });
    await check('while checking: few words, the reading first and then the check, and no progress that nobody knows', async () => {
      const { result: { identifier } } = await send('Page.addScriptToEvaluateOnNewDocument', { source: `{ const real = window.fetch; window.fetch = async (path, options) => { if (path === '/api/investigate') await new Promise((done) => setTimeout(done, 3500)); return real(path, options); }; }` });
      await open();
      await choose('#file', image);
      await run(`document.querySelector('#form').requestSubmit()`);
      await until(() => run(`document.querySelector('#view-working').dataset.step === 'read'`), 'the reading');
      const first = await words('#view-working');
      await until(() => run(`document.querySelector('#view-working').dataset.step === 'check'`), 'the check');
      const all = first + await words('#view-working');
      const fine = /%|Patram is reading/.test(all) ? { all } : has(all, 'Loading Patram’s reading', 'Kasauti is checking', 'Stop');
      await settled();
      await send('Page.removeScriptToEvaluateOnNewDocument', { identifier });
      return fine;
    });
    await check('with a live Patram the start page has no such line either', async () => {
      const { result: { identifier } } = await send('Page.addScriptToEvaluateOnNewDocument', { source: `{ const real = window.fetch; window.fetch = (path, options) => path === '/api/health' ? Promise.resolve(new Response('{"ok":true,"reader":{"name":"Patram 1.5","mode":"live"}}')) : real(path, options); }` });
      await open();
      await until(() => run(`state.home && state.home.mode === 'live'`), 'the reader');
      const hidden = await run(`document.querySelector('#sample-notice').hidden`);
      await send('Page.removeScriptToEvaluateOnNewDocument', { identifier });
      return hidden;
    });
    await check('a value that was not accepted shows its place, takes a choice, and stays not accepted', async () => {
      await open();
      await sample(4);
      const engine = () => run(`JSON.stringify([state.result, document.querySelector('#result-title').innerText, state.findings.map(statusWords), state.findings.map(tabOf)])`);
      const before = await engine();
      await show('Section A, Maximum');
      const asks = has(await opened(), 'Does the paper say this?', 'How this was checked');
      if (asks !== true) return asks;
      const seen = same([await run(`${NOW}.querySelectorAll('.place .cutting img').length`), await buttons()].join(), '1,Yes, it says 30 | Type it myself');
      if (seen !== true) return seen;
      await press('Yes, it says 30');
      const told = same([await flat('#counts'), await words('#live'), await run('document.activeElement.innerText')].join(' | '), '4 confirmed • 6 to check • 1 checked by you | Checked by you: 30. 6 of 7 values still need you. | Undo');
      if (told !== true) return told;
      const after = has(await opened(), 'Review, Not independently checked', 'Checked by you');
      if (after !== true) return after;
      if (await engine() !== before) return 'the choice changed the result of Kasauti';
      if (/Passed|Confirmed/.test(await opened('.finding-head')) || await wrongGold()) return 'it looks accepted';
      const spot = has(await run(`document.querySelector('.spot[data-key="' + state.selected + '"]').getAttribute('aria-label')`), 'checked by you');
      if (spot !== true) return spot;
      await until(() => run(`findingByKey(state.selected).label === 'Section B, Maximum' && document.activeElement === document.querySelector('#' + state.selected + ' .finding-head')`), 'the next open value');
      await show('Section A, Maximum');
      await press('Undo');
      const undone = same([await flat('#counts'), await opened('.status'), await run('document.activeElement.innerText'), JSON.stringify(await run('state.choices'))].join(' | '), '4 confirmed • 7 to check | Please check | Yes, it says 30 | {}');
      if (undone !== true) return undone;
      await wait(1100);
      return same(await run('findingByKey(state.selected).label'), 'Section A, Maximum');  // after Undo nothing moves on
    });
    await check('without a known place the page says so, and no place is invented', async () => {
      await show('Roll number');
      const seen = await run(`[${NOW}.querySelectorAll('.cutting').length, ${NOW}.querySelectorAll('.whole img').length, document.querySelectorAll('.ring').length, document.querySelector('#thread').children.length].join()`);
      return seen === '0,1,0,0' ? has(await opened(), 'The place on the page is not known.') : { seen };
    });
    await check('an empty or very long typed value is refused with a reason', async () => {
      await type('   ');
      const empty = same([await opened('.typing-error'), await run(`document.activeElement.getAttribute('aria-invalid')`), await run('Object.keys(state.choices).length')].join(), 'Type what you see on the paper first.,true,0');
      if (empty !== true) return empty;
      await type('9'.repeat(201));
      const long = same([await opened('.typing-error'), await run('Object.keys(state.choices).length')].join(), 'This is too long: 201 characters. Type only this one value, up to 200.,0');
      if (long !== true) return long;
      await type('9'.repeat(200));
      return same([await run('Object.keys(state.choices).length'), await run('document.documentElement.scrollWidth - innerWidth')].join(), '1,0');
    });
    await check('HTML in a typed value stays text on the page and in the report', async () => {
      await show('Roll number');
      await press('Undo');
      const value = '<img src=x onerror=window.BAD=1><b id=bad>14</b>';
      await type(value);
      await wait(100);
      if (await run(`Boolean(window.BAD || document.querySelector('#bad') || document.querySelector('#findings :is(.yours, .finding-answer) img'))`)) return 'it was used as HTML';
      const shown = has(await opened(), value);
      const found = await row('Roll number');
      return shown === true ? same([found.checked_by_a_person.value, found.checked_by_a_person.how, found.answer, found.status].join(), `${value},typed it,14,review`) : shown;
    });
    await check('typing works with the keyboard alone, and Escape leaves it', async () => {
      await show('Roll number');
      await press('Undo');
      await run(`[...${NOW}.querySelectorAll('.choices button')].pop().focus()`);
      await key('Enter', 13);
      const inside = await run(`document.activeElement.matches('.typing input') && Boolean(document.activeElement.getAttribute('aria-label'))`);
      if (!inside) return 'the text box does not get the focus, or has no label';
      await key('Escape', 27);
      const left = same(await run(`document.activeElement.innerText + ${NOW}.querySelector('.typing').checkVisibility()`), 'Type it myselffalse');
      if (left !== true) return left;
      await key('Enter', 13);
      await send('Input.insertText', { text: '14' });
      await key('Enter', 13);
      return has(await words('#live'), 'Checked by you: 14.');
    });
    await check('the downloads carry the choice beside the readings and the status of Kasauti', async () => {
      const table = await run('reportCsv()');
      const wanted = has(table, '"Checked by a person (no file was changed)"', '"Roll number","14","","Review","Not independently checked","checked by a person: 14"', '"not checked by a person yet"', '"Section A, Marks given","21","","Accept","Passed",""');
      if (wanted !== true) return wanted;
      const data = JSON.parse(await run('reportJson()'));
      return same([data.checked_by_a_person, data.findings.filter(({ status }) => status === 'accept').length].join(), '6 of 7 values still need you.,4');
    });
    await check('both readings are shown and can be chosen, but only what the result really says', async () => {
      await open();
      await change(`(data) => {
        const [a, b, c, d, e] = data.findings.filter((finding) => finding.outcome === 'unchecked' && finding.proof.some((proof) => proof.box));
        const step = (tool, detail) => ({ tool, result: 'cannot_tell', detail, confirms: false, source: 'document' });
        const set = (finding, label, answer, ...steps) => Object.assign(finding, { label, answer, steps: [finding.steps[0], ...steps] });
        set(a, 'A', '13,000', step('zoom_in', 'A close-up says 18,000, not 13,000.'), step('second_reader', 'An outside reader reads 18000, not 13,000.'));
        set(b, 'B', '28 August 2025', step('zoom_in', 'A close-up may say 23 August 2025, but it is hard to read there too.'), step('second_reader', 'The text reader saw 26 August here, but both readings of the page say 28 August 2025.'));
        set(c, 'C', '5', step('zoom_in', 'Something new was found: 6, not 5.'), step('zoom_in', 'The close-up could not be read.'));
        set(d, 'D', 'Lane 4', step('zoom_in', 'A close-up says ' + 'Lane 4 '.repeat(11) + '…, which is only partly the same as Lane 4.'));
        Object.assign(e, { label: 'E', answer: null, outcome: 'unreadable', status: 'abstain', steps: [] });
      }`);
      await sample(4);
      const found = [];
      for (const label of ['A', 'B', 'C', 'D', 'E']) { await show(label); found.push(await buttons()); }
      const choices = same(found.join(' // '), 'It says 13,000 | It says 18,000 | Type it myself // It says 28 August 2025 | It says 23 August 2025 | It says 26 August | Type it myself // Yes, it says 5 | Type it myself // Yes, it says Lane 4 | Type it myself // Type it myself');
      if (choices !== true) return choices;
      const unreadable = same(await run(`${NOW}.querySelectorAll('.place .cutting').length`), 1);
      if (unreadable !== true) return unreadable;
      await show('A');
      const read = has(await opened('.how-checked'), 'A close-up says 18,000, not 13,000.', 'An outside reader reads 18000, not 13,000.');
      if (read !== true) return read;
      await press('It says 18,000');
      const report = await row('A');
      const kept = same([report.checked_by_a_person.note, report.checked_by_a_person.how, report.answer, report.readings.map(({ value }) => value).join('/')].join(' | '), 'checked by a person: 18,000 | chose the second reading | 13,000 | 13,000/18,000/18000');
      return kept === true ? has(await run('reportCsv()'), 'Patram read first: 13,000 | Patram read the second time, in a close-up: 18,000 | An ordinary text reader saw: 18000', 'checked by a person: 18,000') : kept;
    });
    await check('a contradiction stays visible after a choice', async () => {
      await open();
      await sample(5);
      const two = same(await buttons(), 'On the paper | Patram misread it | Nothing is wrong');
      if (two !== true) return two;
      await press('On the paper');
      const seen = same(await run(`[${NOW}.querySelectorAll('.sum-row').length, document.querySelectorAll('.ring.problem').length, document.querySelectorAll('.finding.problem').length].join()`), '2,3,2');
      return seen === true ? has(await words('#view-result') + await words('#live') + await run('reportCsv()'), '2 problems found.', 'Letter by letter, they differ.', 'The mistake is on the paper. Ask for a corrected one.', '"Review","Needs your attention"') : seen;
    });
    await check('a suggested correction is the same choice, no file is changed, and another sample does not inherit it', async () => {
      await open();
      await sample(3);
      if (await run(`document.querySelectorAll('section.check').length`) !== 1) return 'there are two places to decide';
      const three = same(await buttons(), 'In the typed file | On the paper | Patram misread a number | Nothing is wrong');
      if (three !== true) return three;
      await press('On the paper');
      const kept = has(await run('reportCsv()'), 'a person says that the mistake is on the paper');
      if (kept !== true) return kept;
      if (/Change 28/.test(await opened('.check'))) return 'it asks for a change that the person refused';
      await press('Undo');
      await press('In the typed file');
      const confirmed = has(await opened('.check') + await words('#live') + await run('reportCsv()'), 'Change 28 to 72 in your typed file.', 'Kasauti changes no file.', 'a person says that the mistake is in the typed file. The mistake is in the typed file. Change 28 to 72 in your typed file.');
      if (confirmed !== true) return confirmed;
      await click('#start-over');
      await until(() => visible('start'), 'the start screen');
      await sample(4);
      return same([await run('Object.keys(state.choices).length'), await run(`document.querySelectorAll('#view-result .yours').length`)].join(), '0,0');
    });
    await check('a question about a value that was checked keeps the choice, and an undone one too', async () => {
      await show('Roll number');
      await press('Yes, it says 14');
      await ask('Roll number');
      const kept = has(await words('#talk'), '14', 'Checked by you');
      if (kept !== true) return kept;
      const rows = async () => ((await run('reportCsv()')).match(/checked by a person: 14/g) || []).length;
      const both = same(await rows(), 2);  // the value of the page, and the answer about it
      if (both !== true) return both;
      await run(`[...document.querySelectorAll('#talk .link')].find((one) => one.innerText === 'Open this value').click()`);
      await press('Undo');
      return same([await rows(), await run('Object.keys(state.choices).length')].join(), '0,0');
    });
    await check('an accepted value says why in one sentence, with its place, and asks for nothing', async () => {
      await open();
      await sample(3);
      const why = [];
      for (const label of ['Section A, Marks given', 'Student', 'Subject']) { await show(label); why.push(await opened('.reason')); }
      const said = same(why.join(' // '), 'Patram read it the same way twice, and the sum (21 + 24 + 27 = 72) and an ordinary text reader agree. // Patram read it the same way twice, and your typed file and an ordinary text reader agree. // Patram read it the same way twice, and an ordinary text reader agrees.');
      return said === true ? same(await run(`[${NOW}.querySelectorAll('.place .cutting').length, ${NOW}.querySelectorAll('.check').length].join()`), '1,0') : said;
    });
    await check('if nothing at all was read, nobody is asked to check a value', async () => {
      await ask('What is the colour of the ink?');
      return same(await run(`[document.querySelectorAll('#talk section.check').length, document.querySelectorAll('#talk .answer').length].join()`), '0,1');
    });
    await check('in a set every document keeps its own choices, and the report of the set has them', async () => {
      await open();
      await set(1);
      const still = () => words('#set-documents [data-document="0"] .paper-still');
      const before = same(await still(), '2 to check');
      if (before !== true) return before;
      await click('#set-documents [data-document="0"] button');
      await until(() => visible('result'), 'the document');
      await run('goTo(countChecks(state.findings, state.choices).open[0].key)');
      await run(`${NOW}.querySelector('.choices button').click()`);
      await click('#back-to-set');
      await until(() => visible('set'), 'the comparison');
      const after = same([await still(), await words('#set-documents [data-document="1"] .paper-still')].join(' '), '1 to check 1 to check');
      if (after !== true) return after;
      if (!/"checked by a person: /.test(await run('setCsv()'))) return 'the table does not have the choice';
      const data = JSON.parse(await run('setJson()'));
      const noted = same(data.documents.map(({ findings }) => findings.filter((finding) => finding.checked_by_a_person?.value).length).join(), '1,0,0');
      if (noted !== true) return noted;
      await click('#set-documents [data-document="0"] button');
      await until(() => visible('result'), 'the document');
      return same(await run(`[Object.keys(state.choices).length, document.querySelectorAll('.tick.yours').length > 0 || document.querySelectorAll('#findings .yours').length > 0].join()`), '1,true');
    });
    for (const [width, height] of [[390, 844], [320, 400]]) {
      await check(`${width}x${height}: checking a value fits, also with a very long value`, async () => {
        await size(width, height);
        for (const [number, label] of [[4, 'Roll number'], [4, 'Section A, Maximum'], [5, 'Date'], [5, 'Addressed to'], [3, 'Total, Marks given']]) {
          await open();
          await sample(number);
          await show(label);
          const wide = () => run(`Math.max(document.documentElement.scrollWidth - innerWidth, ...[...${NOW}.querySelectorAll('*')].map((node) => node.closest('.cutting, .visually-hidden') ? 0 : Math.round(node.getBoundingClientRect().right - innerWidth)))`);
          const small = await run(`[...${NOW}.querySelectorAll('.choices button')].filter((button) => button.getBoundingClientRect().height < 44).length`);
          if (small || await wide() > 0) return { label, small, wide: await wide() };
          if (await run(`${NOW}.matches('.problem')`)) {
            await run(`[...${NOW}.querySelectorAll('.choices button')].find((one) => one.innerText.startsWith('Patram misread')).click()`);
            await run(`(() => { const input = ${NOW}.querySelector('.sum-row input'); input.value = '${'W'.repeat(200)}'; input.dispatchEvent(new Event('input')); [...${NOW}.querySelectorAll('.choices button')][0].click(); })()`);
          } else await type('W'.repeat(200));
          if (await wide() > 0) return { label, after: await wide() };
        }
        return true;
      });
    }
  },
  /* Several documents, whatever answers they have */
  async sets() {
    await size(1440, 900);
    await check('a set of three says how many details do not match, starts with the most important one, and shows only what differs in red', async () => {
      await open();
      await set(1);
      const top = same([await words('#set-title'), await flat('#set-counts')].join(' | '), '2 details do not match. | 3 documents • 3 details are the same');
      if (top !== true) return top;
      if (await run(`document.querySelector('.detail h2').textContent`) !== 'Date of birth') return 'another detail comes first';
      const seen = JSON.parse(await detail('Date of birth'));
      const born = same(seen[0].map((one) => one.slice(1).join()).join(' | ') + ' | ' + seen.slice(1).join(' | '), '14 March 2003, | 14 March 2003, | 14 March 2002,odd | Which one is right? | ' + `14 March 2003 in 2 documents, but 14 March 2002 in the form with mistakes.`);
      if (born !== true) return born;
      const father = has(await detail("Father's name"), '"Suresh Deshponde","odd"', '"Suresh Deshpande",""');
      if (father !== true) return father;
      const counts = await wrongCounts();
      if (counts) return { counts };
      const said = has(JSON.parse(await run('setJson()')).summary, '2 details do not match. Date of birth: 14 March 2003 in 2 documents, but 14 March 2002 in ');
      if (said !== true) return said;
      return same([await run(`document.querySelectorAll('.value-ring').length`), await run(`document.querySelectorAll('.odd .value-ring').length`)].join(), '6,2');
    });
    await check('the comparison has no banner, and says under the documents whose answers these are', async () =>
      same([await run(`document.querySelector('#sample-notice').hidden`), await words('#view-set .source')].join(), 'true,' + (await run('state.mode') === 'standin' ? 'Sample mode: prepared answers, not read by Patram' : 'Read by Patram earlier')));  // the reply about several documents does not say the day
    await check('it says how everything was compared and that Kasauti cannot say which one is right, and every piece shows its value', async () => {
      await run(`document.querySelector('#set-how').open = true`);
      const how = has(await words('#set-how'), 'Kasauti only compares the values. It cannot say which one is right.', 'Date of birth', 'The spelling differs.');
      if (how !== true) return how;
      if (/wrong|not judged/i.test(await words('#view-set'))) return 'a value is called wrong';
      return same(await run(`[...document.querySelectorAll('.paper-piece')].every((piece) => { const [a, b] = [piece.querySelector('.value-ring').getBoundingClientRect(), piece.getBoundingClientRect()]; return a.top >= b.top && a.bottom <= b.bottom && a.left >= b.left && a.right <= b.right; })`), true);
    });
    await check('a press on a piece, also with the keyboard, opens that document at the value, and Back returns', async () => {
      const name = same(await run(`document.querySelector('.odd .paper-piece').getAttribute('aria-label')`), 'Open the form with mistakes at Date of birth, 14 March 2002');
      if (name !== true) return name;
      await run(`document.querySelector('.odd .paper-piece').focus()`);
      for (const type of ['keyDown', 'keyUp']) await send('Input.dispatchKeyEvent', { type, key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, ...(type === 'keyDown' ? { text: '\r' } : {}) });
      await until(() => visible('result'), 'the document');
      const at = same([await run('state.pages.at'), await run('findingByKey(state.selected).answer')].join(), '2,14 March 2002');
      if (at !== true) return at;
      await click('#back-to-set');
      await until(() => visible('set'), 'the comparison');
      return true;
    });
    await check('the menu at the top gives the report of what is on the screen', async () => {
      await run(`window.saved = []; window.before_ = window.download; window.download = (content, type, extension, about) => window.saved.push([extension, about, content.length > 1000].join(' '))`);
      for (const kind of ['csv', 'json']) await click('#download-' + kind);
      const both = same([await run(`document.querySelector('#take').checkVisibility()`), await run('window.saved.join()')].join(' | '), 'true | csv comparison true,json comparison true');
      await run('window.download = window.before_');
      return both === true ? same(await run('whichReport().csv() === setCsv()'), true) : both;
    });
    await check('a document of the set opens and closes without a new request', async () => {
      posts = [];
      await click('#set-documents [data-document="1"] button');
      await until(() => visible('result'), 'the document');
      const inside = has(await words('#stone'), 'mark_sheet.png', 'No problem found');
      if (inside !== true) return inside;
      await click('#back-to-set');
      await until(() => visible('set'), 'the comparison');
      await step(1);
      if (!await visible('result')) return 'Forward did not open the document again';
      await click('#start-over');
      await until(() => visible('start'), 'the start screen');
      await step(1);
      return posts.length ? { posts } : same(await visible('set'), true);
    });
    await check('the report on a set holds the comparison and every document, and tells where its answers come from', async () => {
      const table = await run('setCsv()');
      const data = JSON.parse(await run('setJson()'));
      const rows = 1 + data.across.length + data.documents.reduce((sum, page) => sum + page.findings.length, 0);
      const source = await run(`state.mode`) === 'standin' ? /^\ufeff?"SAMPLE ANSWER/gm : /^\ufeff?"Read by Patram/gm;
      const marked = same((table.match(source) || []).length, rows);
      return marked !== true ? marked : has(table, 'Do they belong together?', '14 March 2002', 'All documents together') === true
        && same([data.documents.length, data.across.length > 5, data.same_matter.answer, data.documents[1].findings.length > 5].join(), '3,true,yes,true');
    });
    await check('a correct set has no difference, and nothing is called right or wrong', async () => {
      await open();
      await set(2);
      const all = await words('#view-set');
      return /is (wrong|the right one)/.test(all) ? { all } : has(all, /^No (certain )?difference was found\./, /\d+\s+details are the same/) === true ? same(await wrongCounts(), '') : { all };
    });
    await check('a second, unclear reading inside one document is folded away, and never leads', async () => {
      for (const number of [1, 2]) {
        await open();
        await set(number);
        if (/student named below/.test(await words('#set-details'))) return { number };
        if (await run(`document.querySelector('.twice-list').open || [...document.querySelectorAll('.detail h2')].some((one) => one.textContent === 'Name')`)) return { number, name: 'shown large' };
      }
      return true;
    });
    await check('a sample set has saved answers only for whole documents, so nothing can be asked there', async () => {
      const [comparison, button] = [await visible('set'), () => run(`document.querySelector('#ask-open').hidden`)];
      const seen = [comparison, await button()];
      await click('#set-documents button');
      await until(() => visible('result'), 'the document');
      return same([...seen, await button()].join(), 'true,true,true');
    });
    const sheets = ['hand-NA01-2', 'hand-NC11-4', 'hand-NA03-1'].map((name) => join(image, '..', '..', 'evaluation', 'new_final', 'data', 'handwriting', 'images', name + '.png'));
    for (const [width, height] of [[1440, 900], [390, 844]]) await check(`${width}x${height}: one talk about all own documents of a set, two requests at once at most, and back to the comparison as it was`, async () => {
      await size(width, height);
      await open();
      await chooseAll(sheets);
      await click('#form [type=submit]');
      await shownSet();
      await run(`(() => { const real = window.fetch; window.most = window.now_ = 0; window.fetch = async (path, options) => { window.now_ += 1; window.most = Math.max(window.most, window.now_); await new Promise((done) => setTimeout(done, 150)); try { return await real(path, options); } finally { window.now_ -= 1; } }; })()`);
      await run(`scrollTo({ top: 120, behavior: 'instant' })`);
      await click('#ask-open');
      const title = same(await words('#chat-title'), 'Ask about these 3 documents');
      if (title !== true) return title;
      posts = [];
      await ask('Total, Marks');
      const said = has(await flat('#talk'), 'NA01 hand-NA01-2.png 42 Review. Problem', 'NA03 hand-NA03-1.png 65 Review.', 'Different in NA01 and NA03.', 'Not found in NC11.');
      if (said !== true) return said;
      const load = same([posts.length, await run('window.most')].join(), '3,2');
      if (load !== true) return load;
      await run(`document.querySelectorAll('.where')[1].click()`);
      await wait(200);
      const shown = same(await run(`[state.pages.at, document.querySelectorAll('.ring.now, .ring.own').length > 0, document.querySelector('#page-img').getAttribute('src') === sets.current.documents[2].image, document.documentElement.scrollWidth <= innerWidth].join()`), '2,true,true,true');
      if (shown !== true) return shown;
      await click('#chat-close');
      await until(() => visible('set'), 'the comparison');
      const back = same([Math.round(await run('scrollY')), await run('document.activeElement.id'), await run(`document.querySelector('#ask-count').firstChild.textContent`)].join(), '120,ask-open,1');
      if (back !== true) return back;
      const reports = has(await run('setCsv()'), /hand-NA01-2\.png","","Total, Marks","Total, Marks","42"/, /hand-NA03-1\.png","","Total, Marks","Total, Marks","65"/);
      if (reports !== true) return reports;
      const data = JSON.parse(await run('setJson()'));
      if (data.documents.some(({ questions }) => !questions || questions[0].question !== 'Total, Marks')) return 'the full report does not have the question';
      await click('#ask-open');
      if (!/65/.test(await words('#talk'))) return 'the talk is lost';
      await run(`[...document.querySelectorAll('.hit')][1].querySelector('.link').click()`);
      const opened_ = same([await run('state.pages.at'), await run(`document.querySelector('#chat').hidden`), await run('findingByKey(state.selected).label')].join(), '2,true,Total, Marks');
      if (opened_ !== true) return opened_;
      await click('#back-to-set');
      await until(() => visible('set'), 'the comparison');
      return true;
    });
    await size(1440, 900);
    for (const [width, height] of [[1920, 1080], [1100, 800], [390, 844], [360, 740], [320, 640]]) {
      await size(width, height);
      await check(`${width}x${height}: a set fits, the first message is on the screen, and every mark is inside its paper`, async () => {
        await open();
        await set(1);
        {
          const seen = await run(`(() => {
            const title = document.querySelector('#set-title').getBoundingClientRect();
            const inside = [...document.querySelectorAll('.value-ring')].every((ring) => { const [a, b] = [ring.getBoundingClientRect(), ring.closest('.paper-piece').getBoundingClientRect()]; return a.left >= b.left - 1 && a.right <= b.right + 1 && a.top >= b.top - 1 && a.bottom <= b.bottom + 1; });
            return { title: title.top >= 0 && title.bottom <= innerHeight, wide: document.documentElement.scrollWidth - innerWidth, inside, rings: document.querySelectorAll('.value-ring').length };
          })()`);
          if (!seen.title || seen.wide > 0 || !seen.inside || seen.rings !== 6) return seen;
        }
        return true;
      });
    }
  },
  /* For a server with prepared answers only: they may never look like Patram’s */
  async prepared() {
    await size(1440, 900);
    await check('prepared answers are always marked as samples', async () => {
      await open();
      const start = has(await words('#sample-notice'), 'Sample mode: Patram is not connected yet.', 'prepared in advance');
      if (start !== true) return start;
      await sample(3);
      return has(await source() + await opened() + await run('reportCsv()'), 'Sample mode: prepared answers, not read by Patram', 'This is a prepared sample answer, not one read by Patram.', '(prepared answer)', 'SAMPLE ANSWER');
    });
    await check('gold and "Confirmed" stand only at values that were accepted, never at a misread one', async () => {
      await open();
      await sample(4);
      const misread = same(await verdicts('Section B marks'), 'agrees disagrees agrees disagrees disagrees agrees');
      if (misread !== true) return misread;
      for (const number of [1, 2, 3, 4, 5]) {
        await open();
        await sample(number);
        const wrong = await wrongGold();
        if (wrong) return { number, wrong };
      }
      return true;
    });
    await check('a corrected misread is not shown as a problem on the paper', async () => {
      await open();
      await sample(4);
      const red = await run(`document.querySelectorAll('.ring.problem, .finding.problem, .spot.problem').length`);
      if (red) return { red };
      await showValue('Section B marks');
      return has(await words('#view-result') + await opened(), '1 misreading found.', 'The first reading was 29. A closer look shows 24.', 'This misread was prepared for the demonstration.', 'Misread');
    });
    await check('a prepared misread gives both prepared readings to choose from, and never calls them Patram’s', async () => {
      await open();
      await sample(4);
      await showValue('Section B marks');
      const block = await opened();
      if (/Patram read/.test(block)) return { block };
      const both = has(await opened('.check'), 'It says 29', 'It says 24', 'Type it myself');
      if (both !== true) return both;
      const row = has(await run('reportCsv()'), 'First reading (prepared): 29 | Second reading, close-up (prepared): 24');
      if (row !== true) return row;
      await run(`[...document.querySelectorAll('.finding.open .choices button')].find((one) => one.innerText === 'It says 24').click()`);
      return has(await opened() + await run('reportCsv()'), 'Misread, please confirm', 'Checked by you', 'checked by a person: 24 (correction confirmed)');
    });
    await check('sample wording never says that Patram read or looked, and has no double full stop', async () => {
      for (const number of [1, 2, 3, 4, 5]) {
        await open();
        await sample(number);
        const all = await run(`document.querySelector('#view-result').textContent + [...document.querySelectorAll('[aria-label]')].map((node) => node.getAttribute('aria-label')).join(' ')`);
        const bad = /Patram (again|looked|read|answered|says)|\.\.(?!\.)/.exec(all);
        if (bad) return { number, bad: all.slice(Math.max(0, bad.index - 40), bad.index + 40) };
      }
      return true;
    });
    await check('a question the document does not answer is not blamed on the photo, and stays text', async () => {
      await open();
      await sample(3);
      await ask('<img src=x onerror=window.BAD=1> capital of France?');
      const all = await words('#talk');
      return /photo/.test(all) || await run(`Boolean(window.BAD) || document.querySelectorAll('#talk img').length > 0`) ? { all } : has(all, 'No clear answer was found.', '<img src=x');
    });
    await check('both problems of the letter are named on the first screen', async () => {
      await open();
      await sample(5);
      const seen = await run(`[...document.querySelectorAll('.finding.problem .finding-head')].map((head) => head.getBoundingClientRect().bottom < innerHeight).join()`);
      return seen === 'true,true' ? has(await words('#findings'), 'A name is written in two ways.', 'Two dates do not match.') : { seen };
    });
    await check('one chosen document still works exactly as one document', async () => {
      await open();
      await chooseAll([join(documents, 'certificate.png'), join(documents, 'mark_sheet.png')]);
      await click('#chosen-list button');
      const one = same(await run(`[state.papers.length, state.file.name].join()`), '0,mark_sheet.png');
      if (one !== true) return one;
      await click('#form [type=submit]');
      await settled();
      return visible('result');
    });
  },
  /* The same for several documents, with exact numbers */
  async prepared_sets() {
    await size(1440, 900);
    await check('a set of three says how many details do not match, starts with the most important one, and shows only what differs in red', async () => {
      await open();
      await set(1);
      const top = same([await words('#set-title'), await flat('#set-counts')].join(' | '), '2 details do not match. | 3 documents • 5 details are the same');
      if (top !== true) return top;
      if (await run(`document.querySelector('.detail h2').textContent`) !== 'Date of birth') return 'another detail comes first';
      const seen = JSON.parse(await detail('Date of birth'));
      const born = same(seen[0].map((one) => one.slice(1).join()).join(' | ') + ' | ' + seen.slice(1).join(' | '), '14 March 2003, | 14 March 2003, | 14 March 2002,odd | Which one is right? | ' + `14 March 2003 in 2 documents, but 14 March 2002 in the application form.`);
      if (born !== true) return born;
      const father = has(await detail("Father's name"), '"Suresh Deshponde","odd"', '"Suresh Deshpande",""');
      if (father !== true) return father;
      const counts = await wrongCounts();
      if (counts) return { counts };
      const said = has(JSON.parse(await run('setJson()')).summary, '2 details do not match. Date of birth: 14 March 2003 in 2 documents, but 14 March 2002 in ');
      if (said !== true) return said;
      return same([await run(`document.querySelectorAll('.value-ring').length`), await run(`document.querySelectorAll('.odd .value-ring').length`)].join(), '6,2');
    });
    await click('#start-over');
    await until(() => visible('start'), 'the start screen');
    await set(1);
    await check('the report on a set holds the comparison and every document, marked as sample answers', async () => {
      const table = await run('setCsv()');
      const data = JSON.parse(await run('setJson()'));
      const rows = 1 + data.across.length + data.documents.reduce((sum, page) => sum + page.findings.length, 0);
      const marked = same((table.match(/^\ufeff?"SAMPLE ANSWER/gm) || []).length, rows);
      return marked !== true ? marked : has(table, 'Do they belong together?', '14 March 2002', 'All documents together') === true
        && same([data.documents.length, data.across.length > 5, data.same_matter.answer, data.documents[1].findings.length > 10].join(), '3,true,yes,true');
    });
    await check('a correct set has no difference, and nothing is called right or wrong', async () => {
      await open();
      await set(2);
      const all = await words('#view-set');
      return /is (wrong|the right one)/.test(all) ? { all } : has(all.replace(/\s+/g, ' '), 'No difference was found.', '7 details are the same');
    });
    await check('up to six own documents: one unreadable, one twice, and a long name', async () => {
      const unreadable = join(work, 'a photo with a very long name that goes on and on, taken on 23 December.png');
      const again = join(work, 'again.png');
      writeFileSync(unreadable, greyPicture(300));
      await open();
      copyFileSync(join(documents, 'mark_sheet.png'), again);
      const files = ['certificate.png', 'mark_sheet.png', 'form_with_mistakes.png', 'form_correct.png'].map((name) => join(documents, name));
      await chooseAll([...files, again, unreadable, image]);
      const many = has(await words('#form-error'), 'up to 6');
      if (many !== true) return many;
      await chooseAll([...files, again, unreadable]);
      if (await run(`document.querySelectorAll('#chosen-list li').length !== 6`)) return 'the six documents are not listed';
      await click('#form [type=submit]');
      await shownSet();
      return has(await words('#set-documents'), 'The same picture as mark_sheet.png. It counts only once.', 'very long name', 'No details could be read here.');
    });
    await check('a document that may belong to someone else comes first, and what differs in it still stands below', async () => {
      await open();
      await changeReply(`(data) => {
        data.same_matter = { answer: 'no', reason: 'form_with_mistakes.png does not fit the others. The documents may belong to different people.', groups: [[0, 1], [2]] };
        for (const item of data.across) for (const value of item.values) value.counted = value.document < 2 && item.values.length > 1;
        for (const item of data.across) if (item.outcome === 'differs') Object.assign(item, { outcome: 'check', outside: 2, reason: 'form_with_mistakes.png says something else. It is not certain that this document belongs to the same person.' });
        data.across.push({ ...data.across.at(-1), label: '<b id=bad>Odd</b>', outcome: 'something_new', reason: 'A new kind of outcome.' });
      }`);
      await set(1);
      const top = same([await words('#set-title'), await run(`document.querySelector('#view-set').classList.contains('strangers')`), await run(`Boolean(document.querySelector('#bad'))`), await run(`document.querySelector('.cannot_tell-list').open`)].join(), 'The application form may belong to someone else.,true,false,false');
      if (top !== true) return top;
      const said = has(await words('#set-doubt') + await words('#set-documents'), 'The application form does not fit the others.', 'This document may belong to someone else.');
      if (said !== true) return said;
      const plain = has(await detail('Date of birth'), '"14 March 2003",""', '"14 March 2002","odd"', '"asks nothing"');  // two people rightly have two dates: not red, and nothing to ask
      if (plain !== true) return plain;
      return same(await run(`(() => { const block = [...document.querySelectorAll('.detail.ordinary')].find((one) => one.querySelector('h2').textContent === 'Date of birth'); const chalk = getComputedStyle(block.querySelector('h2')).color; return [...block.querySelectorAll('.paper-value, .detail-sentence b')].every((one) => getComputedStyle(one).color === chalk) && !block.querySelector('h2 .icon'); })()`), true);
    });
    await check('an uncertain reading is still to check when the documents may belong to different people', async () => {
      await open();
      await changeReply(`(data) => {
        data.same_matter = { answer: 'no', reason: 'form_with_mistakes.png does not fit the others. The documents may belong to different people.', groups: [[0, 1], [2]] };
        const [born] = data.across; Object.assign(born, { outcome: 'check', outside: 2, reason: 'It is not certain that this document belongs to the same person.' }); born.values.at(-1).uncertain = 'it is hard to read'; }`);
      await set(1);
      const seen = has(await detail('Date of birth'), '"Please check"');
      return seen === true ? has(await words('#set-counts'), '1 to compare yourself') : seen;
    });
    await check('a real difference between the others leads, and the doubt about one document stands right below', async () => {
      await open();
      await changeReply(`(data) => { data.same_matter = { answer: 'unclear', reason: 'form_with_mistakes.png does not certainly belong to the others.', groups: [[0, 1], [2]] }; }`);
      await set(1);
      return has(await words('#set-title') + ' | ' + await words('#set-doubt'), '2 details do not match. | The application form may belong to someone else.');
    });
    await check('an uncertain reading is never shown as a certain difference', async () => {
      await open();
      await changeReply(`(data) => { const [born] = data.across; Object.assign(born, { outcome: 'check', reason: 'But the reading in form_with_mistakes.png is not certain: it is hard to read.' }); born.values.at(-1).uncertain = 'it is hard to read'; }`);
      await set(1);
      const seen = has(await detail('Date of birth'), '"14 March 2002",""', '"Please check"', 'Not certain in the application form: 14 March 2002.');
      if (seen !== true) return seen;
      const note = has(await words('.detail.check'), 'Please check. Not certain: it is hard to read.');
      return note === true ? same([await words('#set-title'), await run(`document.querySelectorAll('.detail.check .odd').length`)].join(), '1 detail does not match.,0') : note;
    });
  },
  /* A PDF: choosing its pages, checking each alone, and turning them */
  async pdf() {
    const sheet = (name) => join(image, '..', '..', 'evaluation', 'new_final', 'data', 'handwriting', 'images', name + '.png');
    /* PNGs as pages, pixel for pixel: a PDF can hold the compressed data of an RGB PNG as it is. */
    const pdfOf = (pictures) => {
      const parts = [Buffer.from('%PDF-1.5\n')];
      const at = [];
      const add = (number, head, data) => {
        at[number] = parts.reduce((sum, part) => sum + part.length, 0);
        parts.push(Buffer.from(`${number} 0 obj\n${head}\n`), ...(data ? [Buffer.from('stream\n'), data, Buffer.from('\nendstream\n')] : []), Buffer.from('endobj\n'));
      };
      pictures.forEach((png, n) => {
        const chunks = [];
        for (let i = 8; i < png.length; i += 12 + png.readUInt32BE(i)) if (png.toString('latin1', i + 4, i + 8) === 'IDAT') chunks.push(png.subarray(i + 8, i + 8 + png.readUInt32BE(i)));
        const [width, height, data] = [png.readUInt32BE(16), png.readUInt32BE(20), Buffer.concat(chunks)];
        const [w, h, first] = [width / 2, height / 2, 3 + n * 3];
        const draw = Buffer.from(`q ${w} 0 0 ${h} 0 0 cm /P Do Q`);
        add(first, `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${w} ${h}] /Contents ${first + 1} 0 R /Resources << /XObject << /P ${first + 2} 0 R >> >> >>`);
        add(first + 1, `<< /Length ${draw.length} >>`, draw);
        add(first + 2, `<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} /BitsPerComponent 8 /ColorSpace /DeviceRGB /Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors 3 /BitsPerComponent 8 /Columns ${width} >> /Length ${data.length} >>`, data);
      });
      add(1, '<< /Type /Catalog /Pages 2 0 R >>');
      add(2, `<< /Type /Pages /Count ${pictures.length} /Kids [${pictures.map((_, n) => 3 + n * 3 + ' 0 R').join(' ')}] >>`);
      const start = parts.reduce((sum, part) => sum + part.length, 0);
      parts.push(Buffer.from(`xref\n0 ${at.length}\n0000000000 65535 f \n${[...at.keys()].slice(1).map((n) => String(at[n]).padStart(10, '0') + ' 00000 n \n').join('')}trailer\n<< /Size ${at.length} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`));
      return Buffer.concat(parts);
    };
    const saved = (name, data) => { const path = join(work, name); writeFileSync(path, data); return path; };
    const page = (name) => readFileSync(sheet(name));
    const three = saved('three pages.pdf', pdfOf([page('hand-NA01-2'), greyPicture(1000), page('hand-NC11-4')]));
    const visible_ = (selector) => run(`!document.querySelector('${selector}').hidden`);
    const idle = () => until(() => run(`!pdf.opening`), 'the PDF', 300);
    const send_ = () => run(`document.querySelector('#form').requestSubmit()`);
    await size(1440, 900);
    await check('a PDF of which only some pages were checked says so, on the result, in the chat and in the reports', async () => {
      await open();
      await choose('#file', three);
      await idle();
      await run(`[...document.querySelectorAll('#pdf-list input')].slice(1).forEach((one) => one.click())`);
      await send_();
      await until(async () => await visible('result') && await run('!state.pages.rest'), 'the page', 600);
      const top = same(await words('#result-doc'), 'three pages.pdf. 1 of 3 pages was checked.');
      if (top !== true) return top;
      await ask('Who is the treasurer?');
      const told = has(await flat('#talk'), 'No clear answer was found.', 'Only 1 of 3 pages was checked, so the answer may stand on another page.');
      if (told !== true) return told;
      await ask('Total, Marks');
      if (/another page/.test(await words('#talk > li:last-child'))) return 'said although there is an answer';
      const brief = has(await words('#talk > li:last-child'), /(^|\n)1 of 3 pages was checked\.$/);
      if (brief !== true) return brief;
      return same([JSON.parse(await run('pagesJson(reportPages())')).pages_checked, (await run('pagesCsv(reportPages())')).includes('"1 of 3 pages was checked"')].join(), '1 of 3 pages was checked,true');
    });
    /* Every page waits until the test lets it go: go_(page) or go_(page, 'fail'). window.asked has the pages in the order of the requests. */
    const gate = () => run(`(() => { const real = window.fetch; window.asked = []; window.waiting_ = {}; window.most = window.now_ = 0;
      window.fetch = async (path, options) => { if (path !== '/api/investigate' || !options.body.get('file')) return real(path, options);
        const page = Number(/page (\\d+)$/.exec(options.body.get('file').name)[1]);
        window.asked.push(page); window.now_ += 1; window.most = Math.max(window.most, window.now_);
        try {
          const how = await new Promise((go, stop) => { window.waiting_[page] = go; options.signal?.addEventListener('abort', () => stop(new DOMException('stopped', 'AbortError'))); });
          return how === 'fail' ? new Response('{"error":{"code":"reader_failed","message":"Patram could not be reached."}}', { status: 502 }) : await real(path, options);
        } finally { window.now_ -= 1; } }; })()`);
    const go_ = async (page, how = 'ok') => { await until(() => run(`Boolean(window.waiting_[${page}])`), 'the request for page ' + page, 300); await run(`{ const go = window.waiting_[${page}]; delete window.waiting_[${page}]; go(${JSON.stringify(how)}); }`); };
    const tabs = async () => (await flat('#pages')).trim();
    const begin = async () => { await open(); await gate(); await choose('#file', three); await idle(); await send_(); };
    await check('the first page opens as soon as it is checked, and the others go on one after the other', async () => {
      await begin();
      await go_(1);
      await until(() => visible('result'), 'page 1', 300);
      await until(() => run(`window.asked.length === 2`), 'the second request');
      const first = same([await tabs(), await flat('#pages-progress'), await words('#result-doc'), await run('window.asked.join()')].join(' | '), 'Page 1 1 problem Page 2 Checking... Page 3 Waiting | 1 of 3 pages checked Stop | three pages.pdf | 1,2');
      if (first !== true) return first;
      const button = same(await run(`[document.querySelector('#ask-open').getAttribute('aria-disabled'), document.querySelector('#ask-open').getAttribute('aria-label')].join()`), 'true,Ask when all pages are checked');
      if (button !== true) return button;
      await click('#ask-open');
      if (!await run(`document.querySelector('#chat').hidden`) || await run('window.asked.length') !== 2) return 'a question was possible beside another request';
      const report = has(await run('pagesCsv(reportPages())'), '"three pages.pdf, page 3"', 'Not checked yet.', '1 of 3 pages was checked');
      if (report !== true) return report;
      // Somebody reads and decides. Nothing of that moves or is lost when the next page is ready.
      await run(`document.querySelector('.finding.problem .choices .button').click()`);
      await run(`document.querySelector('.finding.problem .undo').focus(); scrollTo({ top: 60, behavior: 'instant' })`);
      const place = () => run(`[state.pages.at, document.activeElement.className, Math.round(document.querySelector('.finding.problem').getBoundingClientRect().top), Boolean(decisionOf(rowsOf('problem')[0]))].join()`);
      const before = await place();
      await go_(2);
      await until(() => run(`window.asked.length === 3`), 'the third request');
      const after = same([await place(), await tabs()].join(' | '), before + ' | Page 1 1 problem Page 2 Not read Page 3 Checking...');
      if (after !== true) return after;
      await run(`document.querySelectorAll('.page-link')[2].click()`);  // not checked yet
      if (await run('state.pages.at') !== 0) return 'a page without a result was opened';
      await run(`document.querySelectorAll('.page-link')[1].click()`);
      const turned = same(await run('state.pages.at'), 1);
      if (turned !== true) return turned;
      await run(`document.querySelectorAll('.page-link')[0].focus(); scrollTo(0, 0)`);
      const height = () => run(`Math.round(document.querySelector('#result-title').getBoundingClientRect().top)`);
      const high = await height();
      await go_(3);
      await until(() => run('!state.pages.rest'), 'the end');
      if (await height() !== high) return { high, now: await height() };
      const end = same([await tabs(), await flat('#pages-progress'), await run('state.pages.at'), await run(`[...document.querySelectorAll('.page-link')].indexOf(document.activeElement)`), await run('window.most'), await run('window.asked.join()'), await words('#ask-open .word')].join(' | '), 'Page 1 1 problem Page 2 Not read Page 3 No problem | All 3 pages checked | 1 | 0 | 1 | 1,2,3 | Ask');
      if (end !== true) return end;
      return same(await run(`Boolean(decisionOf(state.pages.list[0].findings.find((finding) => finding.outcome === 'problem' && !finding.lead)))`), true);
    });
    await check('"Stop" keeps what was checked, sends nothing more, and a page can be checked later', async () => {
      await begin();
      await go_(1);
      await until(() => run(`window.asked.length === 2`), 'the second request', 300);
      await run(`document.querySelector('#pages-stop').focus()`);
      await click('#pages-stop');
      await wait(300);
      const seen = same([await tabs(), await words('#result-doc') + '. ' + await words('#pages-progress'), await run('window.asked.join()'), await run('window.now_'), await run('document.activeElement.id')].join(' | '), 'Page 1 1 problem Page 2 Not checked. Check now Page 3 Not checked. Check now | three pages.pdf. 1 of 3 pages checked | 1,2 | 0 | result-title');
      if (seen !== true) return seen;
      const report = has(await run('pagesCsv(reportPages())'), 'You stopped before this page was checked.');
      if (report !== true) return report;
      await run(`document.querySelectorAll('.page-link')[2].click()`);
      await go_(3);
      await until(() => run('state.pages.at === 2'), 'page 3', 300);
      return has(await words('#view-result'), 'Jai Suri');
    });
    await check('if the first page fails, the next good one opens, and a later failure is named and can be tried again', async () => {
      await begin();
      await go_(1, 'fail');
      await wait(300);
      if (await visible('result')) return 'a page without a result was opened';
      await go_(2);
      await until(() => visible('result'), 'page 2', 300);
      await go_(3, 'fail');
      await until(() => run('!state.pages.rest'), 'the end', 300);
      const seen = same([await run('state.pages.at'), await tabs()].join(' | '), '1 | Page 1 Not checked. Try again Page 2 Not read Page 3 Not checked. Try again');
      if (seen !== true) return seen;
      await run(`document.querySelectorAll('.page-link')[0].click()`);
      await go_(1);
      await until(() => run('state.pages.at === 0'), 'page 1', 300);
      return same(await words('#result-title'), 'The total does not add up.');
    });
    /* Only page 3 has a problem. */
    const onlyTheLast = () => run(`(() => { const real = prepareFindings; let kept; let nth = 0; prepareFindings = (findings) => { const made = real(findings); nth += 1; if (nth === 1) kept = made; return nth === 3 ? kept : []; }; })()`);
    await check('the page with the problem comes by itself, in an unchanged order of pages, if nobody has touched the first one', async () => {
      await open(); await gate(); await onlyTheLast(); await choose('#file', three); await idle(); await send_();
      await go_(1);
      await until(() => visible('result'), 'page 1', 300);
      const first = same([await run('state.pages.at'), await run(`$('pages-found').hidden`)].join(), '0,true');
      if (first !== true) return first;
      await run('state.pages.touched = false');
      await go_(2);
      await go_(3);
      await until(() => run(`!state.pages.rest`), 'the end', 300);
      return same([await run('state.pages.at'), (await tabs()).replace(/Not read ?|No problem ?/g, ''), await run(`$('pages-found').hidden`)].join(' | '), '2 | Page 1 Page 2 Page 3 1 problem | true');
    });
    await check('who already reads or presses something stays there, and one line leads to the problem', async () => {
      await open(); await gate(); await onlyTheLast(); await choose('#file', three); await idle(); await send_();
      await go_(1);
      await until(() => visible('result'), 'page 1', 300);
      await run(`$('result-title').dispatchEvent(new Event('pointerdown', { bubbles: true }))`);
      await go_(2);
      await go_(3);
      await until(() => run(`!state.pages.rest`), 'the end', 300);
      const stays = same([await run('state.pages.at'), await words('#pages-found')].join(' | '), '0 | Go to the problem on page 3');
      if (stays !== true) return stays;
      await run(`$('pages-found').click()`);
      return same([await run('state.pages.at'), await run(`$('pages-found').hidden`)].join(), '2,true');
    });
    await check('pages checked later go to Patram one at a time, and nobody is pulled away from the page they read', async () => {
      await begin();
      await go_(1);
      await until(() => run(`window.asked.length === 2`), 'the second request', 300);
      await click('#pages-stop');
      await run(`tryPageAgain(1); tryPageAgain(2)`);
      await until(() => run(`window.asked.length === 3`), 'the page again', 300);
      const one = same(await run('window.now_'), 1);
      if (one !== true) return one;
      await run(`$('ask-open').disabled = false; state.selected = 'elsewhere'`);
      await go_(2);
      await until(() => run(`Boolean(state.pages.list[1].result)`), 'page 2', 300);
      await wait(200);
      return same(await run('state.pages.at'), 0);
    });
    await check('a new document, and the way back to the start, end the work behind', async () => {
      await begin();
      await go_(1);
      await until(() => run(`window.asked.length === 2`), 'the second request', 300);
      await click('#start-over');
      await until(() => visible('start'), 'the start screen');
      await wait(300);
      const ended = same([await run('window.asked.join()'), await run('window.now_')].join(' '), '1,2 0');
      if (ended !== true) return ended;
      await step(1);
      const again = same([await visible('result'), await tabs()].join(' | '), 'true | Page 1 1 problem Page 2 Not checked. Check now Page 3 Not checked. Check now');
      if (again !== true) return again;
      await click('#start-over');
      await until(() => visible('start'), 'the start screen');
      await sample(4);
      await wait(300);
      return same([await run('window.asked.join()'), await run(`document.querySelector('#pages').hidden && document.querySelector('#pages-progress').hidden`), await words('#result-title')].join(' | '), '1,2 | true | No problem found.');
    });
    for (const [width, height] of [[390, 844], [320, 640]]) await check(`${width}x${height}: the page fits while others are still being checked`, async () => {
      await size(width, height);
      await begin();
      await go_(1);
      await until(() => run(`window.asked.length === 2`), 'the second request', 300);
      const wide = await run('document.documentElement.scrollWidth - innerWidth');
      await click('#pages-stop');
      await size(1440, 900);
      return wide <= 0 || { wide };
    });
    await check('a PDF with one page is like an image', async () => {
      await open();
      await choose('#file', saved('one.pdf', pdfOf([page('hand-NC11-4')])));
      await idle();
      const shown = has(await words('#chosen'), 'one.pdf, page 1');
      if (shown !== true) return shown;
      await send_();
      await settled();
      const result = has(await words('#view-result'), 'Jai Suri', '2813', 'December 24, 2026');
      return result === true ? same(await run(`document.querySelector('#pages').hidden`), true) : result;
    });
    await check('several pages can be chosen, are checked alone, and say so', async () => {
      await open();
      await choose('#file', three);
      await idle();
      const card = has(await flat('#pdf-pages'), 'three pages.pdf 3 pages ·', 'KB', 'Choose pages');
      if (card !== true) return card;
      if (await run(`document.querySelector('#pdf-list').checkVisibility()`)) return 'the pages are open before anybody asked for them';
      await run(`document.querySelector('#pdf-choose').open = true`);
      const offer = has(await flat('#pdf-pages'), 'Each page is checked alone. Kasauti does not compare the pages with each other.', '3 of 3 chosen');
      if (offer !== true) return offer;
      await send_();
      await until(async () => await visible('result') && await run('!state.pages.rest'), 'the pages', 600);
      const top = same(await flat('.file-line'), 'three pages.pdf Page 1 1 problem Page 2 Not read Page 3 No problem');
      if (top !== true) return top;
      const first = has(await words('#view-result'), 'Tara Kapoor', 'The five marks make 43, but the page says 42.', 'December 24, 2026');
      if (first !== true) return first;
      await run(`document.querySelectorAll('.page-link')[1].click()`);
      const unread = has(await source() + await words('#result-title'), 'Patram has not read this document', 'could not be read');
      if (unread !== true) return unread;
      await run(`document.querySelectorAll('.page-link')[2].click()`);
      return has(await words('#view-result'), 'Jai Suri');
    });
    await check('a choice stays with its page, and the report has all pages', async () => {
      await run(`document.querySelectorAll('.page-link')[0].click()`);
      await run(`document.querySelector('.finding.open .choices button').click()`);
      await run(`document.querySelectorAll('.page-link')[2].click()`);
      const other = await run(`Object.keys(state.choices).length`);
      await run(`document.querySelectorAll('.page-link')[0].click()`);
      const kept = same([other, await run(`Boolean(decisionOf(rowsOf('problem')[0]))`)].join(), '0,true');
      if (kept !== true) return kept;
      const csv = has(await run('pagesCsv(reportPages())'), 'three pages.pdf, page 1', 'three pages.pdf, page 2', 'three pages.pdf, page 3', 'a person says that the mistake is on the paper', 'Not read by Patram', 'December 24, 2026');
      if (csv !== true) return csv;
      const json = JSON.parse(await run('pagesJson(reportPages())'));
      return same([json.pages.map((one) => one.page).join(), json.note].join(' '), '1,2,3 Each page was checked alone. The pages were not compared with each other.');
    });
    await check('a question goes to every page that was read, and stays when the page is turned', async () => {
      await run(`document.querySelectorAll('.page-link')[2].click()`);
      const { label, answer } = await run(`(({ label, answer }) => ({ label, answer }))(state.findings.find(({ status }) => status === 'accept'))`);
      posts = [];
      await ask(label);
      const asked = has(await flat('#talk'), 'Page 3 ' + answer, 'Confirmed', 'Page 2 was not read, so it was not asked.');
      if (asked !== true) return asked;
      if (posts.length !== 2) return { posts: posts.length };  // pages 1 and 3
      await click('#chat-close');
      const place = same(await run('state.pages.at'), 2);
      if (place !== true) return place;
      await run(`document.querySelectorAll('.page-link')[0].click()`);
      const other = same([await run(`document.querySelector('#chat').hidden`), await run(`document.querySelector('#ask-count').firstChild.textContent`)].join(), 'true,1');
      if (other !== true) return other;
      const list = has(await words('#view-result'), 'The five marks make 43, but the page says 42.');
      if (list !== true) return list;
      await openChat();
      return has(await flat('#talk'), label, 'Page 3 ' + answer);
    });
    await check('a choice about a value that was also asked about is kept at the page, and an undone one too', async () => {
      const at = async (index) => { await run(`document.querySelectorAll('.page-link')[${index}].click()`); };
      const total = `state.findings.find((f) => f.label === 'Total, Marks')`;
      const chosen = () => run(`(state.choices[${total}.key] || {}).value || 'none'`);
      const pick = async () => { await run(`goTo(${total}.key)`); await run(`document.querySelector('.finding.open .choices button').click()`); };
      await at(0);
      await run(`document.querySelector('.finding.open .undo').click()`);  // the choice of the check before
      const seen = [await chosen()];
      await ask('Total, Marks');
      await run(`[...document.querySelectorAll('#talk > li:last-child .link')].find((one) => one.innerText === 'Open this value').click()`);
      seen.push(await run(`${total}.key === state.selected`));
      await pick();
      seen.push(await chosen());
      await at(2);
      seen.push(await run('Object.keys(state.choices).length'));
      await at(0);
      seen.push(await chosen());
      await openChat();
      seen.push(/Checked by you/.test(await words('#talk')));
      const table = has(await run('pagesCsv(reportPages())'), '"Total, Marks","Total, Marks","42"', 'a person says that the mistake is on the paper');
      if (table !== true) return table;
      await run(`goTo(${total}.key)`);
      await run(`document.querySelector('.finding.open .undo').click()`);
      seen.push(await chosen());
      return same(seen.join(' | '), 'none | true | 42 | 0 | 42 | true | none');
    });
    await check('a question that fails does not cost the pages', async () => {
      await run(`window.before = window.fetch; window.fetch = () => Promise.resolve(new Response('{"error":{"code":"reader_failed","message":"Patram could not be reached."}}', { status: 502 }))`);
      await ask('Name');
      await run('window.fetch = window.before');
      const said = has(await words('#talk'), 'There is no answer. Patram could not be reached.');
      if (said !== true) return said;
      await click('#chat-close');
      return has(await flat('#pages') + await words('#findings'), 'Page 1', 'Page 3', 'The five marks make 43, but the page says 42.');
    });
    await check('the box of a page is on top of its picture and easy to see, ticked or not', async () => {
      const again = await run('location.href');
      for (const [width, height] of [[1440, 900], [390, 844]]) {
        await size(width, height);
        await go(again);
        await until(() => run(`document.querySelectorAll('.sample').length >= 5`), 'the start');
        await choose('#file', three);
        await idle();
        await run(`document.querySelector('#pdf-choose').open = true`);
        const look = await run(`(() => [...document.querySelectorAll('#pdf-list input')].map((box, n) => {
          if (n) box.click();
          box.scrollIntoView({ block: 'center' });
          const area = box.getBoundingClientRect();
          const style = getComputedStyle(box);
          return [document.elementFromPoint(area.x + 5, area.y + 5) === box, area.width >= 24, style.opacity, style.zIndex, style.backgroundColor, style.borderTopWidth, style.backgroundImage !== 'none'].join(' ');
        }))()`);
        const fine = same(look.join(' | '), ['true true 1 1 rgb(27, 31, 35) 3px true', ...Array(2).fill('true true 1 1 rgb(255, 255, 255) 3px false')].join(' | '));
        if (fine !== true) return { width, ...fine };
        await run(`document.querySelector('#pdf-list input').focus()`);
        await send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9 });
        const focus = await run(`(() => { const one = document.activeElement; return [one.value, getComputedStyle(one).outlineStyle, getComputedStyle(one).outlineWidth].join(' '); })()`);
        if (focus !== '2 solid 4px') return { width, focus };
      }
      await size(1440, 900);
      await send('Page.navigate', { url: 'about:blank' });
      return true;
    });
    await check('the next document has no pages left from the PDF, and Back and Forward keep them', async () => {
      await open();
      await choose('#file', three);
      await idle();
      await send_();
      await until(async () => await visible('result') && await run('!state.pages.rest'), 'the pages', 600);
      await step(-1);
      if (!await visible('start')) return 'Back did not show the start';
      await step(1);
      const back = has(await flat('#pages'), 'Page 1', 'Page 2', 'Page 3');
      if (back !== true) return back;
      await step(-1);
      await sample(1);
      return same(await run(`document.querySelector('#pages').hidden && !reportPages()`), true);
    });
    await check('one page that fails does not lose the others, and can be tried again', async () => {
      const { result: { identifier } } = await send('Page.addScriptToEvaluateOnNewDocument', { source: `{ const real = window.fetch; window.asked = 0; window.fetch = (path, options) => path === '/api/investigate' && ++window.asked === 1 ? Promise.resolve(new Response('{"error":{"code":"reader_failed","message":"Patram could not be reached."}}', { status: 502 })) : real(path, options); }` });
      await open();
      await choose('#file', three);
      await idle();
      await send_();
      await until(async () => await visible('result') && await run('!state.pages.rest'), 'the pages', 600);
      const failed = has(await flat('#pages') + await run('pagesCsv(reportPages())'), 'Page 1 Not checked. Try again', '"Not checked"', 'Patram could not be reached.');
      await run(`document.querySelectorAll('.page-link')[0].click()`);
      await until(() => run(`document.querySelector('#view-result').innerText.includes('Tara Kapoor')`), 'the page', 300);
      await send('Page.removeScriptToEvaluateOnNewDocument', { identifier });
      return failed;
    });
    await check('no page, more than six pages, and a PDF beside another file are refused with a reason', async () => {
      await open();
      await choose('#file', saved('eight.pdf', pdfOf(Array(8).fill(greyPicture(1000)))));
      await idle();
      const told = has(await flat('#pdf-pages'), '8 pages ·', '6 of 8 pages will be checked. Choose pages');
      if (told !== true) return told;
      await run(`document.querySelector('#pdf-choose').open = true`);
      const eight = same([await words('#pdf-count'), await run(`[...document.querySelectorAll('#pdf-list input')].map((one) => +one.checked + (one.disabled ? 'x' : '')).join()`)].join(' '), '6 of 8 chosen. Up to 6 at a time. 1,1,1,1,1,1,0x,0x');
      if (eight !== true) return eight;
      await run(`document.querySelectorAll('#pdf-list input:checked').forEach((one) => one.click())`);
      await send_();
      const none = has(await words('#form-error'), 'Choose at least one page');
      if (none !== true) return none;
      await chooseAll([three, sheet('hand-NC11-4')]);
      return has(await words('#form-error'), 'Choose a PDF by itself');
    });
    for (const [width, height] of [[1440, 900], [390, 844]]) await check(`${width}x${height}: one click puts our rent agreement into the upload box, and both mistakes are named`, async () => {
      await size(width, height);
      await open();
      await until(() => visible_('#try'), 'the offer');
      const offer = await (async () => { await click('#show-samples'); return has(await flat('#samples'), 'Made-up documents.', 'and so are Patram’s answers for the rent agreement', 'Rent agreement, two mistakes PDF, 2 pages.', 'Rent agreement, correct'); })();
      if (offer !== true) return offer;
      await run(`document.querySelector('#try [data-id=rent_two_mistakes]').click()`);
      await until(() => run(`!document.querySelector('#pdf-pages').hidden`), 'the pages to choose');
      const chooser = has(await flat('#pdf-pages'), 'rent_two_mistakes.pdf 2 pages ·', 'Choose pages');
      if (chooser !== true) return chooser;
      await until(() => run(`(() => { const box = document.querySelector('#pdf-name').getBoundingClientRect(); return box.top >= 0 && box.bottom <= innerHeight && document.documentElement.scrollWidth <= innerWidth; })()`), 'the chooser on the screen');
      if (await run(`document.querySelector('#form [type=submit]').getBoundingClientRect().top - document.querySelector('#drop').getBoundingClientRect().bottom`) > 40) return 'something stands between the pages and the button';
      await send_();
      await until(async () => await visible('result') && await run('!state.pages.rest'), 'the pages', 600);
      const first = has(await flat('#view-result'), 'rent_two_mistakes.pdf', 'Page 1 1 problem', 'Page 2 1 problem', '31 December 2026', '1 February 2027', 'December 24, 2026');
      if (first !== true) return first;
      await run(`document.querySelectorAll('.page-link')[1].click()`);
      const second = has(await flat('#view-result'), '67,200', '76,200');
      if (second !== true) return second;
      return same(await run('document.documentElement.scrollWidth <= innerWidth'), true);
    });
    /* The rent agreement: the tenant and the total stand on one page only, the deposit and the notice period on both. */
    const rent = join(image, '..', '..', 'evaluation', 'rent_demo', 'documents', 'rent_two_mistakes.pdf');
    const openRent = async () => {
      await open();
      await choose('#file', rent);
      await idle();
      await send_();
      await until(async () => await visible('result') && await run('!state.pages.rest'), 'the pages', 600);
    };
    const last = () => run(`document.querySelector('#talk').lastElementChild.innerText.replace(/\\s+/g, ' ')`);
    /* Which page is on the left, and how many rings are round the chosen answer there. */
    const left = () => run(`[state.pages.at + 1, document.querySelectorAll('.ring.now, .ring.own').length, document.querySelector('#page-img').getAttribute('src') === state.pages.list[state.pages.at].request.image].join()`);
    /* Changes the answers to questions only. page: 1 or 2. */
    const changeAnswers = (change) => run(`(() => { window.before ||= window.fetch; window.fetch = async (path, options) => {
      if (path !== '/api/investigate' || !options.body.get('question')) return window.before(path, options);
      return (${change})(Number(/page (\\d+)$/.exec(options.body.get('file').name)[1]), () => window.before(path, options), options);
    }; })()`);
    await check('one talk about the whole PDF: found on page 1 only, on page 2 only, on both, and nowhere', async () => {
      await size(1440, 900);
      await openRent();
      await openChat();
      const title = same(await words('#chat-title'), 'Ask about this document');
      if (title !== true) return title;
      const offered = await run(`[...document.querySelectorAll('#ask-known button')].map((one) => one.innerText)`);
      const chips = same([offered.slice(0, 2).join('+'), offered.length <= 5, new Set(offered).size === offered.length].join(), 'Start date+Total,true,true');  // the problems of both pages first
      if (chips !== true) return chips;
      const seen = [];
      for (const question of ['Tenant', 'Total', 'Security deposit', 'Notice period', 'Is a pet allowed?']) { await ask(question); seen.push([question, await last(), await left(), await run(`document.querySelector('#talk').lastElementChild.querySelectorAll('.hit').length`)]); }
      const wanted = [[/Page 1 Mr\. Nikhil Borwal .*Not found on page 2\.$/, '1,1,true', 1], [/Page 2 67,200 Review\. Problem .*Not found on page 1\.$/, '2,1,true', 1], [/Page 1 Rs\. 49,500\/- .*Page 2 49,500 /, '1,1,true', 2], [/Page 1 30 days .*Page 2 30 days /, '1,1,true', 2],
        [/^Kasauti No clear answer was found\./, null, 0]];
      const wrong = seen.find(([, said, place, hits], n) => !wanted[n][0].test(said) || (wanted[n][1] && place !== wanted[n][1]) || hits !== wanted[n][2] || /Different|Not found on page 1.*Not found on page 1/.test(said));
      if (wrong) return { wrong };
      return same([(seen[4][1].match(/No clear answer/g) || []).length, await run(`document.querySelector('#ask-count').firstChild.textContent`)].join(), '1,5');
    });
    await check('another answer brings its page to the left, closing returns to the page that was there, and "Open this value" turns to the page', async () => {
      await run(`[...document.querySelectorAll('.where')].filter((one) => one.innerText === 'Page 2')[1].click()`);
      await wait(200);
      const second = same(await left(), '2,1,true');
      if (second !== true) return second;
      await click('#chat-close');
      const back = same([await run('state.pages.at'), await run(`document.querySelector('.page-link[aria-current]').innerText.slice(0, 6)`), /The dates do not fit|“Start date” is 1 February 2027/.test(await words('#findings'))].join(), '0,Page 1,true');
      if (back !== true) return back;
      await openChat();
      await run(`[...document.querySelectorAll('.hit')].find((hit) => /67,200/.test(hit.innerText)).querySelector('.link').click()`);
      const opened_ = same([await run('state.pages.at'), await run(`document.querySelector('#chat').hidden`), await run('findingByKey(state.selected).label')].join(), '1,true,Total');
      return opened_ === true ? has(await words('#findings'), 'The figures say 67,200, but the words mean 76,200.') : opened_;
    });
    await check('the report has every question with the answer of each page', async () => {
      const table = has(await run('pagesCsv(reportPages())'), /page 1","","Security deposit","Security deposit","Rs\. 49,500\/-"/, /page 2","","Security deposit","Security deposit","49,500"/, '"Is a pet allowed?"');
      if (table !== true) return table;
      const data = JSON.parse(await run('pagesJson(reportPages())'));
      return same(data.pages.map(({ questions }) => questions.map(({ question }) => question).join('+')).join(' | '), Array(2).fill('Tenant+Total+Security deposit+Notice period+Is a pet allowed?').join(' | '));
    });
    await check('if two pages differ, both are shown and nobody is called right', async () => {
      await changeAnswers(`async (page, send) => { const reply = await send(); if (page === 1) return reply; const data = await reply.json(); data.findings[0].answer = '59,500'; return new Response(JSON.stringify(data), { status: 200 }); }`);
      await ask('Security deposit');
      const said = await last();
      await run('window.fetch = window.before');
      if (/right|wrong|correct/i.test(said)) return { said };
      const both = has(said, 'Page 1 Rs. 49,500/-', 'Page 2 59,500', 'Different on page 1 and page 2.');
      return both === true ? same(await run('state.pages.questions.length'), 5) : both;  // asked again, it takes the place of the old one
    });
    await check('a page that fails is named, and the answer of the other page stays', async () => {
      await changeAnswers(`(page, send) => page === 2 ? new Response('{"error":{"code":"reader_failed","message":"Patram could not be reached."}}', { status: 502 }) : send()`);
      await ask('Monthly rent');
      await run('window.fetch = window.before');
      const said = has(await last(), 'Page 1 Rs. 16,500/-', 'Page 2 gave no answer. Patram could not be reached.');
      if (said !== true) return said;
      if (/Not found/.test(await last())) return 'a page that failed is called empty';
      const row = has(await run('pagesCsv(reportPages())'), /page 2","","Monthly rent","","","","","Not checked".*"Patram could not be reached\."/);
      return row === true ? same(await run(`JSON.parse(pagesJson(reportPages())).pages[1].questions.pop().not_checked`), 'Patram could not be reached.') : row;
    });
    await check('Stop ends the question on every page, and nothing is counted', async () => {
      await changeAnswers(`(page, send, options) => { window.running = (window.running || 0) + 1; return new Promise((done, stop) => options.signal.addEventListener('abort', () => { window.running -= 1; stop(new DOMException('stopped', 'AbortError')); })); }`);
      await openChat();
      await fill('#ask-question', 'Owner', '#ask-send');
      await until(() => run('window.running === 2'), 'both pages');
      const looking = has(await last(), 'Looking on 2 pages');
      await click('#ask-send');
      await until(() => run(`!state.controller`), 'the stop');
      await run('window.fetch = window.before');
      if (looking !== true) return looking;
      return same([await run('window.running'), await run('state.pages.questions.length'), await run(`document.querySelector('#ask-question').value`), await last()].join(' | '), '0 | 6 | Owner | Kasauti Stopped. There is no answer.');
    });
    /* Answers a free question on both pages with accepted values. each: { 1: [label, value, more], 2: ... } */
    const answerFree = (each) => changeAnswers(`async (page, send, options) => { const free = options.body.get('question'); options.body.set('question', 'Security deposit'); const data = await (await send()).json(); delete data.patrams_words;
      const [label, answer, more] = ${JSON.stringify(each)}[page]; const [one] = data.findings; data.question = free;
      Object.assign(one, { label, answer, status: 'accept', outcome: 'accepted', independently_checked: true, suggestion: null, conflict: null, cause: null, action: null, field_keys: ['x'] }, more);
      return new Response(JSON.stringify(data), { status: 200 }); }`);
    const hitsNow = () => run(`[...document.querySelector('#talk').lastElementChild.querySelectorAll('.hit')].map((hit) => [hit.querySelector('.value').innerText, hit.querySelector('.under')?.innerText || '-', hit.querySelector('.status').innerText.replace(/\\s+/g, ' '), hit.querySelector('.status').classList.contains('confirmed') ? 'gold' : 'plain'].join(' / ')).join(' | ')`);
    const partOfSum = { status: 'review', outcome: 'problem', cause: 'problem_1', reason: '10 + 20 = 30, but the total says 40.', conflict: { left_label: 'Parts added up', left: '30', right_label: 'Total', right: '40' },
      steps: [['check_logic', 'disagrees', '10 + 20 = 30, but the total says 40.', false], ['second_reader', 'agrees', 'An outside reader also reads 20 there.', true], ['zoom_in', 'agrees', 'A close-up also says 20.', false]].map(([tool, result, detail, confirms]) => ({ tool, result, detail, confirms, source: 'document' })) };
    await check('free question, different answers: nothing is confirmed or picked out, every value has its label, and one line says so first', async () => {
      await answerFree({ 1: ['Contract price', 'Rs. 4,86,000'], 2: ['Bathroom finished', '20', partOfSum] });
      await ask('How much do I pay once the bathroom is done?');
      const seen = same(await hitsNow(), 'Rs. 4,86,000 / Under “Contract price” / Review. Please check / plain | 20 / Under “Bathroom finished” / Review. Read correctly, but a sum in its table does not fit. / plain');
      if (seen !== true) return seen;
      await size(390, 844);
      const cut = await run(`[...document.querySelectorAll('.hit .status')].filter((one) => { const words = document.createRange(); words.selectNodeContents(one.lastChild); return words.getBoundingClientRect().right > innerWidth - 10; }).length`);
      await size(1440, 900);
      if (cut) return { cut };
      const said = await last();
      if (!/^Patram The pages give different answers\. Check which one fits your question\. Page 1 /.test(said) || /Confirmed|Accept/.test(said) || /Confirmed|Accept/.test(await words('#live')) || await run('state.selected')) return { said, live: await words('#live') };
      const rows = (await run('pagesCsv(reportPages())')).split('\r\n').filter((row) => row.includes('How much do I pay once'));
      const table = has(rows[0], '"Contract price","Rs. 4,86,000","","Review","Read correctly. The pages give different answers. Check which one fits the question"', /"Accept"$/);
      if (table !== true) return table;
      const other = has(rows.find((row) => row.includes('Bathroom finished')), '"Review","Read correctly, but a sum in its table does not fit. The pages give different answers.');
      if (other !== true) return other;
      const [one, two] = JSON.parse(await run('pagesJson(reportPages())')).pages.map(({ questions }) => questions.find(({ question }) => /bathroom/.test(question)));
      return same([one.findings[0].status, one.findings[0].outcome, one.findings[0].independently_checked, one.findings[0].different_answers, one.findings[0].engine.status, two.findings[0].outcome, /Accept|accepted|passed|No problem/i.test(one.summary)].join(), 'review,read_correctly,false,true,accept,problem,false');
    });
    await check('free question, one answer: "Read correctly" with its label, never "Confirmed", on the screen and in the reports', async () => {
      await answerFree({ 1: ['Tenancy fee', '1,850'], 2: ['Total amount', 'Rs. 1,850/-'] });
      await ask('How much money is it?');
      const seen = same(await hitsNow(), '1,850 / Under “Tenancy fee” / Review. Read correctly / gold | Rs. 1,850/- / Under “Total amount” / Review. Read correctly / gold');
      if (seen !== true) return seen;
      if (/Confirmed|Accept|different/i.test(await last())) return await last();
      const table = has(await run('pagesCsv(reportPages())'), '"Tenancy fee","1,850","","Review","Read correctly. Not checked: whether it answers the question"');
      if (table !== true) return table;
      const { status, outcome, engine } = JSON.parse(await run('pagesJson(reportPages())')).pages[0].questions.find(({ question }) => question === 'How much money is it?').findings[0];
      return same([status, outcome, engine.status, engine.outcome].join(), 'review,read_correctly,accept,accepted');
    });
    await check('an answer without a label of its own is not confirmed, although it is listed under the question', async () => {
      await answerFree({ 1: ['Where is it?', 'Hall 2', { field_keys: ['asked_question'] }], 2: ['Where is it?', 'Hall 2', { field_keys: ['asked_question'] }] });
      await ask('Where is it?');
      return has(await hitsNow(), /^Hall 2 \/ It has no known label on the page\. \/ Review\. Read correctly \/ gold/);
    });
    await check('if the question is the label of the value, in English or Hindi, it stays confirmed, and different pages are named', async () => {
      await answerFree({ 1: ['Contract price:', 'Rs. 10'], 2: ['contract  price', '20'] });
      await ask('Contract Price?');
      const seen = same(await hitsNow(), 'Rs. 10 / - / Accept. Confirmed / gold | 20 / - / Accept. Confirmed / gold');
      if (seen !== true) return seen;
      const line = has(await last(), 'Different on page 1 and page 2.');
      if (line !== true) return line;
      const table = has(await run('pagesCsv(reportPages())'), '"Contract price:","Rs. 10","","Accept","Passed"');
      if (table !== true) return table;
      await answerFree({ 1: ['रसोई का काम', '1,85,000'], 2: ['रसोई का काम', '1,85,000'] });
      await ask('रसोई का काम?');
      const hindi = has(await hitsNow(), /^1,85,000 \/ - \/ Accept\. Confirmed \/ gold/);
      if (hindi !== true) return hindi;
      // The label of one page only, and another value elsewhere: then it is not certain which one was meant.
      await answerFree({ 1: ['Contract price', 'Rs. 10'], 2: ['Next service', '20'] });
      await ask('Contract price');
      return same(await hitsNow(), 'Rs. 10 / Under “Contract price” / Review. Please check / plain | 20 / Under “Next service” / Review. Please check / plain');
    });
    await check('a total that does not fit, or a value that was read only once, stays a "Problem"', async () => {
      await answerFree({ 1: ['Total', '40', partOfSum], 2: ['Bathroom', '20', { ...partOfSum, steps: partOfSum.steps.slice(0, 2) }] });
      await ask('What does it cost?');
      const seen = same(await hitsNow(), '40 / Under “Total” / Review. Problem / plain | 20 / Under “Bathroom” / Review. Problem / plain');
      await run('window.fetch = window.before');
      return seen;
    });
    await check('the other two are offered too, and the misread address waits for a person', async () => {
      await size(1440, 900);
      await open();
      await until(() => visible_('#try'), 'the offer');
      await run(`document.querySelector('#try [data-id=rent_correct]').click()`);
      await until(() => run(`document.querySelector('#pdf-name').innerText.includes('rent_correct.pdf')`), 'the correct PDF');
      await run(`document.querySelector('#try [data-id=rent_photo]').click()`);
      await until(() => run(`document.querySelector('#chosen-name').innerText === 'rent_photo.jpg'`), 'the photo');
      await send_();
      await settled();
      const address = await run(`JSON.stringify(state.findings.filter((f) => text(f.answer).includes('Navaon Khurd')).map((f) => [f.status, statusWords(f)]))`);
      return address.startsWith('[["review"') || { address };
    });
    await check('files that cannot be opened say why, and the form stays usable', async () => {
      await open();
      for (const [name, data, reason] of [['named.pdf', Buffer.from('only words'), 'This file is not a PDF, although it may be named so.'], ['damaged.pdf', pdfOf([page('hand-NC11-4')]).subarray(0, 900), 'may be damaged'], ['empty.pdf', Buffer.alloc(0), 'is empty']]) {
        await choose('#file', saved(name, data));
        await idle();
        const said = has(await words('#form-error'), name, reason);
        if (said !== true) return said;
      }
      return same(await run(`!document.querySelector('#drop-empty').hidden && document.querySelector('#pdf-opening').hidden && document.querySelector('#form-error').textContent.includes('empty.pdf')`), true);
    });
    for (const [width, height] of [[1440, 900], [390, 844], [320, 480]]) await check(`${width}x${height}: the pages to choose and the pages of the result fit`, async () => {
      await size(width, height);
      await open();
      await choose('#file', saved('a_very_long_name_'.repeat(8) + '.pdf', pdfOf([page('hand-NA01-2'), greyPicture(1000)])));
      await idle();
      const wide = () => run('document.documentElement.scrollWidth - innerWidth');
      const chosen = await wide();
      await send_();
      await until(async () => await visible('result') && await run('!state.pages.rest'), 'the pages', 600);
      const seen = [chosen, await wide()];
      return seen.every((one) => one <= 0) || { seen };
    });
  },
  /* The page for the judges. Its numbers must be those of results.json. */
  async results() {
    const page = async (width, height) => {
      await size(width, height);
      await go(address + 'results.html');
      await until(() => run(`document.readyState === 'complete' && !document.querySelector('#results').hidden`), 'the results');
    };
    const { test, receipts } = await (await fetch(address + 'results.json')).json();
    const { all, printed, handwriting, new_layouts: fresh } = test.groups;
    const figure = (n) => n.toLocaleString('en-US');
    const of = (part) => `${figure(part.count ?? part.misread)} of ${figure(part.of)}`;
    const flat = async (selector) => (await words(selector)).replace(/\s+/g, ' ');
    /* What stands on the page before anything is opened. */
    const open_ = async (selector) => (await words(selector)).replace(/\s+/g, ' ');
    const inside = (selector) => run(`document.querySelector(${JSON.stringify(selector)}).textContent`);
    const pct = (part) => { const n = part * 100; return (n > 0 && n < 10 ? n.toFixed(1) : Math.round(n)) + '%'; };
    await check('the first screen: how many were misread, how many of them accepted, and the count without the typed file', async () => {
      await page(1440, 900);
      const said = has(await open_('.headline'), `Patram misread ${of(all.misread.patram_alone)} values. Kasauti accepted ${all.misread.kasauti.misread || 'none'} of these ${test.misreadings.length}.`, `Tested once, on ${test.pages} new pages`,
        `Without it, Kasauti accepted ${test.without_typed_file.sets.all.misread} of the ${test.misreadings.length} misread values`, `The ${test.without_typed_file.pages_with_a_file.handwritten_sheets} handwritten sheets and ${test.without_typed_file.pages_with_a_file.printed} printed mark sheets`);
      if (said !== true) return said;
      for (const [width, height] of [[1440, 900], [390, 844]]) {
        await page(width, height);
        if (!await run(`document.querySelector('#headline-file').getBoundingClientRect().bottom <= innerHeight`)) return { width, below: 'the count without the typed file' };
      }
      await page(1440, 900);
      return run(`document.querySelector('#price-notes').getBoundingClientRect().bottom <= innerHeight`);
    });
    await check('the price is shown as data: accepted, to a person, and misread among the accepted', async () => has(await open_('#price'), pct(all.accepted.share), `${of(all.accepted)} labelled values`, pct(1 - all.accepted.share), `go to a person ${figure(all.accepted.of - all.accepted.count)} of ${figure(all.accepted.of)}`,
      `${all.misread.kasauti.misread} misread among the accepted`, `of ${figure(all.misread.kasauti.of)} accepted values`, `held back ${figure(all.misread.patram_alone.of - all.misread.kasauti.of)}`, `${figure(all.misread.patram_alone.of - all.misread.kasauti.of - test.misreadings.length + all.misread.kasauti.misread)} of those were read rightly`,
      'None in this test does not mean never.', `on up to ${pct(all.misread.kasauti.pages_up_to95)} of pages like these`, `on ${all.misread.kasauti.pages} pages`, 'accepted only when Patram reads it the same way twice'));
    await check('the weak side is said openly, in numbers as large as the others', async () => {
      const said = has(await open_('#weak'), `${of(fresh.named)} planted mistakes named on page layouts it has never seen`, `built with: ${of(test.groups.known_layouts.named)}`, `${test.wrong_totals.length} of ${all.wrong_totals_accepted.of} wrong totals accepted without noticing`, `${of(all.false_alarms)} correct pages got a false “problem”`,
        `it named ${of(all.named)} planted mistakes`, `missed the other ${all.named.of - all.named.count}`, 'a page without a warning can still have a mistake');
      return said === true ? run(`document.querySelectorAll('#weak-figures .big').length === 3 && parseFloat(getComputedStyle(document.querySelector('#weak-figures .big')).fontSize) >= 36`) : said;
    });
    await check('both methods stand side by side with their own numbers, and every misread value is listed', async () => {
      const cell = (part) => (part.misread ? of(part) : `none of ${figure(part.of)}`);
      const rows = await run(`[...document.querySelectorAll('#misread-table tbody tr')].map((row) => [...row.querySelectorAll('td')].map((one) => one.innerText))`);
      const wrong = [all.misread, { patram_alone: all.misread.patram_alone, kasauti: test.without_typed_file.sets.all }, printed.misread, handwriting.misread, test.written_by_hand].findIndex((pair, n) => !rows[n][0].startsWith(cell(pair.patram_alone)) || !rows[n][1].startsWith(cell(pair.kasauti)));
      if (wrong !== -1) return { wrong, rows };
      const listed = await run(`[...document.querySelectorAll('#every tbody tr')].map((row) => row.textContent)`);
      return test.misreadings.every((one, n) => [one.page, one.page_says, one.read].every((part) => listed[n].includes(part)) && listed[n].includes('Accepted without the typed file') === (one.kasauti_without_typed_file === 'accept' && one.kasauti !== 'accept')) && listed.length === test.misreadings.length || { listed };
    });
    await check('the limits stand on the page without opening anything', async () => has(await open_('#results'), 'None in this test does not mean never', 'We counted this after the test, partly by hand', `${test.misreadings.filter((one) => one.hard_for_a_person).length} of the ${test.misreadings.length} misread values are hard to read for a person too`,
      'We made the pages and planted the mistakes ourselves, and the maker knew how Kasauti works.', 'the sheets are not real exam sheets', 'Real paper has more surprises', 'more common here than in real life', 'not a test result', `between ${pct(all.misread.patram_alone.interval95[0])} and ${pct(all.misread.patram_alone.interval95[1])} of the values`));
    await check('the old numbers of the scorer are not on the page', async () => {
      const seen = await run(`document.querySelector('#results').textContent`);
      const bad = /surely wrong|worst case|1,918|1,050|5\.0%/i.exec(seen);
      return bad ? { bad: bad[0] } : has(seen, 'not in the plan we fixed before the test', `${test.kinds.heading.patram_alone} headings`, `accepted ${test.kinds.heading.kasauti} of them`);
    });
    await check('the details have the numbers of the file: both test sets, the digits by hand, and every wrong total', async () => {
      const sets_ = await run(`[...document.querySelectorAll('#sets tbody tr')].map((row) => [...row.querySelectorAll('td')].map((one) => one.textContent))`);
      const wanted = [printed, handwriting].map((group) => [String(group.pages), of(group.misread.patram_alone), group.misread.kasauti.misread ? of(group.misread.kasauti) : `none of ${figure(group.misread.kasauti.of)}`, `${of(group.accepted)} (${pct(group.accepted.share)})`, of(group.named), of(group.false_alarms)]);
      const both = same(JSON.stringify(sets_), JSON.stringify(wanted[0].map((one, n) => [one, wanted[1][n]])));
      if (both !== true) return both;
      const { written_by_hand: hand } = test;
      const byHand = has(await inside('#sets'), `Patram misread ${of(hand.patram_alone)} numbers written by hand`, `left out ${hand.not_returned} more`, `accepted ${hand.kasauti.of} of the ${hand.numbers}`,
        `Without it, Kasauti accepted ${test.misreadings.filter((one) => one.written_by_hand && one.kasauti_without_typed_file === 'accept').length} of these ${hand.patram_alone.misread} misread numbers`);
      return byHand === true ? has(await inside('#wrong'), ...test.wrong_totals.flatMap(({ page: id, mistake }) => [id, mistake])) : byHand;
    });
    await check('the receipts are called practice, not a result of the new test, before and after opening', async () => {
      const closed = has(await words('#receipts summary'), 'practice, not a test result');
      return closed === true ? has(await inside('#receipts'), 'Not in the new test. Practice numbers only.', 'So this is not a test result', of(receipts.not_the_answer), of(receipts.accepted), of(receipts.false_alarms), `${receipts.not_judged} more accepted values`) : closed;
    });
    await check('the command can be copied, also where the browser does not allow it', async () => {
      await run(`Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (words) => { window.copied = words; } } })`);
      await click('#copy');
      await wait(100);
      const first = same([await run('window.copied'), await words('#copy')].join(' | '), './results.sh --new-only | Copied');
      if (first !== true) return first;
      await run(`Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: () => Promise.reject(new Error('no')) } })`);
      await click('#copy');
      await wait(100);
      return same([await run('getSelection().toString()'), await words('#copy')].join(' | '), './results.sh --new-only | Marked');
    });
    await check('without the file there are no numbers, and one way on', async () => {
      const { result: { identifier } } = await send('Page.addScriptToEvaluateOnNewDocument', { source: `window.fetch = () => Promise.reject(new TypeError('offline'));` });
      await go(address + 'results.html');
      await until(() => run(`!document.querySelector('#waiting-again').hidden`), 'the message');
      const seen = same([await words('#waiting-title'), await run(`document.querySelector('#results').checkVisibility()`), /\d/.test(await words('#main'))].join(), 'The results could not be loaded.,false,false');
      await send('Page.removeScriptToEvaluateOnNewDocument', { identifier });
      return seen;
    });
    for (const [width, height] of [[1920, 1080], [1440, 900], [720, 450], [390, 844], [320, 640]]) {
      await check(`${width}x${height}: the results fit, with every list open`, async () => {
        await page(width, height);
        await run(`document.querySelectorAll('#results details').forEach((one) => { one.open = true; })`);
        const seen = await run(`({ wide: document.documentElement.scrollWidth - innerWidth, table: document.querySelector('#misread-table').scrollWidth - document.querySelector('#misread-table').clientWidth })`);
        return (seen.wide <= 0 && seen.table <= 0) || seen;
      });
    }
  },
  /* The Hindi intro: once in a visit, never in the way. */
  async intro() {
    await size(1366, 768);
    await send('Page.removeScriptToEvaluateOnNewDocument', { identifier: noIntro });
    const plays = `document.documentElement.classList.contains('intro')`;
    const visit = async () => {
      await go(address);
      await until(() => run(`document.readyState === 'complete'`), 'the page');
      await run(`sessionStorage.removeItem('kasauti-intro')`);
      await go(address);
      await until(() => run(plays), 'the intro');
    };
    const gold = `(() => { const c = document.getElementById('intro-front'); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
      let n = 0; for (let i = 0; i < d.length; i += 16) n += d[i + 3] > 200 && d[i] > 150 && d[i + 2] < 130; return n > 500; })()`;
    await check('gold writes the word, then the page is there by itself', async () => {
      await visit();
      await until(() => run(gold), 'the gold');
      await until(() => run(`!(${plays}) && getComputedStyle(document.getElementById('intro')).display === 'none'`), 'the end of the intro');
      return true;
    });
    await check('it is not shown a second time in the same visit', async () => {
      await go(address);
      await until(() => run(`document.readyState === 'complete'`), 'the page');
      return same(await run(plays), false);
    });
    await check('a click skips it and presses nothing below it', async () => {
      await visit();
      await until(() => run(`Boolean(document.querySelector('#home-links [href="results.html"]'))`), 'the link');
      const [x, y] = await run(`(() => { const b = document.querySelector('#home-links [href="results.html"]').getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; })()`);
      for (const type of ['mousePressed', 'mouseReleased']) await send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 });
      await wait(300);
      return same(await run(`[${plays}, location.pathname].join()`), 'false,/');
    });
    await check('a key skips it', async () => {
      await visit();
      for (const type of ['keyDown', 'keyUp']) await send('Input.dispatchKeyEvent', { type, key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 });
      return same(await run(plays), false);
    });
    await check('it is not shown to people who want less movement', async () => {
      await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] });
      await go(address);
      await until(() => run(`document.readyState === 'complete'`), 'the page');
      await run(`sessionStorage.removeItem('kasauti-intro')`);
      await go(address);
      await until(() => run(`document.readyState === 'complete'`), 'the page');
      return same(await run(plays), false);
    });
  },
  /* Every kind of problem in plain words, and what a person says about it */
  async problems() {
    await size(1440, 900);
    const block = (inner) => flat('.finding.problem.open ' + inner);
    const press = (words_) => run(`(() => { const button = [...document.querySelectorAll('.finding.problem.open .check button')].find((one) => one.innerText === ${JSON.stringify(words_)}); if (!button) throw new Error('no button: ' + ${JSON.stringify(words_)}); button.click(); })()`);
    const fill_ = (row, value) => run(`(() => { const input = document.querySelectorAll('.finding.problem.open .sum-row input')[${row}]; input.value = ${JSON.stringify(value)}; input.dispatchEvent(new Event('input')); })()`);
    const rows = () => run(`[...document.querySelectorAll('.finding.problem.open .sum-row')].map((row) => row.innerText.replace(/\\s+/g, ' ')).join(' | ')`);
    await check('a sum: the headline names it, the values stand as a column, and only the total is red', async () => {
      await open();
      await sample('test_wrong_total');
      const said = same([await words('#result-title'), await block('.problem-sentence'), await rows()].join(' // '), 'The total does not add up. // The five marks make 43, but the page says 42. // Question 1 3 | Question 2 4 | Question 3 5 | Question 4 20 | Question 5 11 | Added up 43 | !Total on the page 42 | Difference 1');
      if (said !== true) return said;
      const rings = same(await run(`[document.querySelectorAll('.ring.problem').length, document.querySelectorAll('.ring.part').length, document.querySelectorAll('.finding.problem .sum-row.red').length].join()`), '1,5,1');
      if (rings !== true) return rings;
      const note = has(await block('.problem-note'), 'One of the marks may be wrong too.');
      if (note !== true) return note;
      await run(`document.querySelectorAll('.finding.problem .sum-row')[2].click()`);
      return same(await run(`[findingByKey(state.selected).label, document.querySelectorAll('.sum-piece .cutting').length, document.querySelector('.ring.now').dataset.key === state.selected, document.activeElement.getAttribute('aria-pressed')].join()`), 'Question 3, Marks,1,true,true');
    });
    await check('"On the paper" says what to do next, and Undo takes it back', async () => {
      const asked = same([await block('.asks'), await run(`[...document.querySelectorAll('.finding.problem.open .choices button')].map((one) => one.innerText).join('/')`)].join(' '), 'Where is the mistake? On the paper/Patram misread a number/Nothing is wrong');
      if (asked !== true) return asked;
      await press('On the paper');
      const told = has(await block('.decided') + await words('#live'), 'The mistake is on the paper. Ask for a corrected one. If the marks are right, the total should be 43. Your decision.');
      if (told !== true) return told;
      const { problems: [one], findings } = JSON.parse(await run('reportJson()'));
      const report = same([one.problem, one.explanation, one.decision.said_by, one.decision.where_is_the_mistake, one.decision.result, findings.find(({ label }) => label === 'Total, Marks').status].join(' | '),
        'The total does not add up. | The five marks make 43, but the page says 42. | a person, not confirmed by Kasauti | on the paper | The mistake is on the paper. Ask for a corrected one. If the marks are right, the total should be 43. | review');
      if (report !== true) return report;
      await press('Undo');
      return same([await run('Object.keys(state.choices).length'), JSON.parse(await run('reportJson()')).problems[0].decision].join(), '0,');
    });
    await check('"Patram misread a number": several values can be corrected, it is calculated again, and it stays the word of the person', async () => {
      const engine = () => run('JSON.stringify([state.result, state.findings.map(statusWords)])');
      const before = await engine();
      posts = [];
      await press('Patram misread a number');
      if (await run(`document.activeElement.value`) !== '42') return 'the total is not chosen first';
      await press('Check again');
      const same_ = has(await block('.typing-error'), 'Change the value that was misread first.');
      if (same_ !== true) return same_;
      await fill_(0, '4a');
      await press('Check again');
      const bad = has(await block('.typing-error'), 'Type a number, such as 5,60,000.');
      if (bad !== true) return bad;
      await fill_(0, '4');
      await press('Check again');
      const still = has(await block('.decided'), 'It still does not add up: the marks make 44, but the total says 42.');
      if (still !== true) return still;
      const colours = () => run(`[document.querySelectorAll('.ring.problem').length, document.querySelectorAll('.ring.yours').length, document.querySelectorAll('.finding.problem .sum-row.red').length].join()`);
      const red = same(await colours(), '1,0,1');  // it still does not fit
      if (red !== true) return red;
      await press('Undo');
      await press('Patram misread a number');
      await fill_(0, '4');
      await fill_(5, '44');
      await press('Check again');
      const fits = has(await block('.decided') + ' ' + await rows(), 'With your correction it adds up.', 'Corrected by you. It is your word, and Kasauti did not confirm it.', 'Question 1 3 4', 'Added up 44', '| Total on the page 42 44');
      if (fits !== true) return fits;
      const calm = same(await colours(), '0,1,0');
      if (calm !== true) return calm;
      const line = await run(`(() => { const [box, undo] = ['.decided .yours', '.undo'].map((one) => document.querySelector('.finding.problem ' + one).getBoundingClientRect()); return Math.abs((box.top + box.bottom) / 2 - (undo.top + undo.bottom) / 2); })()`);
      if (line > 3) return { line };
      if (await engine() !== before || posts.length) return 'the result of Kasauti changed, or something was sent';
      if (/Confirmed/.test(await words('.finding.problem'))) return 'it is called confirmed';
      const { problems: [one], findings } = JSON.parse(await run('reportJson()'));
      const report = same([one.decision.corrected_values.map(({ label, read, corrected }) => `${label}: ${read}>${corrected}`).join(), one.decision.recalculated, findings.find(({ label }) => label === 'Total, Marks').answer].join(' | '), 'Question 1: 3>4,Total: 42>44 | fits | 42');
      return report === true ? has(await run('reportCsv()'), '"Total, Marks","42"', 'a person corrected this to 44, which Kasauti did not confirm', 'With your correction it adds up.') : report;
    });
    await check('"Nothing is wrong" is the word of the person, and Kasauti still sees the difference', async () => {
      await press('Undo');
      const back = same(await run(`[document.querySelectorAll('.ring.problem').length, document.querySelectorAll('.finding.problem .sum-row.red').length].join()`), '1,1');
      if (back !== true) return back;
      await press('Nothing is wrong');
      const told = has(await block('.decided'), 'You say nothing is wrong here.', 'Your decision. Kasauti still sees a difference.');
      if (told !== true) return told;
      if (/Confirmed/.test(await words('.finding.problem'))) return 'it is called confirmed';
      const { problems: [one], findings } = JSON.parse(await run('reportJson()'));
      const report = same([one.decision.where_is_the_mistake, one.decision.result, findings.find(({ label }) => label === 'Total, Marks').outcome, await words('#result-title'), await run(`document.querySelectorAll('.ring.problem').length`)].join(' | '), 'nowhere, nothing is wrong | You say nothing is wrong here. | problem | The total does not add up. | 1');
      if (report !== true) return report;
      const table = has(await run('reportCsv()'), 'a person says that nothing is wrong here. You say nothing is wrong here.');
      if (table !== true) return table;
      await press('Undo');
      return same(await run('Object.keys(state.choices).length'), 0);
    });
    await check('dates, figures against words, two mentions, and the typed file: each has its own words and is checked again', async () => {
      const problems = [
        ['certificate_problem', 'The dates do not fit.', 'With these dates, somebody finished at the age of 6. That is not believable.', 'Patram misread a date', 0, '12 May 2000', 'Your correction is kept.'],
        ['marks_clear', 'The paper and the typed file are different.', 'The paper says 72, but the typed file says 28.', 'Patram misread a number', 0, '28', 'With your correction it fits.'],
      ];
      for (const [name, title, sentence, button, row, value, result] of problems) {
        await open();
        await sample(name);
        const said = same([await words('#result-title'), await block('.problem-sentence')].join(' '), title + ' ' + sentence);
        if (said !== true) return said;
        await press(button);
        await fill_(row, value);
        await press('Check again');
        const told = has(await block('.decided'), result);
        if (told !== true) return told;
      }
      await open();
      await until(() => run(`!document.querySelector('#try').hidden`), 'the offer');
      await run(`document.querySelector('#try [data-id=rent_two_mistakes]').click()`);
      await until(() => run(`!document.querySelector('#pdf-pages').hidden`), 'the pages to choose');
      await run(`document.querySelector('#form').requestSubmit()`);
      await until(() => run(`state.pages && state.pages.list.length === 2 && state.pages.list.every((page) => page.result)`), 'both pages', 600);
      await until(() => visible('result'), 'the result');
      const first = same([await words('#result-title'), await block('.problem-sentence')].join(' '), 'The dates do not fit. “Start date” is 1 February 2027, but “End date” is 31 December 2026. That is earlier.');
      if (first !== true) return first;
      await press('Patram misread a date');
      await fill_(1, '31/12/2027');
      await press('Check again');
      const order = has(await block('.decided'), 'With your correction it fits.');
      if (order !== true) return order;
      await run(`document.querySelectorAll('.page-link')[1].click()`);
      const second = same([await words('#result-title'), await block('.problem-sentence')].join(' '), 'The figures and the words are different. The figures say 67,200, but the words mean 76,200.');
      if (second !== true) return second;
      await press('Patram misread a number');
      await fill_(0, '76,000');
      await press('Check again');
      return has(await block('.decided'), 'It still does not fit: the figures say 76,000, but the words mean 76,200.');
    });
    await check('the arithmetic is exact, with Indian and western commas, paise and large amounts', () => run(`(() => {
      const wrong = [];
      const want = (got, wanted) => { if (got !== wanted) wrong.push([got, wanted]); };
      const add = (values, page = values) => writeAmount(values.map(parseAmount).reduce((a, b) => plus(a, b)), page);
      want(add(['0.10', '0.20']), '0.30');
      want(add(['2,04,000', '1,14,000', '82,000', '1,50,000']), '5,50,000');
      want(add(['204,000', '1,000,000']), '1,204,000');
      want(add(['7,370.00', '442.20', '424.20']), '8,236.40');
      want(add(['Rs. 99,999', '₹1/-']), '1,00,000');
      want(add(['9007199254740993', '0.01']), '9007199254740993.01');
      want(add(['12345', '1']), '12346');
      want(add(['१,०००', '1']), '1,001');
      want(writeAmount(rounded(times(parseAmount('45'), parseAmount('78.00')), 2), ['3,150.00']), '3,510.00');
      want(writeAmount(rounded(times(parseAmount('1.5'), parseAmount('2.25')), 2), ['3.38']), '3.38');
      for (const bad of ['1,2,3', '12.', 'abc', '1.2.3', '', '5 6', '1e5']) want(parseAmount(bad), null);
      want(dayNumber('6 December 2025') === dayNumber('06/12/2025') && dayNumber('December 6, 2025') === dayNumber('6th December 2025'), true);
      want(Number.isNaN(dayNumber('31 June 2025')), true);
      want(dayNumber('tomorrow'), null);
      return wrong.length ? { wrong } : true;
    })()`));
    await check('the kinds that no sample has: rate, tax, equal halves, maximum, weekday, no such date, and an unknown one', () => run(`(() => {
      const wrong = [];
      const one = (detail, fields, conflict, tool = 'check_logic') => prepareFindings(fields.map(([label, answer]) => ({ label, answer, status: 'review', outcome: 'problem', cause: 'p', suggestion: null, action: null, conflict, field_keys: fields.length > 1 ? [label] : ['a', 'b'], reason: detail + ' Close-ups did not settle it.', proof: [], steps: [{ tool, result: 'disagrees', detail }] })));
      const look = (findings, values) => withFindings(findings, () => { const problem = problemOf(findings[0]); return [problem.title, spokenPieces(problem.sentence), problem.rows.map(({ red }) => (red ? '!' : '.')).join(''), values ? (problem.check(values) || { words: 'kept' }).words : ''].join(' | '); });
      const want = (got, wanted) => { if (got !== wanted) wrong.push({ got, wanted }); };
      const side = (left_label, left, right_label, right) => ({ left_label, left, right_label, right });
      want(look(one('45 x 78.00 = 3510.00, but the amount says 3,150.00.', [['Qty', '45'], ['Rate', '78.00'], ['Amount', '3,150.00']], side('Quantity x rate', '3510.00', 'Amount', '3,150.00')), ['45', '70.00', '3,150.00']), 'Quantity times rate does not give the amount. | 45 x 78.00 makes 3,510.00, but the page says 3,150.00. | ..! | With your correction it fits.');
      want(look(one('18% of 1,00,000 is 18000.00, but GST 18% says 81,000.', [['Taxable value', '1,00,000'], ['GST 18%', '81,000']], side('18% of Taxable value', '18000.00', 'GST 18%', '81,000')), ['1,00,000', '18,000']), 'The tax does not fit. | 18% of 1,00,000 is 18,000, but the page says 81,000. | .! | With your correction it fits.');
      want(look(one('CGST is 442.20, but SGST is 424.20. These two must be equal.', [['CGST', '442.20'], ['SGST', '424.20']], side('CGST', '442.20', 'SGST', '424.20')), ['442.20', '442.2']), 'The tax does not fit. | CGST is 442.20, but SGST is 424.20. These two must be equal. | !! | With your correction it fits.');
      want(look(one('55 is above the maximum of 50.', [['Marks', '55'], ['Maximum', '50']], side('Marks', '55', 'Maximum', '50')), ['51', '50']), 'A number is above its maximum. | “Marks” is 55, but the maximum is 50. | !. | It still does not fit: 51 is above 50.');
      want(look(one('19 November 2025 is a Wednesday, not a Thursday.', [['Date', 'Thursday, 19 November 2025']], side('Printed weekday', 'Thursday', 'Weekday of the date', 'Wednesday')), ['x']), 'The weekday does not fit the date. | 19 November 2025 is a Wednesday, but the page says Thursday. | ! | kept');
      want(look(one('31 June 2025 is not a real date.', [['Date of issue', '31 June 2025']], null), ['30 June 2025']), 'This date does not exist. | The page says 31 June 2025, but there is no such day. | ! | With your correction it is a real date.');
      want(look(one('100 - 20 + 5 = 85, but the total says 90.', [['Price', '100'], ['Discount', '20'], ['Packing', '5'], ['Total', '90']], side('Parts added up', '85', 'Total', '90')), ['100', '15', '5', '90']), 'The total does not add up. | The three numbers make 85, but the page says 90. | ...! | With your correction it adds up.');
      want(look(one('Something new does not fit.', [['A', '1'], ['B', '2']], side('A', '1', 'B', '2'))), ' | Something new does not fit. | !! | ');
      // A calculation that this page cannot repeat is not repeated in other words.
      want(look(one('1 + 2 = 9, but the total says 5.', [['A', '1'], ['B', '2'], ['T', '5']], side('Parts added up', '9', 'T', '5'))), ' | 1 + 2 = 9, but the total says 5. | !!! | ');
      return wrong.length ? { wrong } : true;
    })()`));
  },
  /* What the live trial showed: the page must say these things right */
  async trial() {
    /* Changes the next replies about one document. change: (data, question) => ... */
    const changeOne = (change) => run(`(() => { const real = window.fetch; window.fetch = async (path, options) => {
      const reply = await real(path, options);
      if (path !== '/api/investigate') return reply;
      const data = await reply.json(); (${change})(data, options.body.get('question'));
      return new Response(JSON.stringify(data), { status: 200 });
    }; })()`);
    /* The page gives one value under a label, and Patram answers the question with something else, as the engine writes it. */
    const differs = (sentence) => `(data, question) => { if (!question) return; const one = data.findings[0]; const page = one.answer;
      const detail = ${sentence};
      Object.assign(one, { status: 'review', outcome: 'problem', reason: detail, action: 'Check on the page whether the answer is an apron, but a clean one or ' + page + '.', cause: 'problem_1', conflict: null, suggestion: null, independently_checked: true });
      one.steps.push({ tool: 'compare', result: 'disagrees', detail, confirms: false, source: 'document' }); }`;
    await size(1440, 900);
    await check('while checking, six documents and a landscape page fit: nothing is cut off, covered or off the centre', async () => {
      await open();
      const seen = await run(`(async () => {
        const paper = (wide, high) => Object.assign(document.createElement('canvas'), { width: wide, height: high }).toDataURL();
        const drawn = async (count, wideAt, at) => {
          showView('working');
          $('view-working').classList.add('scanning');
          $('working-pages').classList.toggle('together', at === null);
          drawScan(Array.from({ length: count }, (_, n) => (n === wideAt ? paper(141, 100) : paper(100, 141))), at || 0);
          await Promise.all([...document.querySelectorAll('.scan img')].map((one) => one.decode()));
          await new Promise((done) => setTimeout(done, 1000));
          return [...document.querySelectorAll('.scan')].map((one) => one.getBoundingClientRect());
        };
        const wrong = [];
        const six = await drawn(6, -1, null);
        if (six.some(({ left, right }) => left < 0 || right > innerWidth)) wrong.push('cut off');
        const pages = await drawn(3, 1, 1);
        if (pages[0].right > pages[1].left || pages[2].left < pages[1].right) wrong.push('covered');
        const steps = $('steps').getBoundingClientRect();
        if (Math.abs(steps.left + steps.right - innerWidth) > 4) wrong.push('off the centre');
        if (document.documentElement.scrollWidth > innerWidth) wrong.push('sideways');
        return wrong.join();
      })()`);
      return same(seen, '');
    });
    await check('an answer that differs from the page is Patram’s answer, to be checked, with the value of the page below it', async () => {
      await open();
      await sample(3);
      const { key, label, answer } = await run(`(({ key, label, answer }) => ({ key, label, answer }))(state.findings.find(({ status }) => status === 'accept'))`);
      await changeOne(differs(`'The answer given was an apron, but a clean one, but the page was read as ' + page + '.'`));
      await ask(label);
      const seen = same([await words('.hit .value'), await words('.hit .status'), await flat('.hit .hint')].join(' | ').replace(/\s+/g, ' '), `an apron, but a clean one | Review. Please check | Under “${label}” the page says: ${answer}`);
      if (seen !== true) return seen;
      if (await run(`Boolean(document.querySelector('#talk .status:is(.confirmed, .problem), #marks .ring.own:is(.confirmed, .problem)'))`)) return 'it looks confirmed or like a problem';
      const table = has(await run('reportCsv()'), `"${label}","${label}","an apron, but a clean one","Patram answered: an apron, but a clean one | Under “${label}” the page says: ${answer}","Review","Not independently checked","not checked by a person yet"`);
      if (table !== true) return table;
      const { findings: [told] } = JSON.parse(await run('reportJson()')).questions[0];
      const json = same([told.answer, told.on_the_page.map(({ value }) => value).join(), told.status, told.outcome, told.independently_checked, told.result].join(' | '), `an apron, but a clean one | ${answer} | review | unchecked | false | Not independently checked`);
      if (json !== true) return json;
      // What a person says about the answer is no statement about the value on the page.
      await click('.hit .choices .button');
      return same([await flat('.hit .yours + .soft'), await run(`Boolean(state.choices[${JSON.stringify(key)}])`)].join(), 'Checked by you,false');
    });
    await check('another sentence of the engine changes nothing', async () => {
      for (const sentence of [`'Somebody says that the answer given was an apron, but the page was read as ' + page + '.'`, `'The answer given was an apron.'`]) {
        await open();
        await sample(3);
        const { label, answer } = await run(`(({ label, answer }) => ({ label, answer }))(state.findings.find(({ status }) => status === 'accept'))`);
        await changeOne(differs(sentence));
        await ask(label);
        const seen = same([await words('.hit .value'), await words('.hit .status')].join(' | ').replace(/\s+/g, ' '), `${answer} | Review. Problem`);
        if (seen !== true) return { sentence, ...seen };
      }
      return true;
    });
    await check('two mentions of one detail: Patram’s answer is shown with both values of the page, whichever was asked about', async () => {
      const cases = [['Student name', 'Asha Varma', 'Name of student', 'Asha Verma', 'Ravi Kulkarni'], ['Total', '6,900', 'Grand total', '6,800', '1']];
      for (const [left_label, left, right_label, right, given] of cases) {
        // As kasauti/investigator.py writes it: the first mention is the answer, the sentence names the second one.
        const sentence = `The answer given was ${given}, but the page was read as ${right}.`;
        const step = (tool, result, detail) => ({ tool, result, detail, confirms: false, source: 'document' });
        const joined = { label: left_label, answer: left, status: 'review', outcome: 'problem', cause: 'problem_1', suggestion: null, field_keys: ['one', 'two'], conflict: { left_label, left, right_label, right },
          reason: `${left_label} (${left}) and ${right_label} (${right}) do not match.`, action: 'Find out which one is right.', independently_checked: true,
          proof: [{ source: 'document', text: `${left_label} ${left}`, box: [0.1, 0.1, 0.3, 0.13] }, { source: 'document', text: `${right_label} ${right}`, box: [0.1, 0.5, 0.3, 0.53] }],
          steps: [step('read', 'info', `Read ${left} from the page.`), step('compare', 'disagrees', `${left_label} (${left}) and ${right_label} (${right}) do not match.`), step('read', 'info', `Read ${right} from the page.`), step('compare', 'disagrees', sentence)] };
        await open();
        await sample(3);
        await changeOne(`(data, question) => { if (question) Object.assign(data.findings[0], ${JSON.stringify(joined)}); }`);
        await ask('What does it say?');
        const seen = same((await flat('.hit .value') + ' | ' + await flat('.hit .status') + ' | ' + await run(`[...document.querySelectorAll('.hit .hint.wrap-any')].map((one) => one.textContent).join(' | ')`)), `${given} | Review. Please check | Under “${right_label}” the page says: ${right} | Under “${left_label}” the page says: ${left}`);
        if (seen !== true) return seen;
        if (await run(`Boolean(document.querySelector('#talk .status:is(.confirmed, .problem)'))`) || await run(`boxesOf(findingByKey(state.selected))[0][1]`) !== 0.5) return 'it looks confirmed, or the piece shows the other mention';
        const table = has(await run('reportCsv()'), `"What does it say?","What does it say?","${given}","Patram answered: ${given} | Under “${right_label}” the page says: ${right} | Under “${left_label}” the page says: ${left}","Review","Not independently checked"`);
        if (table !== true) return table;
        const { findings: [told] } = JSON.parse(await run('reportJson()')).questions[0];
        const json = same([told.answer, told.on_the_page.map(({ label, value }) => label + '=' + value).join(), told.outcome, told.independently_checked].join(' | '), `${given} | ${right_label}=${right},${left_label}=${left} | unchecked | false`);
        if (json !== true) return json;
      }
      return true;
    });
    await check('if the sentence names no value that was read, the value of the page is never given as Patram’s answer', async () => {
      await open();
      await sample(3);
      const { label, answer } = await run(`(({ label, answer }) => ({ label, answer }))(state.findings.find(({ status }) => status === 'accept'))`);
      await changeOne(differs(`'The answer given was an apron, but the page was read as something else.'`));
      await ask(label);
      const seen = has(await flat('.hit'), 'Patram’s answer was different from what the page says.', 'Please check', `Under “${label}” the page says: ${answer}`);
      if (seen !== true) return seen;
      if (await run(`Boolean(document.querySelector('.hit .value, #talk .status:is(.confirmed, .problem)'))`)) return 'a value stands there as the answer';
      const { findings: [told] } = JSON.parse(await run('reportJson()')).questions[0];
      const json = same([told.answer, told.on_the_page[0].value, told.outcome].join(), `,${answer},unchecked`);
      return json !== true ? json : has(await run('reportCsv()'), `"${label}","${label}","","","Review","Not independently checked"`);
    });
    await check('Patram’s words that limit or deny the value are the answer and never confirmed, and a plain sentence stays confirmed', async () => {
      const cases = [['not {}', true], ['more than {}', true], ['{} से अधिक नहीं', true], ['between {} and 99', true], ['half of {}', true], ['>{}', true], ['{}+', true], ['-{}', true], ['बिना {}', true], ['The marks given are {}.', false], ['No. of marks: {}', false]];
      for (const [pattern, limits] of cases) {
        await open();
        await sample(3);
        await changeOne(`(data, question) => { if (question) data.patrams_words = ${JSON.stringify(pattern)}.replace('{}', data.findings[0].answer); }`);
        await ask('Section A, Marks given');
        const { label, answer } = await run(`(({ label, answer }) => ({ label, answer }))(state.pages.list[0].answers[0].result.findings[0])`);
        const said = pattern.replace('{}', answer);
        const seen = same([await flat('.hit .value'), await flat('.hit .status'), await run(`[...document.querySelectorAll('.hit .hint.wrap-any')].map((one) => one.textContent).join(' | ')`)].join(' | '),
          limits ? `${said} | Review. Please check | Under “${label}” the page says: ${answer}` : `${answer} | Accept. Confirmed | Patram’s words: ${said}`);
        if (seen !== true) return { pattern, ...seen };
        const { findings: [told] } = JSON.parse(await run('reportJson()')).questions[0];
        const json = same([told.answer, told.status, told.outcome, told.independently_checked, told.patrams_words || ''].join(' | '), limits ? `${said} | review | unchecked | false | ` : `${answer} | accept | accepted | true | ${said}`);
        if (json !== true) return { pattern, ...json };
        const table = has(await run('reportCsv()'), limits ? `"${said}","Patram answered: ${said} | Under “${label}” the page says: ${answer}","Review"` : `"${answer}","Patram answered: ${said} | Patram read first: ${answer}","Accept"`);
        if (table !== true) return { pattern, ...table };
      }
      return true;
    });
    await check('Patram’s words can only take "Confirmed" away: a problem stays one, and what was to check is never confirmed', () => run(`(() => {
      const steps = [{ tool: 'read', result: 'info', detail: 'Read Rs. 1,000 from the page.' }];
      const base = { label: 'Fee', answer: 'Rs. 1,000', suggestion: null, conflict: null, proof: [], steps, reason: '', action: null, field_keys: ['fee'] };
      const wrong = [];
      for (const [status, outcome] of [['accept', 'accepted'], ['review', 'unchecked'], ['review', 'problem'], ['abstain', 'unreadable']]) {
        for (const words of ['not Rs. 1,000', 'Rs. 1,000', 'It is Rs. 1,000.', 'लगभग Rs. 1,000', '', undefined, 'isn’t Rs. 1,000', 'Rs. 1,000 or Rs. 2,000', 'nothing like it']) {
          const [one] = prepareFindings([answerOf({ ...base, status, outcome }, 'What?', words)]);
          const [before, now] = [outcome, one.outcome];
          if (now !== before && !(before === 'accepted' && now === 'unchecked')) wrong.push([before, words, now]);
          if (before === 'accepted' && now === 'unchecked' && (one.status !== 'review' || valueOf(one) !== words)) wrong.push([words, one.status, valueOf(one)]);
        }
      }
      const more = (words, value) => saysMore(words, value);
      const yes = [['over 5', '5'], ['at  least 5', '5'], ['up to 5', '5'], ['5 March to 7 March 2025', '7 March 2025'], ['later than 5', '5'], ['5 तक', '5'], ['ज़्यादा 5', '5'], ['No, 5', '5'], ['NOT 5', '5']];
      const no = [['Total overdue 5', '5'], ['notice of 5', '5'], ['on March 5, 2008', '05/03/2008'], ['No. TR-0934', 'TR-0934'], ['not over 5 days', 'Not over 5 days'], ['कमरा 5', '5'], ['order 5', '5'], ['The deposit is Rs. 27,750.', 'Rs. 27,750']];
      wrong.push(...yes.filter(([a, b]) => !more(a, b)), ...no.filter(([a, b]) => more(a, b)));
      return wrong.length ? { wrong } : true;
    })()`));
    await check('a problem with several mentions of one detail gives the mention that Patram answered with, and stays a problem', async () => {
      const sheet = join(image, '..', '..', 'evaluation', 'new_final', 'data', 'final', 'images', 'new-019.png');
      await open();
      await choose('#file', sheet);
      await click('#form [type=submit]');
      await settled();
      await ask('Library fee');
      const lines = ['Under “Library fee” the page says: Rs. 200', 'Under “Sports fee” the page says: Rs. 3,650', 'Under “Examination fee” the page says: Rs. 6,100', 'Under “Transport fee” the page says: Rs. 1,100'];
      const seen = same([await flat('.hit .value'), await flat('.hit .status'), ...await run(`[...document.querySelectorAll('.hit .hint.wrap-any')].map((one) => one.textContent)`)].join(' | '), ['Rs. 200', 'Review. Problem', ...lines].join(' | '));
      if (seen !== true) return seen;
      const table = has(await run('reportCsv()'), `"Library fee","Library fee","Rs. 200","Patram answered: Rs. 200 | ${lines.join(' | ')}","Review","Needs your attention"`);
      if (table !== true) return table;
      const { findings: [told] } = JSON.parse(await run('reportJson()')).questions[0];
      return same([told.answer, told.status, told.outcome, told.on_the_page[0].label, told.proof[0].text].join(' | '), 'Rs. 200 | review | problem | Library fee | Library fee Rs. 200');
    });
    await check('a corrected misreading keeps the corrected value, with Patram’s words below it', async () => {
      await open();
      await sample('test_two_misreads');
      await ask('Question 4, Marks');
      return has(await flat('.hit'), /^19 .*Please check .*Patram’s words: 14/);
    });
    await check('text that gave no values is not called a reply that was cut off', async () => {
      await open();
      await changeOne(`(data) => { data.document.complete = false; }`);
      await sample(3);
      const told = same(await words('#incomplete'), 'Some text could not be put into values, so details may be missing here.');
      return told !== true ? told : same([/cut.?off/i.test(await words('#view-result') + await run('reportJson()')), JSON.parse(await run('reportJson()')).details_may_be_missing].join(), 'false,true');
    });

    await check('the page can be turned with the keyboard, its marks turn along, zoom still works, and nothing is sent', async () => {
      await open();
      await sample(3);
      await until(() => run(`!document.querySelector('.arriving')`), 'the page to arrive');
      posts = [];
      const place = () => run(`(() => { const page = document.querySelector('#page').getBoundingClientRect(); return [...document.querySelectorAll('#marks > *')].map((node) => { const one = node.getBoundingClientRect(); return [(one.left + one.width / 2 - page.left) / page.width, (one.top + one.height / 2 - page.top) / page.height]; }); })()`);
      const upright = await place();
      const shape = () => run(`(() => { const page = document.querySelector('#page').getBoundingClientRect(); return page.width / page.height; })()`);
      const own = await shape();
      const name = same(await run(`document.querySelector('#turn').getAttribute('aria-label')`), 'Turn the page by 90 degrees');
      if (name !== true) return name;
      await run(`document.querySelector('#turn').focus()`);
      const to = [([x, y]) => [1 - y, x], ([x, y]) => [1 - x, 1 - y], ([x, y]) => [y, 1 - x], (point) => point];
      for (const [turns, turned] of to.entries()) {
        for (const type of ['keyDown', 'keyUp']) await send('Input.dispatchKeyEvent', { type, key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, ...(type === 'keyDown' ? { text: '\r' } : {}) });
        const now = await place();
        const off = upright.findIndex((point, index) => turned(point).some((n, axis) => Math.abs(n - now[index][axis]) > 0.01));
        if (off >= 0) return { turns, off, was: upright[off], now: now[off] };
        const wanted = turns % 2 ? own : 1 / own;
        if (Math.abs(await shape() / wanted - 1) > 0.02) return { turns, shape: await shape(), wanted };
        const view = await run(`(() => { const [view, page] = [document.querySelector('#viewport'), document.querySelector('#page').getBoundingClientRect()]; return { wide: view.scrollWidth - view.clientWidth, high: Math.round(view.scrollHeight - page.height), body: document.documentElement.scrollWidth - innerWidth }; })()`);
        if (view.wide > 1 || Math.abs(view.high) > 1 || view.body > 0) return { turns, view };
        // A click on a place opens the value that stands there, and at every zoom the ring comes into view.
        for (const zoom of [1, 2.5]) {
          const seen = await run(`(() => {
            setZoom(${zoom});
            for (const finding of state.findings.filter((one) => boxesOf(one).length)) {
              select(finding.key); showPlace(true);
              const [view, ring] = [document.querySelector('#viewport').getBoundingClientRect(), ringNow().getBoundingClientRect()];
              if (ring.left < view.left - 1 || ring.top < view.top - 1 || ring.left > view.right || ring.top > view.bottom) return 'not in view: ' + finding.label;
              const spot = document.querySelector('.spot[data-key="' + finding.key + '"]').getBoundingClientRect();
              select(null);
              document.elementFromPoint(spot.left + spot.width / 2, spot.top + spot.height / 2)?.closest('.spot')?.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1, clientX: spot.left + spot.width / 2, clientY: spot.top + spot.height / 2 }));
              if (!state.selected && spot.bottom < view.bottom && spot.right < view.right) return 'no value there: ' + finding.label;
              if (state.selected && !boxesOf(findingByKey(state.selected)).some((box) => boxesOf(finding).some((one) => box[0] < one[2] && one[0] < box[2] && box[1] < one[3] && one[1] < box[3]))) return 'another value there: ' + finding.label;
            }
            setZoom(1); select(null);
            document.querySelector('#turn').focus({ preventScroll: true });
            return true;
          })()`);
          if (seen !== true) return { turns, zoom, seen };
        }
      }
      return posts.length ? { posts } : true;
    });
    await check('every page of a talk keeps its own turn, and the marks of an unturned page stay where they were', async () => {
      await click('#turn');
      await openChat();
      await click('#chat-close');
      const kept = same(await run(`document.querySelector('#page').dataset.turn`), '90');
      if (kept !== true) return kept;
      await open();
      await sample(4);
      return same(await run(`[document.querySelector('#page').dataset.turn, getComputedStyle(document.querySelector('#page')).transform].join()`), '0,none');
    });
    await check('a tick inside a sentence does not cover the next word, and beside a column it stays where it was', async () => {
      await open();
      await sample(5);
      const seen = await run(`(() => {
        const finding = state.findings.find((one) => boxesOf(one).length === 1 && one.proof.length === 1);
        const [left, top, right, bottom] = boxesOf(finding)[0];
        const tick = (text) => { Object.assign(finding, { outcome: 'accepted', status: 'accept', misread: false, lead: null, suggestion: null, answer: '27,750' }); finding.proof[0].text = text; state.selected = null; drawMarks();
          const [one, page] = [document.querySelector('.tick[data-key="' + finding.key + '"]').getBoundingClientRect(), document.querySelector('#page').getBoundingClientRect()];
          return { left: (one.left - page.left) / page.width, right: (one.right - page.left) / page.width, bottom: (one.bottom - page.top) / page.height }; };
        const [sentence, column, end] = ['A deposit of 27,750 was handed over.', 'Deposit 27,750 14', 'Deposit 27,750'].map(tick);
        const over = (one) => one.bottom > top + (bottom - top) * 0.5 && one.right > right + 0.004;
        return [over(sentence), column.left > right, end.left > right].join();
      })()`);
      return same(seen, 'false,true,true');
    });

    const details = (first, second) => `(data) => { const [one, two] = data.documents.map(({ result }) => result.findings);
      const like = (label, answer) => ({ ...one[0], id: 'x' + label, label, answer, status: 'accept', outcome: 'accepted', suggestion: null, conflict: null, cause: null, field_keys: [label], proof: [{ source: 'document', text: label, box: [0.3, 0.4, 0.5, 0.43] }] });
      one.push(...${JSON.stringify(first)}.map(([label, answer]) => like(label, answer))); two.push(...${JSON.stringify(second)}.map(([label, answer]) => like(label, answer))); }`;
    await check('details with one label and two values are shown and counted too, and only those', async () => {
      await open();
      await changeReply(details([['Hostel fee', 'Rs. 8,400'], ['Room', 'B-14'], ['Deposit', 'Rs. 6,500/-'], ['Starts on', '6 December 2025'], ['Invoice number', 'A-1'], ['Weight', '4 kg'], ['Weight', '5 kg']],
        [['hostel  fee:', 'Rs. 8,700'], ['Room', ' b-14'], ['Deposit', '6,500.00'], ['Starts on', '06/12/2025'], ['Invoice number', 'B-7'], ['Weight', '5 kg'], ['Only here', '1']]));
      await set(2);
      const only = same(await run(`[...document.querySelectorAll('.detail h2')].map((one) => one.textContent).join()`), 'Hostel fee');
      if (only !== true) return only;
      const seen = has(await detail('Hostel fee'), '"Rs. 8,400","odd"', '"Rs. 8,700","odd"', 'Which one is right?', 'Rs. 8,400 in the certificate, but Rs. 8,700 in the mark sheet.');  // no majority, so both are marked
      if (seen !== true) return seen;
      const top = has(await flat('#set-title') + ' ' + await flat('.detail .soft'), '1 detail does not match.', 'Not in the form correct');
      if (top !== true) return top;
      const reports = has(await run('setCsv()'), '"Hostel fee","Certificate: certificate.png: Rs. 8,400 | Mark sheet: mark_sheet.png: Rs. 8,700","","","Does not match"', '"Mark sheet: mark_sheet.png"');
      if (reports !== true) return reports;
      const { across: judged, different_under_one_label: [one], documents: [paper] } = JSON.parse(await run('setJson()'));
      if (judged.some(({ label }) => label === 'Hostel fee')) return 'it is among the details that the server compared';
      return same([one.values.map(({ value, short_name: name }) => name + ' ' + value).join('/'), paper.name, paper.short_name].join(), 'Certificate Rs. 8,400/Mark sheet Rs. 8,700,certificate.png,Certificate');
    });
    await check('a detail that was judged is not listed a second time, and the samples have no such detail', async () => {
      for (const number of [1, 2]) {
        await open();
        await set(number);
        if (await run('sets.current.unjudged.length')) return { number, seen: await words('.detail.unjudged') };
      }
      return true;
    });
    await check('short names come from the kind of paper or the file, never twice the same, and never from a camera name', async () => {
      const names = (files, types = []) => run(`(() => { const documents = ${JSON.stringify(files)}.map((name, number) => ({ number, entry: { name }, result: { document: { type: ${JSON.stringify(types)}[number] || 'Document' } } })); nameDocuments(documents); return documents.map(({ title }) => title).join(' | '); })()`);
      const cases = [[['trek_1_invitation.png', 'trek_2_registration.png', 'trek_4_bus_pass.png'], [], 'Invitation | Registration | Bus pass'], [['IMG_2043.jpg', 'IMG_2044.jpg', 'my_receipt.jpg'], [], 'Document 1 | Document 2 | My receipt'],
        [['contest_card_a.png', 'contest_card_b.png'], ['Mark sheet', 'Mark sheet'], 'Card A | Card B'], [['a.png', 'b.png'], ['Certificate', 'Bill'], 'Certificate | Document 2'], [['fee.png', 'fee.png'], [], 'Fee 1 | Fee 2'],
        [['WhatsApp Image 2026-01-03 at 10.22.11.jpeg', '20260103_101112.jpg'], [], 'Document 1 | Document 2'], [['बिल_1.png', 'रसीद_2.png'], [], 'बिल | रसीद']];
      for (const [files, types, wanted] of cases) { const seen = same(await names(files, types), wanted); if (seen !== true) return seen; }
      return true;
    });
    const matter = (reason, groups) => `(data) => { data.same_matter = ${JSON.stringify({ answer: 'unclear', reason, groups })}; data.documents.forEach((one, n) => { one.name = 'trek_' + (n + 1) + ['_bus_pass', '_receipt', '_health'][n] + '.png'; if (one.result) one.result.document.type = 'Document'; }); }`;
    await check('too little in common is not called different people', async () => {
      const seen = [];
      for (const [reason, groups] of [
        ['No detail shows for certain that a.png and b.png belong together.', [[0], [1], [2]]],
        ['a.png is about Asha Verma, b.png is about Ravi Kulkarni. The documents may belong to different people.', [[0], [1], [2]]],
        ['trek_1_bus_pass.png does not certainly belong to the others. Only the name agrees in a.png and b.png. Two people can have the same name.', [[0], [1, 2]]],
        ['trek_1_bus_pass.png does not fit the others. The documents may belong to different people.', [[0], [1, 2]]]]) {
        await open();
        await changeReply(`(data) => { (${matter(reason, groups)})(data); data.across = data.across.filter(({ outcome }) => outcome === 'agrees'); }`);
        await set(2);
        seen.push(await words('#set-title') + (await run(`document.querySelector('#view-set').classList.contains('strangers')`) ? ' (red)' : ''));
      }
      return same(seen.join(' | '), ['Kasauti cannot tell whether these documents belong together.', 'These documents may belong to different people. (red)',
        'Kasauti cannot tell whether the bus pass belongs to the others.', 'The bus pass may belong to someone else. (red)'].join(' | '));
    });
  },
  async wide() { await sizeChecks(1440, 900); await sizeChecks(1366, 768); await sizeChecks(900, 700); },
  async middle() { await sizeChecks(720, 450); await sizeChecks(390, 844); },
  async narrow() { await sizeChecks(360, 740); await sizeChecks(320, 400); },
};
if (!Object.hasOwn(parts, part)) throw new Error('Unknown part: ' + part + '. Choose one of ' + Object.keys(parts).join(', '));
await parts[part]();
await check('no script errors', async () => (errors.length ? errors : true));
socket.close();
process.exit(failed ? 1 : 0);
