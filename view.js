'use strict';
/* The result of one document: its page on the left, what Kasauti found on the right: the problems first, then a table of what a person
   has to check, then a table of what is confirmed. Loaded before app.js and uses its helpers. */

/* Where a value stands. A corrected misreading waits for a person, like everything else that is not certain. */
const tabOf = (finding) => (finding.outcome === 'accepted' ? 'confirmed' : finding.outcome === 'problem' && !finding.misread ? 'problem' : 'check');
const inTab = (tab) => state.findings.filter((finding) => tabOf(finding) === tab);
/* The values of one problem stand together, everything else has a row of its own. */
const rowsOf = (tab) => inTab(tab).filter((finding) => tab !== 'problem' || !finding.lead);
const rowOf = (finding) => (tabOf(finding) === 'problem' && findingByKey(finding.lead)) || finding;
/* Patram gave this line without a label, such as "Page 1 of 2". The engine then names it like this. */
const isUnnamed = (finding) => /^Value without a label( \d+)?$/.test(text(finding.label));
const nameOf = (finding) => (isUnnamed(finding) ? short(finding.answer) : text(finding.label));

/* ---------- words ---------- */

const statusWords = (finding) => (finding.lead
  ? (finding.misread ? 'Explained by the misread' : 'Same problem')
  : (finding.misread ? 'Misread, please confirm' : OUTCOMES[groupOf(finding)].words));
/* The first sentence of a reason is enough. The rest stands behind "Why?". */
const firstSentence = (words) => text(words).split(/(?<!\b(?:Mr|Mrs|Ms|Dr|Rs|No|St))(?<=[.!?])\s+(?=[A-Z0-9])/)[0];

/* One short sentence. The values are not said again, because they stand beside it. */
function whyShort(finding) {
  const { conflict } = finding;
  if (finding.outcome === 'accepted') return whyAccepted(finding);
  if (finding.lead) return firstSentence(finding.reason);
  const spelled = conflict && spelledOf(finding);
  if (spelled && [conflict.left, conflict.right].map(text).includes(spelled.first)) return (isSample() ? 'The first reading gave' : 'Patram first read') + ' both as ' + spelled.first + '. Letter by letter, they differ.';
  if (wasCorrected(finding)) return text(finding.reason).split('. ').slice(0, 2).join('. ').replace(/\.?$/, '.');
  if (finding.outcome !== 'problem') return text(finding.reason).replace(/ So this was not independently checked\.$/, '').replace('also reads ' + finding.answer + ' there.', 'reads the same.');
  return firstSentence([conflict && conflict.left, conflict && conflict.right].filter(Boolean).reduce((words, value) => words.replace(' (' + value + ')', ''), text(finding.reason)))
    .replace(/but the words say .+, which is ([\d,.]+)\.$/, 'but the words say $1.');
}

/* The one line at the top. It speaks only about what is on the screen, and never says that everything is right. */
function headline() {
  const { result, findings } = state;
  if (!findings.some((finding) => finding.answer || boxesOf(finding).length)) return summarise(result, findings).title;
  const problems = rowsOf('problem').length;
  const misreads = findings.filter((finding) => finding.misread && !finding.lead).length;
  if (problems === 1 && !misreads) return titleOf(problemOf(rowsOf('problem')[0]));
  const found = [problems ? plural(problems, 'problem', 'problems') : '', misreads ? plural(misreads, 'misreading', 'misreadings') : ''].filter(Boolean).join(' and ') || 'No problem';
  return found + (OPTIONAL.cutOff(result) ? ' found in these values.' : state.pages.single || problems ? ' found.' : ' found on this page.');
}

/* ---------- showing a page ---------- */

/* from: where the page stood while it was checked, if it comes from there. */
function showResult(result, request, from) {
  state.result = result;
  state.findings = here().findings;
  state.choices = request.choices;
  state.known = knownDetails();
  state.zoom = 1;
  showMode(result.reader, notRead(result));
  showView('result');

  const title = headline();
  const { title: known, lead } = summarise(result, state.findings);
  const nothing = title === known && !state.findings.some((finding) => finding.answer);
  $('result-title').textContent = title;
  $('result-title').classList.toggle('long', title.length > 26);
  const unread = notRead(result);
  $('result-lead').hidden = !nothing;
  $('result-lead').textContent = !nothing ? '' : unread ? 'This copy of Kasauti only has answers that Patram gave earlier, and none for this document. So there is nothing to check, and Kasauti does not guess.' : lead;
  $('result-action').hidden = !nothing || state.pages.list.some((page) => page.result && !notRead(page.result) && page.result !== result);
  $('result-action').textContent = unread ? 'Try a sample' : 'Choose another file';
  drawDocument();
  $('pages').style.minHeight = '';
  $('incomplete').hidden = !OPTIONAL.cutOff(result);
  $('incomplete').textContent = 'Some text could not be put into values, so details may be missing here.';

  showPaper(result, request);
  state.talking = false;
  drawPages();
  drawMarks();
  const [problem] = rowsOf('problem');
  state.selected = problem ? problem.key : null;
  state.picked = state.correcting = null;
  drawPanel();
  drawRings();
  setZoom(1);
  announce([title, problem && rowsOf('problem').length === 1 ? spokenPieces(problemOf(problem).sentence) : '', $('counts').textContent].filter(Boolean).join(' '));
  $('result-title').focus({ preventScroll: true });
  arrive(from);
}

/* The name of the document, and how many of its pages were checked, if nothing goes on any more. */
function drawDocument() {
  const { single, name, behind } = state.pages;
  const { result, request } = here();
  const part = behind ? '' : notAllPages();  // then the line below the tabs says it
  $('result-doc').textContent = (single ? text((result.document || {}).name || request.name) : name) + (result.records_name ? ', compared with ' + text(result.records_name) : '') + (part ? '. ' + part + '.' : '');
}

function showPaper(result, request) {
  $('page').hidden = false;
  $('page-missing').hidden = true;
  const img = $('page-img');
  img.alt = 'The document you gave: ' + text((result.document && result.document.name) || request.name);
  if (img.getAttribute('src') !== request.image) img.src = request.image;
  applyTurn();
}

/* ---------- a page that lies on its side ----------
   Only the view turns, with all marks. Every page keeps its own turn: 0, 90, 180 or 270 degrees clockwise. */

const turnNow = () => here().turn || 0;
/* Where a place of the unturned page, w wide and h high, stands after a turn. */
const turnedBox = ([left, top, right, bottom], turn, w, h) => ({ 90: [h - bottom, left, h - top, right], 180: [w - right, h - bottom, w - left, h - top], 270: [top, w - right, bottom, w - left] }[turn] || [left, top, right, bottom]);
function applyTurn() {
  const { naturalWidth: w, naturalHeight: h } = $('page-img');
  $('page').dataset.turn = turnNow();
  if (!w || !h) return;
  $('page').style.setProperty('--own', w / h);
  $('paper-result').style.setProperty('--shape', turnNow() % 180 ? h / w : w / h);
}
function turnPage() {
  here().turn = (turnNow() + 90) % 360;
  applyTurn();
  showPlace(true);
  announce(turnNow() ? 'The page is turned by ' + turnNow() + ' degrees.' : 'The page stands as you gave it.');
}

/* The same result again, after Back and Forward. */
function drawView() {
  state.talking = false;
  drawPanel();
  setZoom(state.zoom);
}

/* The page comes from the middle to its side, then the rings are drawn and the findings appear. All of it is already decided. */
function arrive(from) {
  const view = $('view-result');
  view.classList.remove('arriving', 'flying');
  if (calmMotion()) return;
  void view.offsetWidth;  // starts the drawing again for the next page
  view.classList.add('arriving');
  const to = $('viewport').getBoundingClientRect();
  if (from && from.width && window.innerWidth >= 900) {
    view.classList.add('flying');
    $('viewport').animate([{ transformOrigin: '0 0', transform: `translate(${from.left - to.left}px,${from.top - to.top}px) scale(${from.width / to.width})` }, { transformOrigin: '0 0', transform: 'none' }], { duration: 460, easing: 'cubic-bezier(.3,0,.1,1)' });
  }
  clearTimeout(state.arriving);
  state.arriving = setTimeout(() => { view.classList.remove('arriving', 'flying'); moveThread(); }, 1300);
  moveThread();
}

/* ---------- the page and what is written on it ---------- */

function place(node, [left, top, right, bottom], padX = 0, padY = 0) {
  node.style.left = left * 100 - padX + '%';
  node.style.top = top * 100 - padY + '%';
  node.style.width = (right - left) * 100 + 2 * padX + '%';
  node.style.height = (bottom - top) * 100 + 2 * padY + '%';
}

const NS = 'http://www.w3.org/2000/svg';
function drawn(viewBox, look, ...shapes) {
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', viewBox);
  svg.setAttribute('class', look);
  svg.setAttribute('aria-hidden', 'true');
  for (const [tag, attributes] of shapes) {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    svg.append(node);
  }
  return svg;
}
/* Small marks, on a square of 24. */
const MARKS = {
  tick: 'M3 13.5C5.4 15 7.6 17.6 8.8 20.4C11.4 13.4 15.6 7.4 21.4 3',
  confirmed: 'M4 12.8L9.6 18.4L20.4 6.2',
  check: 'M7.4 8.2C7.6 5 9.8 3.2 12.3 3.2C15.3 3.2 17 5.2 17 7.8C17 11.4 12.2 11.6 12.2 15.4M12.2 20.4L12.2 20.5',
  problem: 'M12 3.4L12 14.4M12 20.4L12 20.5',
  info: 'M12 12L12 12.1',
  pen: 'M4 20L5.4 14.8L16.6 3.6L20.4 7.4L9.2 18.6ZM14.2 6L18 9.8',
  unequal: 'M3 9H21M3 15.5H21M16.6 4L7.4 20.5',
  against: 'M2.5 12H21.5M7 7L2 12L7 17M17 7L22 12L17 17',
};
MARKS.yours = MARKS.confirmed;
MARKS.done = MARKS.confirmed;
const mark = (kind) => drawn('0 0 24 24', 'mark', ['path', { d: MARKS[kind] }]);
const icon = (kind) => el('span', { class: 'icon ' + kind, 'aria-hidden': 'true' }, mark(kind));

/* A ring drawn by hand round a place: a little uneven, with a line that grows thicker and thinner, and an end that runs past the start.
   The page is taken as 1000 wide. */
function handRing([left, top, right, bottom], look, { width = 1000, height = 1400 } = {}, seed = 1) {
  const tall = 1000 * height / width;
  const [w, h] = [(right - left) * 1000, (bottom - top) * tall];
  const [cx, cy] = [(left + right) * 500, (top + bottom) / 2 * tall];
  const [a, b] = [w / 2 + 7 + Math.min(10, h * 0.24), h / 2 + 5 + Math.min(5, h * 0.16)];
  const [steps, power] = [44, 2 / Math.min(3.4, 2.2 + a / b / 5)];
  const line = [...Array(steps + 1)].map((_, step) => {
    const t = step / steps;
    const angle = (-52 - t * 392) * Math.PI / 180;
    const loose = 0.96 + 0.11 * t + (grain(step * 0.16, 1.5, seed) - 0.5) * 0.12;
    const round = (part, size) => Math.sign(part) * Math.abs(part) ** power * size * loose;
    return { x: cx + round(Math.cos(angle), a), y: cy + round(Math.sin(angle), b), half: (look.startsWith('part') ? 0.5 : 1) * (1.5 + 2.6 * grain(step * 0.2, 9.5, seed)) * Math.min(1, 0.35 + 5 * Math.min(t, 1 - t)) };
  });
  const side = (sign) => line.map(({ x, y, half }, index) => {
    const [from, to] = [line[Math.max(0, index - 1)], line[Math.min(steps, index + 1)]];
    const long = Math.hypot(to.x - from.x, to.y - from.y) || 1;
    return [x - sign * half * (to.y - from.y) / long, y + sign * half * (to.x - from.x) / long];
  });
  const smooth = (points) => points.slice(1, -1).map(([x, y], index) => `Q${x.toFixed(1)} ${y.toFixed(1)} ${((x + points[index + 2][0]) / 2).toFixed(1)} ${((y + points[index + 2][1]) / 2).toFixed(1)}`).join('');
  const [out, back] = [side(1), side(-1).reverse()];
  const ink = `M${out[0].map((n) => n.toFixed(1))}${smooth(out)}L${back[0].map((n) => n.toFixed(1))}${smooth(back)}Z`;
  const edge = { left: cx - a * 1.16, top: cy - b * 1.2, width: a * 2.32, height: b * 2.4 };
  const id = 'pen-' + (handRing.count = (handRing.count || 0) + 1);
  const svg = drawn([edge.left, edge.top, edge.width, edge.height].map((n) => n.toFixed(1)).join(' '), 'ink', ['mask', { id, maskUnits: 'userSpaceOnUse', x: edge.left, y: edge.top, width: edge.width, height: edge.height }], ['path', { d: ink, mask: `url(#${id})` }]);
  // The mask is a thick line along the ring. It grows, so the ring is drawn from its start to its end.
  svg.firstChild.append(drawn('0 0 1 1', '', ['path', { class: 'hand', pathLength: 1, d: 'M' + line.map(({ x, y }) => x.toFixed(1) + ' ' + y.toFixed(1)).join('L') }]).firstChild);
  const ring = el('span', { class: 'ring ' + look }, svg);
  place(ring, [edge.left / 1000, edge.top / tall, (edge.left + edge.width) / 1000, (edge.top + edge.height) / tall]);
  return ring;
}

/* Does a word follow this value on its printed line, as in a sentence? A number that follows stands in the next column of a table, far enough away. */
function goesOn(finding, box) {
  const line = finding.proof.find((proof) => Array.isArray(proof.box) && proof.box.every((n, side) => Math.min(1, Math.max(0, n)) === box[side]));
  const [words, value] = [plainText(line && line.text), plainText(finding.answer)];
  const at = value ? words.lastIndexOf(value) : -1;
  return at >= 0 && /^[^\p{L}\p{N}]*\p{L}/u.test(words.slice(at + value.length));
}

const spotWords = (finding) => 'Show finding: ' + nameOf(finding) + ', ' + statusWords(finding) + (state.choices[finding.key] ? ', ' + YOURS.toLowerCase() : '');

/* Problems are ringed in red, a corrected misreading in grey. Confirmed values have a gold tick, and what a person settled has a blue one. */
function drawMarks() {
  const spots = [];
  const pens = [];
  const after = (index) => (node) => { node.style.setProperty('--n', index); return node; };
  for (const finding of state.findings) {
    const tab = tabOf(finding);
    for (const box of boxesOf(finding)) {
      const [left, top, right, bottom] = box;
      spots.push({ finding, box, area: (right - left) * (bottom - top) });
      if (tab === 'problem' || wasCorrected(finding)) {
        const ring = after(pens.filter((pen) => pen.matches('.ring')).length)(handRing(box, tab === 'problem' ? ringLook(finding) : tab, state.result.document, spots.length));
        ring.dataset.key = finding.key;
        pens.push(ring);
      }
      const yours = Boolean(state.choices[finding.key]) && !state.choices[finding.key].problem;  // a decided problem says so in the list
      if (tab !== 'confirmed' && !yours) continue;
      const tick = after(pens.length)(el('span', { class: 'tick ' + (yours ? 'yours' : 'confirmed'), 'data-key': finding.key }, mark('tick')));
      // Inside a sentence the next word follows at once, so there the tick is small and stands above the end of the value.
      const inside = tab !== 'problem' && goesOn(finding, box);
      tick.classList.toggle('above', inside);
      tick.style.left = Math.min(0.965, right + (inside ? 0 : tab === 'problem' ? 0.034 : 0.012)) * 100 + '%';
      tick.style.top = (inside ? top : (top + bottom) / 2) * 100 + '%';
      pens.push(tick);
    }
  }
  // Large areas first, so small ones stay on top and can be clicked.
  const buttons = [...spots].sort((a, b) => b.area - a.area).map((spot) => {
    const button = el('button', { type: 'button', class: 'spot ' + tabOf(spot.finding), 'data-key': spot.finding.key, 'aria-label': spotWords(spot.finding), onclick: (event) => pickSpot(event, spot, spots) });
    place(button, spot.box);
    return button;
  });
  $('marks').replaceChildren(...pens, ...buttons);
  drawRings();
}

/* When several findings share a place, clicking it again moves to the next one. */
function pickSpot(event, spot, spots) {
  let target = spot.finding;
  if (event.detail) {
    const page = $('page').getBoundingClientRect();
    const [across, down] = [(event.clientX - page.left) / page.width, (event.clientY - page.top) / page.height];
    const [x, y] = turnedBox([across, down, across, down], (360 - turnNow()) % 360, 1, 1);
    const found = [...new Set(spots.filter(({ box }) => x >= box[0] && x <= box[2] && y >= box[1] && y <= box[3]).sort((a, b) => a.area - b.area).map(({ finding }) => finding))];
    if (found.length) target = found[(found.findIndex(({ key }) => key === state.selected) + 1) % found.length];
  }
  goTo(target.key);
}

/* The red rings stay. The open value has a ring of its own if it has none, and its problem stands out. */
function drawRings() {
  const finding = findingByKey(state.selected);
  const row = finding && rowOf(finding);
  for (const ring of $('marks').querySelectorAll('.ring.own')) ring.remove();
  for (const ring of $('marks').querySelectorAll('.ring[data-key]')) {
    ring.classList.toggle('faint', Boolean(finding) && rowOf(findingByKey(ring.dataset.key)) !== row);
    ring.classList.toggle('now', ring.dataset.key === state.selected);
  }
  const own = finding && !$('marks').querySelector('.ring.now') ? boxesOf(finding).map((box, index) => handRing(box, (finding.asked || { tab: tabOf(finding) }).tab + ' own', state.result.document, index + 2)) : [];
  $('marks').prepend(...own);
  for (const tick of $('marks').querySelectorAll('.tick.confirmed')) tick.hidden = tick.dataset.key === state.selected;
}
const ringNow = () => $('marks').querySelector('.ring.now, .ring.own');

function setZoom(zoom) {
  state.zoom = Math.min(4, Math.max(1, zoom));
  $('page').style.setProperty('--zoom', state.zoom);
  $('zoom-out').setAttribute('aria-disabled', state.zoom <= 1);
  $('zoom-in').setAttribute('aria-disabled', state.zoom >= 4);
  showPlace(true);
}

/* Moves the page to the open value: all its places if they fit, else the first one, from its start. */
function showPlace(at_once) {
  const rings = [...$('marks').querySelectorAll('.ring.now, .ring.own')].map((ring) => turnedBox([ring.offsetLeft, ring.offsetTop, ring.offsetLeft + ring.offsetWidth, ring.offsetTop + ring.offsetHeight], turnNow(), $('page').offsetWidth, $('page').offsetHeight));
  const view = $('viewport');
  if (rings.length) {
    const scrollTo = (low, high, room) => {
      const at = (list) => [Math.min(...list.map((ring) => ring[low])), Math.max(...list.map((ring) => ring[high]))];
      const [start, end] = [at(rings), at(rings.slice(0, 1))].find(([from, to]) => to - from <= room) || [at(rings.slice(0, 1))[0], null];
      return end === null ? start : (start + end - room) / 2;
    };
    view.scrollTo({ left: scrollTo(0, 2, view.clientWidth), top: scrollTo(1, 3, view.clientHeight), behavior: at_once || calmMotion() ? 'auto' : 'smooth' });
  }
  moveThread();
}

/* A fine line from the ring to the piece of paper beside its finding. Wide screens only. */
function moveThread() {
  const thread = $('thread');
  thread.replaceChildren();
  const finding = !$('view-result').hidden && !state.talking && findingByKey(state.selected);
  const ring = finding && ringNow();
  // Only to a piece that nothing stands before. A line across another piece would look as if its value was crossed out.
  const piece = finding && $('findings').querySelector('.open .place > .piece:first-child .cutting');
  if (!ring || !piece || !thread.checkVisibility()) return;
  const [from, to, view] = [ring, piece, $('viewport')].map((node) => node.getBoundingClientRect());
  const [y, end] = [(from.top + from.bottom) / 2, (to.top + to.bottom) / 2];
  if (y < view.top || y > view.bottom || from.right > view.right || end < 0 || end > window.innerHeight || to.left < view.right) return;
  const bend = (to.left - view.right) * 0.55;
  thread.setAttribute('class', tabOf(finding));
  thread.append(...drawn('0 0 1 1', '', ['path', { class: 'on-paper', d: `M${from.right} ${y}H${view.right}` }],
    ['path', { d: `M${view.right} ${y}C${view.right + bend} ${y} ${to.left - bend} ${end} ${to.left - 7} ${end}` }]).children);
}

/* ---------- the findings ---------- */

/* The counts as data. Each one leads to its table. */
function drawCounts() {
  const open = inTab('check').filter((finding) => !state.choices[finding.key]).length;
  const parts = [[inTab('confirmed').length, 'confirmed', 'confirmed'], [open, 'to check', 'check'], [inTab('check').length - open, 'checked by you', 'check yours']].filter(([n]) => n);
  $('counts').hidden = !state.findings.some((finding) => finding.answer);
  $('counts').replaceChildren(...parts.flatMap(([n, words, look], index) => [index ? el('span', { 'aria-hidden': 'true' }, '•') : '',
    el('button', { type: 'button', class: look, onclick: () => { $('table-' + look.split(' ')[0]).scrollIntoView({ block: 'start', behavior: calmMotion() ? 'auto' : 'smooth' }); } }, el('b', null, String(n)), ' ' + words)]));
}
/* The counts of a page with one problem stand after it, so that the headline and its explanation are together. */
function drawPanel() {
  drawCounts();
  drawChatButton();
  $('listing').classList.toggle('one-problem', rowsOf('problem').length === 1 && !inTab('check').some((finding) => finding.misread));
  $('listing').hidden = state.talking;
  $('chat').hidden = !state.talking;
  // If nothing at all was read, a table with one empty row says nothing. How it was checked is still there.
  if (notRead(state.result)) { $('findings').replaceChildren(...state.findings.map((finding) => el('article', { class: 'finding', id: finding.key }, howChecked(finding)))); return; }
  $('findings').replaceChildren(...rowsOf('problem').map(problemBlock), ...[['check', 'To check'], ['confirmed', 'Confirmed']].filter(([tab]) => inTab(tab).length).map(tableOf));
}

const isOpen = (finding) => Boolean(state.selected) && Boolean(findingByKey(state.selected)) && rowOf(findingByKey(state.selected)) === finding;

/* One problem: what does not fit, its values, and what the person says; see problem.js. The only problem of a page is always open. */
function problemBlock(finding) {
  const { key } = finding;
  const alone = rowsOf('problem').length === 1;
  const open = alone || isOpen(finding);
  const problem = problemOf(finding);
  const spoken = el('span', { class: 'visually-hidden' }, ' ' + trackWord(finding) + ', ' + statusWords(finding));
  const sentence = [icon('problem'), el('span', null, titleOf(problem)), spoken];
  // The headline of the page already names an only problem.
  const named = alone && $('result-title').textContent === titleOf(problem);
  return el('article', { class: 'finding problem' + (open ? ' open' : '') + (named ? ' named' : ''), id: key, 'aria-label': named ? titleOf(problem) : null },
    named ? spoken : el('h2', null, alone ? el('span', { class: 'finding-head' }, ...sentence)
      : el('button', { type: 'button', class: 'finding-head', 'aria-expanded': String(open), 'aria-controls': key + '-body', onclick: () => toggle(finding) }, ...sentence)),
    el('div', { class: 'finding-body', id: key + '-body', hidden: !open }, ...(open ? [...drawProblem(finding), preparedNote(finding), howChecked(finding)].filter(Boolean) : [])));
}

/* A plain table. Lines without a label, such as "Page 1 of 2", are folded away at its end. */
function tableOf([tab, words]) {
  const rows = inTab(tab);
  const open = rows.filter(({ key }) => !state.choices[key]).length;
  const title = tab !== 'check' ? words : !rows.some(needsPerson) ? 'Not read' : open ? words : YOURS;
  const named = rows.filter((finding) => tab !== 'check' || !isUnnamed(finding));
  const unnamed = rows.filter((finding) => !named.includes(finding));
  return el('section', { class: 'table' + (tab === 'confirmed' ? ' confirmed' : ''), id: 'table-' + tab, 'aria-labelledby': 'title-' + tab },
    el('h2', { id: 'title-' + tab }, title, ' ', el('span', null, String(tab === 'check' && open ? open : rows.length))), ...named.map(rowOfTable),
    unnamed.length ? el('details', { class: 'fold unnamed', open: !named.length || unnamed.some(isOpen) }, el('summary', null, 'Other text on the page (' + unnamed.length + ')'), ...unnamed.map(rowOfTable)) : null);
}

/* Label, value and a word about it. The row opens on click. */
function rowOfTable(finding) {
  const { key, suggestion } = finding;
  const tab = tabOf(finding);
  const open = isOpen(finding);
  const choice = state.choices[key];
  const word = choice ? YOURS : tab === 'confirmed' ? 'Confirmed' : finding.misread ? (wasCorrected(finding) ? 'Misread' : 'Please check') : { unreadable: 'No clear answer', hard: 'Hard to read' }[groupOf(finding)] || 'Please check';
  return el('article', { class: 'finding' + (open ? ' open' : ''), id: key },
    el('h3', null, el('button', { type: 'button', class: 'finding-head', 'aria-expanded': String(open), 'aria-controls': key + '-body', onclick: () => toggle(finding) },
      el('span', { class: 'finding-label' + (isUnnamed(finding) ? ' visually-hidden' : '') }, text(finding.label)),
      el('span', { class: 'finding-answer' }, ...(choice && !sameWords(choice.value, finding.answer) ? [short(choice.value)] : wasCorrected(finding) ? [el('s', null, text(suggestion.from)), ' ' + text(suggestion.to)] : [text(finding.answer) || 'No answer'])),
      el('span', { class: 'status ' + (choice ? 'yours' : tab) }, icon(choice ? 'yours' : tab), word),
      el('span', { class: 'visually-hidden' }, ', ' + trackWord(finding) + ', ' + statusWords(finding)))),
    el('div', { class: 'finding-body', id: key + '-body', hidden: !open }, ...(open ? [placeOf(finding), el('p', { class: 'reason' }, whyShort(finding)), preparedNote(finding), decide(finding), howChecked(finding)].filter(Boolean) : [])));
}

const preparedNote = (finding) => (text(finding.answer) && isSample() ? el('p', { class: 'hint' }, wasCorrected(finding) ? PREPARED_MISREAD : 'This is a prepared sample answer, not one read by Patram.') : null);
function toggle(finding) {
  select(isOpen(finding) ? null : finding.key);
  $(finding.key).querySelector('.finding-head').focus({ preventScroll: true });
}

/* A piece is as wide as its picture needs. */
function sized(piece, picture) {
  if (picture) piece.style.setProperty('--ratio', picture.style.getPropertyValue('--ratio'));
  return piece;
}

/* The marked place, cut out large. If nobody knows the place, the words it was read from are given, and nothing is guessed. */
function placeOf(finding) {
  const pieces = boxesOf(finding).map((box) => cutting(box)).filter(Boolean);
  if (pieces.length) return el('div', { class: 'place' }, ...pieces.map((picture) => sized(el('span', { class: 'piece' }, picture), picture)));
  const quote = finding.proof.map(({ text: words }) => text(words)).find(Boolean);
  return el('div', { class: 'whole' },
    el('p', { class: 'soft' }, 'The place on the page is not known.', ...(quote && !sameWords(quote, finding.answer) ? [' It was read from ', el('q', null, short(quote)), '.'] : [])),
    el('img', { src: state.lastRequest.image, alt: 'The whole page' }));
}

/* A piece cut from the picture of the document, with a little of what is around it. */
function cutting(box, page = state.result.document, image = state.lastRequest.image) {
  const { width, height } = page || {};
  if (!box || !(width > 0) || !(height > 0)) return null;
  const [left, top, right, bottom] = box;
  const tall = (bottom - top) * height;
  const from = { x: Math.max(0, left - tall * 0.3 / width), y: Math.max(0, top - tall * 0.22 / height) };
  const to = { x: Math.min(1, right + tall * 0.6 / width), y: Math.min(1, bottom + tall * 0.22 / height) };
  const [w, h] = [to.x - from.x, to.y - from.y];
  const img = el('img', { src: image, alt: '' });
  const piece = el('span', { class: 'cutting', 'aria-hidden': 'true' }, img);
  piece.style.aspectRatio = w * width + ' / ' + h * height;
  piece.style.setProperty('--ratio', w * width / (h * height));
  img.style.width = 100 / w + '%';
  img.style.left = -from.x / w * 100 + '%';
  img.style.top = -from.y / h * 100 + '%';
  img.addEventListener('error', () => piece.remove());
  return piece;
}

/* When two texts are nearly the same, the letters that differ are marked. */
function differing(value, other) {
  const [a, b] = [[...text(value)], [...text(other)]];
  const different = a.map((letter, index) => letter !== b[index]);
  if (a.length !== b.length || a.length < 5 || different.filter(Boolean).length > a.length / 4) return [text(value) || 'Nothing'];
  return a.map((letter, index) => (different[index] ? el('mark', null, letter) : letter));
}

/* Patram can repair a misspelt name while it reads. Asked for single letters, it gives what is printed. If that was
   found, these are the two readings of one place: { first, letters }. */
function spelledOf(finding) {
  for (const step of finding.steps) {
    const found = step.tool === 'zoom_in' && step.result === 'disagrees' && /^Letter by letter, a close-up says (.+), not (.+)\.$/.exec(text(step.detail));
    if (found) return { letters: found[1], first: found[2] };
  }
  return null;
}

/* The proof that belongs to each side of a conflict: [left, right], with null where that is not certain. */
function proofOfSides(finding) {
  const { conflict, proof, field_keys: keys } = finding;
  const says = (quote, value) => Boolean(text(value)) && text(quote.text).toLowerCase().includes(text(value).toLowerCase());
  const only = (value, other) => { const found = proof.filter((quote) => says(quote, value) && !says(quote, other)); return found.length === 1 ? found[0] : null; };
  if (!conflict) return [proof[0] || null, null];
  const twin = relatedTo(finding).find((other) => text(other.answer) === text(conflict.right));
  // The first reading can give both places alike. Then they are in the order of the details.
  if (proof.length === 2 && Array.isArray(keys) && keys.length === 2 && !only(conflict.left, conflict.right) && !only(conflict.right, conflict.left)) return proof;
  return [only(conflict.left, conflict.right) || (proof.length === 1 ? proof[0] : null), only(conflict.right, conflict.left) || (twin && twin.proof[0]) || null];
}

/* ---------- how it was checked ---------- */

/* "Agrees" is kept for a check that confirms the value, and for the reader's own text and close-ups. */
const resultWords = (step) => (tests(step) && !step.confirms ? 'Fits' : STEP_RESULTS[step.result]);
function toolName(step) {
  const name = Object.hasOwn(TOOLS, step.tool) ? TOOLS[step.tool] : text(step.tool) || 'Step';
  return name + (isSample() && step.result !== 'cannot_tell' && READER_TOOLS.includes(step.tool) ? ' (prepared answer)' : '');
}

/* The decision of the engine in its own words, the whole reason, and every step that was taken. */
function howChecked(finding) {
  const reason = text(finding.reason);
  return el('details', { class: 'fold how-checked', ontoggle: moveThread }, el('summary', null, 'How this was checked'),
    el('p', null, finding.asked && !finding.asked.exact ? 'About the reading only. ' : null, el('b', null, trackWord(finding) + ': '), statusWords(finding).toLowerCase() + '.' + (reason && reason !== whyShort(finding) ? ' ' + reason : '')),
    finding.steps.length ? el('ol', null, ...finding.steps.map((step) => {
      const known = Object.hasOwn(STEP_RESULTS, step.result);
      return el('li', null, icon({ agrees: 'done', disagrees: 'problem', cannot_tell: 'check' }[step.result] || 'info'), el('div', null, el('b', null, toolName(step)), known ? el('span', { class: 'soft' }, ' ' + resultWords(step)) : null, el('p', null, text(step.detail))));
    })) : null);
}

/* ---------- opening a value ---------- */

function select(key) {
  const finding = findingByKey(key);
  const before = key && $(key) ? $(key).getBoundingClientRect().top : null;
  const wasOpen = Boolean(finding) && isOpen(rowOf(finding));
  state.selected = key;
  if (state.findings.includes(finding)) state.talking = false;
  drawPanel();
  drawRings();
  if (before !== null && $(key)) window.scrollBy({ top: $(key).getBoundingClientRect().top - before, behavior: 'instant' });  // what closes above must not move the one that was chosen
  if (finding && !wasOpen && $(rowOf(finding).key)) $(rowOf(finding).key).classList.add('fresh');
  showPlace();
}

function goTo(key) {
  const finding = findingByKey(key);
  if (tabOf(finding) === 'problem' && !state.correcting) {
    const at = problemOf(rowOf(finding)).rows.findIndex((row) => row.finding === finding);
    state.picked = at < 0 ? null : { key: rowOf(finding).key, row: at };
  }
  select(key);
  const row = $(rowOf(finding).key);
  (row.querySelector('.sum-row[aria-pressed=true], button.finding-head, .check button') || $('result-title')).focus({ preventScroll: true });
  row.scrollIntoView({ block: 'nearest', behavior: calmMotion() ? 'auto' : 'smooth' });
}

function setUpView() {
  $('pages-stop').addEventListener('click', () => stopRest(state.pages));
  $('pages-found').addEventListener('click', () => { openPage(state.pages.list.indexOf(state.pages.found)); $('result-title').focus({ preventScroll: true }); });
  $('result-action').addEventListener('click', () => { state.wantsSample = $('result-action').textContent === 'Try a sample'; startOver(); });
  $('zoom-in').addEventListener('click', () => setZoom(state.zoom * 1.5));
  $('zoom-out').addEventListener('click', () => setZoom(state.zoom / 1.5));
  $('turn').addEventListener('click', turnPage);
  $('page-img').addEventListener('load', () => { if (!state.pages) return; applyTurn(); showPlace(true); });
  $('page-img').addEventListener('error', () => { $('page').hidden = true; $('page-missing').hidden = false; });
  for (const node of [window, $('viewport')]) node.addEventListener('scroll', moveThread, { passive: true });
  document.addEventListener('click', (event) => { if (!$('take').contains(event.target)) $('take').open = false; });
  $('take').addEventListener('keydown', (event) => { if (event.key === 'Escape' && $('take').open) { event.stopPropagation(); $('take').open = false; $('take').querySelector('summary').focus(); } });
}
