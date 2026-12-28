'use strict';
/* Kasauti web page. Follows docs/API_CONTRACT.md. This file is the start page, the working page and the reports. view.js shows the result, check.js is what a person decides, chat.js the questions, set.js several documents together.
   All text from the API, documents and users is inserted as text, never as HTML. */

const MAX_BYTES = 15 * 1024 * 1024;
const IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/webp'];
const MAX_RECORDS_BYTES = 2 * 1024 * 1024;
/* standin: prepared answers. recorded: real ones, saved. unread: there is no answer. */
const NOTICES = {
  standin: { strong: 'Sample mode: Patram is not connected yet.', rest: 'These answers were prepared in advance; the checks are real.' },
  recorded: { strong: 'These are Patram’s real answers, recorded earlier on a GPU.', rest: 'The checks run now.' },
  unread: { strong: 'Patram has not read this document.', rest: 'This copy of Kasauti only has answers recorded earlier, for the made-up documents and the pages of our own tests.' },
};
/* Fields the page can do without. Each name is used only here, so a change in the API is one line.
   cutOff: the reply was cut off, or a part of it could not be put into values. The server does not say which. */
const OPTIONAL = {
  cutOff: (result) => Boolean(result.document) && result.document.complete === false,
  hardToRead: (finding) => finding.unclear === true,
};
const PREPARED_MISREAD = 'This misread was prepared for the demonstration. Patram did not make it.';
const TYPED_FILE = 'Typed file';
const LONG_TEXT = 48;

/* Every finding has one outcome, set by the backend. Groups and counts use nothing else. */
const OUTCOMES = {
  problem: { words: 'Needs your attention' },
  unreadable: { words: 'No clear answer' },
  hard: { words: 'Hard to read, please check' },  // part of "unchecked"
  unchecked: { words: 'Not independently checked' },
  accepted: { words: 'Passed' },
};
/* The three words of the competition track, for the status that the engine gives every value. */
const STATUSES = { accept: 'Accept', review: 'Review', abstain: 'Abstain' };
const trackWord = (finding) => STATUSES[finding.status] || 'Review';
const TOOLS = {
  read: 'Read the page',
  find_proof: 'Looked for proof on the page',
  check_logic: 'Checked the logic',
  compare: 'Compared the details',
  zoom_in: 'Looked closer',
  second_reader: 'Asked another reader',
};
const READER_TOOLS = ['read', 'find_proof', 'zoom_in'];
const STEP_RESULTS = { agrees: 'Agrees', disagrees: 'Does not agree', cannot_tell: 'Could not tell' };

const $ = (id) => document.getElementById(id);

const state = {
  file: null,
  fileUrl: null,
  pages: null,       // the pages that were checked together; one image is one page; see pdf.js
  papers: [],        // two or more chosen images, as { file, url }; then "file" is empty
  known: [],         // names of the details found when the whole document was checked
  home: null,        // the reader of the app itself, for the notice on the start page
  records: null,
  lastRequest: null,
  controller: null,
  timer: null,
  result: null,
  mode: 'standin',   // anything that is not clearly "live" or "recorded" is treated as sample answers
  choices: {},       // finding key -> { value, how }: what a person decided; see check.js and problem.js
  picked: null,      // { key, row }: the value of a problem that is shown large
  correcting: null,  // { key, values }: the problem whose values a person is correcting
  selected: null,    // key of the open finding
  zoom: 1,
};

/* ---------- small helpers ---------- */

function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? '' : value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

const text = (value) => (value === null || value === undefined ? '' : String(value));
const isLong = (value) => text(value).length > LONG_TEXT || text(value).includes('\n');
const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many);
const announce = (message) => { $('live').textContent = message; };
const calmMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

function showView(name) {
  for (const view of ['start', 'working', 'result', 'set']) $('view-' + view).hidden = view !== name;
  $('start-over').hidden = name === 'start';
  $('back-to-set').hidden = !(name === 'result' && openFromSet());
  $('sample-notice').hidden = true;
  $('take').hidden = !['result', 'set'].includes(name);
  $('ask-open').hidden = true;  // shown again where something can be asked; see drawChatButton
  $('take').open = false;
  document.title = { start: 'Kasauti', working: 'Checking - Kasauti', result: 'Result - Kasauti', set: 'Comparison - Kasauti' }[name];
  window.scrollTo(0, 0);
}

/* Only recorded answers exist, and there is none for this document. */
const notRead = (result) => Boolean(result && result.reader) && result.reader.mode === 'recorded' && (result.document || {}).type === 'Unknown'
  && result.findings.every((finding) => !text(finding.answer));

/* The day on which Patram gave the saved answers, if the reader's name has it. */
const savedOn = (reader) => (/saved on ([^)]+)\)/.exec(text(reader && reader.name)) || [])[1];

/* Whose answers these are. The line under the document says it in a few words, the reports in full. */
function showMode(reader, unread = false, days = [savedOn(reader)]) {
  const mode = reader && reader.mode;
  state.mode = mode === 'live' || mode === 'recorded' ? mode : 'standin';
  let notice = NOTICES[unread ? 'unread' : state.mode];
  const when = days.length && days.every(Boolean) ? ' on ' + [...new Set(days)].join(' and ') : '';
  if (!unread && state.mode === 'recorded' && when) notice = { ...notice, strong: 'These are Patram’s real answers, recorded on a GPU' + when + '.' };
  state.notice = notice;
  const plain = !unread && !isSample();
  for (const line of document.querySelectorAll('.source')) {
    line.textContent = unread ? 'Patram has not read this document' : isSample() ? 'Sample mode: prepared answers, not read by Patram' : 'Read by Patram ' + (state.mode === 'live' ? 'just now' : when.trim() || 'earlier');
    line.classList.toggle('label', !plain);
  }
}
/* The start page. It shows no answers yet, so only prepared ones are named there. */
function showHome() {
  showMode(state.home);
  $('sample-notice').hidden = !isSample();
  if (isSample()) $('sample-notice').replaceChildren(el('p', null, el('strong', null, state.notice.strong), ' ' + state.notice.rest));
}
const isSample = () => state.mode === 'standin';

/* ---------- talking to the backend ---------- */

class ApiError extends Error {
  constructor(kind, message, status, code) {
    super(message);
    this.kind = kind;
    this.status = status;
    this.code = code;
  }
}

async function api(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new ApiError('offline', '');
  }
  let body = null;
  try {
    body = await response.json();
  } catch (error) {
    if (error.name === 'AbortError') throw error;
  }
  if (!response.ok) {
    const { message, code } = (body && body.error) || {};
    throw new ApiError('server', plainTrouble(text(message)), response.status, text(code));
  }
  if (!body || typeof body !== 'object') throw new ApiError('unusable', '');
  return body;
}

async function loadStart() {
  const box = $('samples-state');
  box.className = 'notice';
  box.hidden = false;
  box.replaceChildren(el('p', null, 'Loading the documents.'));
  api('/api/health').then(
    (health) => { state.home = health.reader; if (!$('view-start').hidden) showHome(); },
    () => {},
  );
  try {
    const { samples } = await api('/api/samples');
    const list = Array.isArray(samples) ? samples : [];
    $('samples-list').replaceChildren(...list.map(sampleItem));
    box.hidden = list.length > 0;
    box.replaceChildren(el('p', null, 'There are no example documents here. You can still choose your own image.'));
  } catch (error) {
    $('samples-list').replaceChildren();
    box.className = 'notice bad';
    box.replaceChildren(
      el('p', null, el('strong', null, error.kind === 'offline' ? 'Kasauti’s server cannot be reached.' : 'The example documents could not be loaded.')),
      el('p', null, error.kind === 'offline' ? 'Check that it is running and that you are connected, then try again.' : 'You can still choose your own image, or try loading them again.'),
      el('button', { type: 'button', class: 'button', onclick: loadStart }, 'Try again'),
    );
  }
}

/* One sample as a card: its picture, its name, and a few words. */
function card(look, pictures, title, words, open, tag) {
  const images = pictures.map((src) => {
    const img = el('img', { src, alt: '', loading: 'lazy' });
    img.addEventListener('error', () => img.remove());
    return img;
  });
  return el('li', null, el('button', { type: 'button', class: 'card ' + look, onclick: open },
    el('span', { class: 'card-picture', 'aria-hidden': 'true' }, ...images), el('strong', null, title), el('span', { class: 'hint' }, words, tag ? el('b', { class: 'tag' }, tag) : null)));
}
const sampleItem = (sample) => card('sample', [text(sample.image_url)], text(sample.title), text(sample.description), () => investigateSample(sample), sample.has_records && 'With a typed file');

/* ---------- start form ---------- */

function formError(message) {
  $('form-error').hidden = !message;
  $('form-error').replaceChildren(message ? el('p', null, message) : '');
}

/* An image that a result still shows is kept until the next investigation. */
function releaseImage(url) {
  if (url && !(state.lastRequest && state.lastRequest.image === url)) URL.revokeObjectURL(url);
}

function fileProblem(file) {
  if (!IMAGE_TYPES.includes(file.type)) return '“' + file.name + '” is not a PDF and not a PNG, JPEG or WebP image. Save or photograph the page in one of these formats and choose that.';
  if (file.size > MAX_BYTES) return '“' + file.name + '” is larger than 15 MB. Choose a smaller copy of the image.';
  return file.size === 0 ? '“' + file.name + '” is empty. Choose another image.' : '';
}

const weightOf = (file) => (file.size < 1024 * 1024 ? Math.max(1, Math.round(file.size / 1024)) + ' KB' : (file.size / 1024 / 1024).toFixed(1) + ' MB');

function setFile(file) {
  const problem = file ? fileProblem(file) : '';
  if (problem) return formError(problem);
  formError('');
  forgetPdf();
  releaseImage(state.fileUrl);
  state.file = file;
  state.fileUrl = file ? URL.createObjectURL(file) : null;
  $('drop-empty').hidden = !!file;
  $('chosen').hidden = !file;
  $('remove-file').hidden = !file;
  $('file-label').textContent = file ? 'Choose another file' : 'Choose a file';
  $('add-file').hidden = !file || !sets.available;
  $('remove-file').textContent = 'Remove';
  if (!file) { $('chosen-img').removeAttribute('src'); return; }
  $('chosen-img').src = state.fileUrl;
  $('chosen-name').textContent = file.name;
  $('chosen-size').textContent = weightOf(file);
  announce(file.name + ' chosen.');
}

function setRecords(file) {
  if (file && file.size > MAX_RECORDS_BYTES) return formError('“' + file.name + '” is larger than 2 MB. Choose a smaller typed results file.');
  if (file && !/\.(csv|xlsx)$/i.test(file.name)) {
    return formError('“' + file.name + '” is not a CSV or Excel (.xlsx) file. Save the typed results in one of those formats and choose it again.');
  }
  formError('');
  state.records = file;
  $('records-name').textContent = file ? file.name : '';
  $('records-box').querySelector('.file-icon').textContent = file && /xlsx$/i.test(file.name) ? 'XLS' : 'CSV';
  $('records-box').hidden = !file;
  if (file) announce(file.name + ' chosen. Your document is compared with it.');
}

/* A typed results file may come together with the document. It gets a card of its own, and the document is compared with it. */
function takeFiles(files, adding) {
  const isTyped = (file) => /\.(csv|xlsx)$/i.test(file.name);
  const typed = files.find(isTyped);
  const papers = files.filter((file) => !isTyped(file));
  if (papers.length || !typed) chooseFiles(papers, adding);
  if (typed) setRecords(typed);
}

/* What was chosen is used once. The next investigation starts from an empty form. */
function clearForm() {
  setPapers([]);
  setFile(null);
  setRecords(null);
}

function setUpForm() {
  $('file').addEventListener('change', (event) => { takeFiles([...event.target.files], sets.adding); sets.adding = false; event.target.value = ''; });
  $('file').addEventListener('cancel', () => { sets.adding = false; });
  $('add-file').addEventListener('click', () => { sets.adding = true; $('file').click(); });
  $('remove-file').addEventListener('click', () => { setPapers([]); setFile(null); $('file').focus(); });
  $('remove-records').addEventListener('click', () => { setRecords(null); $('file').focus(); });
  $('chosen-img').addEventListener('error', () => {
    if (!state.file) return;
    const name = state.file.name;
    setFile(null);
    formError('“' + name + '” could not be opened as an image. It may be damaged. Choose another copy.');
  });

  document.addEventListener('dragover', (event) => {
    event.preventDefault();
    $('drop').classList.add('over');
  });
  document.addEventListener('dragleave', (event) => { if (!event.relatedTarget) $('drop').classList.remove('over'); });
  document.addEventListener('drop', (event) => {
    event.preventDefault();
    $('drop').classList.remove('over');
    if ($('view-start').hidden) return;
    const files = [...event.dataTransfer.files];
    takeFiles(files, sets.available);  // papers are laid beside those already there
  });

  $('show-samples').addEventListener('click', () => {
    const open = $('samples').hidden;
    $('samples').hidden = !open;
    $('show-samples').setAttribute('aria-expanded', open);
    if (!open) return;
    $('samples').scrollIntoView({ block: 'start', behavior: calmMotion() ? 'auto' : 'smooth' });
    $('samples-title').focus({ preventScroll: true });
  });
  $('form').addEventListener('submit', (event) => {
    event.preventDefault();
    if (state.papers.length) {
      investigateSet({ documents: state.papers.map(({ file, url }) => ({ file, image: url, name: file.name })), records: state.records });
      return;
    }
    if (pdf.opening) return formError('The PDF is still being opened. Please wait a moment.');
    if (pdf.file) {
      if (!pdf.chosen.length) return formError('Choose at least one page of the PDF.');
      formError('');
      investigatePages({ pdf: pdf.file, pages: pdf.chosen, name: pdf.file.name, preview: $('pdf-list').querySelector('input:checked ~ img').src, question: '', records: state.records });
      return;
    }
    if (!state.file) {
      formError('Choose a PDF or an image of the document first, or try one of the made-up documents.');
      $('file').focus();
      return;
    }
    formError('');
    investigate({ file: state.file, image: state.fileUrl, name: state.file.name, question: '', records: state.records });
  });
}

/* A sample uses only its own files. Nothing is taken from the form. */
function investigateSample(sample) {
  formError('');
  investigate({
    sampleId: sample.id, image: text(sample.image_url), name: text(sample.title), question: '', records: null,
  });
}

/* ---------- working and failed ---------- */

/* A request holds everything that was chosen for one investigation: the document, question and typed file. */
async function ask(request, signal) {
  const body = new FormData();
  if (request.file) body.append('file', request.file); else body.append('sample_id', request.sampleId);
  if (request.question) body.append('question', request.question);
  if (request.records) body.append('records', request.records);
  const result = await api('/api/investigate', { method: 'POST', body, signal });
  if (!Array.isArray(result.findings) || !result.findings.every((finding) => finding && Object.hasOwn(OUTCOMES, finding.outcome))) throw new ApiError('unusable', '');
  return result;
}

async function investigate(request) {
  forgetSet();
  forgetPages();
  const before = state.lastRequest;
  state.lastRequest = request;
  if (before && before.image !== request.image && before.image !== state.fileUrl && before.file) releaseImage(before.image);
  state.result = null;
  if (!inHistory()) history.pushState({ kasauti: true }, '');
  const controller = new AbortController();
  state.controller = controller;
  showWorking(request);
  try {
    const result = await ask(request, controller.signal);
    if (state.controller !== controller) return;
    keepSingle(result, request);
    openPage(0, true);
    clearForm();
  } catch (error) {
    if (state.controller === controller) showFailure(error);
  } finally {
    if (state.controller === controller) stopWorking();
  }
}

function stopWorking() {
  clearInterval(state.timer);
  clearTimeout(state.step);
  state.controller = null;
}

/* The pages in the middle. The one being checked is in front; those before and after it stand beside it. */
function drawScan(images, at = 0) {
  $('working-pages').replaceChildren(...images.map((src) => {
    const img = el('img', { src, alt: '' });
    const page = el('div', { class: 'scan' }, img, el('span', { class: 'sweep' }, el('i'), el('i')));
    img.addEventListener('load', () => { page.style.setProperty('--shape', img.naturalWidth / img.naturalHeight); shapeInTheMiddle(); });
    return page;
  }));
  $('working-pages').style.setProperty('--many', images.length);
  moveScan(at);
}

/* The other pages keep clear of the one in the middle, also if that one is much wider. */
function shapeInTheMiddle() {
  const now = $('working-pages').querySelector('.now');
  if (now) $('working-pages').style.setProperty('--now-shape', now.style.getPropertyValue('--shape') || .707);
}

/* What is going on, as two steps. Saved answers are there at once, so the second step follows soon. A live Patram reads again
   while Kasauti checks, and the page is not told when one ends, so both steps stand as going on. */
function startSteps() {
  const live = state.home && state.home.mode === 'live';
  const view = $('view-working');
  $('step-read').textContent = live ? 'Patram is reading' : isSample() ? 'Loading the sample reading' : 'Loading Patram’s reading';
  view.dataset.step = live ? 'both' : 'read';
  clearTimeout(state.step);
  if (!live) state.step = setTimeout(() => { view.dataset.step = 'check'; }, 1500);
}
function moveScan(at) {
  startSteps();
  [...$('working-pages').children].forEach((page, index) => {
    page.style.setProperty('--from-now', index - at);
    page.classList.toggle('now', index === at);
  });
  shapeInTheMiddle();
}

/* Only what is known is said: which page, and for how long. The line over the page shows that the work goes on, not how far it is. */
function showWorking(request) {
  showView('working');
  $('view-working').classList.add('scanning');
  const many = request.documents ? request.documents.length : 0;
  drawScan(many ? request.documents.map(({ image }) => image) : [request.image]);
  $('working-pages').classList.toggle('together', many > 0);
  $('working-title').textContent = many ? many + ' documents' : 'One page';
  $('working-text').textContent = '';
  $('working-next').textContent = request.question ? '“' + request.question + '”' : '';
  $('working-actions').replaceChildren(el('button', { type: 'button', class: 'link', onclick: startOver }, 'Stop'));
  const started = Date.now();
  const tick = () => {
    const seconds = Math.floor((Date.now() - started) / 1000);
    $('working-time').textContent = seconds < 2 ? '' : seconds + ' s';
  };
  clearInterval(state.timer);
  state.timer = setInterval(tick, 1000);
  tick();
  announce(many ? 'Checking ' + many + ' documents.' : 'Checking this document.');
  $('working-title').focus({ preventScroll: true });
}

/* The server says this when Patram's reply holds nothing usable, as for a blank page. Trying the same page again seldom helps. */
const NOTHING_USABLE = 'Patram gave no usable text for this page. It may be blank, or a picture without text.';
function plainTrouble(message) { return message.startsWith("Patram's reply could not be understood") ? NOTHING_USABLE : message; }

/* What went wrong: { title, words, back }. back: trying the same again cannot help, so the way leads back. */
function failure(error) {
  if (error.kind === 'offline') return { title: 'Kasauti cannot be reached', words: 'Check your connection, and that Kasauti’s server is running.' };
  if (error.kind === 'unusable') return { title: 'The check did not finish', words: 'The server’s answer could not be understood. If Kasauti was just updated, restart its server and load this page again.' };
  if (error.kind !== 'server') {
    console.error(error);
    return { title: 'The check did not finish', words: 'Something went wrong while showing the result.' };
  }
  if (['records_too_large', 'bad_records'].includes(error.code)) return { title: 'The typed file cannot be used', words: error.message, back: 'Choose the files again' };
  if (error.message === NOTHING_USABLE) return { title: 'Patram could not read this page', words: error.message, back: 'Choose another file' };
  if (error.status === 413) return { title: 'This file is too large', words: error.message || 'Choose a smaller copy of the image.', back: 'Choose another file' };
  if (error.status < 500) return { title: 'This document cannot be checked', words: error.message || 'Kasauti could not accept it.', back: 'Choose another file' };
  return { title: 'The check did not finish', words: error.message || 'Something went wrong on the server.' };
}

function tryAgain() {
  const request = state.lastRequest;
  if (request.documents) investigateSet(request); else if (request.pdf) investigatePages(request); else investigate(request);
}

function showFailure(error) {
  const { title, words, back } = failure(error);
  showView('working');
  $('view-working').classList.remove('scanning');
  document.title = 'Not finished - Kasauti';
  $('working-title').textContent = title;
  $('working-text').textContent = words;
  $('working-next').textContent = 'Nothing has been checked.';
  $('working-time').textContent = '';
  $('working-actions').replaceChildren(back ? el('button', { type: 'button', class: 'button main', onclick: startOver }, back)
    : el('button', { type: 'button', class: 'button main', onclick: tryAgain }, 'Try again'), back ? '' : el('button', { type: 'button', class: 'link', onclick: startOver }, 'Go back'));
  announce(title + '. ' + words + ' Nothing has been checked.');
  $('working-title').focus({ preventScroll: true });
}

/* ---------- moving between the start and a result ----------
   An investigation is one step in the browser's history, so Back returns to the start screen
   and Forward shows the last result again. Nothing is stored. */

const inHistory = () => Boolean(history.state && history.state.kasauti);

function startOver() {
  if (openFromSet()) history.go(-2); else if (inHistory()) history.back(); else showStart();
}

function showStart() {
  stopRest(state.pages);
  if (state.controller) state.controller.abort();
  stopWorking();
  showView('start');
  if (state.home) showHome();  // a sample set can have another reader than the app
  announce('');
  if (!$('samples-list').children.length) loadStart();
  if (state.wantsSample) {
    state.wantsSample = false;
    if ($('samples').hidden) $('show-samples').click(); else $('samples').scrollIntoView();
    return;
  }
  $('main').focus({ preventScroll: true });
}

function onHistory() {
  if (setFromHistory()) return;
  if (inHistory() && state.result) {
    showView('result');
    showMode(state.result.reader, notRead(state.result));
    drawView();
    $('result-title').focus({ preventScroll: true });
    return;
  }
  if (inHistory()) history.replaceState(null, '');  // there is no result to go forward to
  showStart();
}

/* ---------- result ---------- */

const tests = (step) => step.result === 'agrees' && ['check_logic', 'compare'].includes(step.tool);

/* The paper is fine and a closer look corrected the reading. The correction is then to an answer, not to
   the typed file, and no conflict is left. */
const onlyMisread = ({ outcome, suggestion, conflict }) => outcome === 'problem' && Boolean(suggestion) && text(suggestion.target) !== TYPED_FILE && !conflict;
/* This is the very answer that was corrected, so the corrected value is shown first. */
const wasCorrected = (finding) => finding.misread && text(finding.suggestion && finding.suggestion.target) === text(finding.label);
const groupOf = (finding) => (finding.hard ? 'hard' : finding.outcome);

/* The groups after the problems, in this order. */
const QUIET = ['unreadable', 'hard', 'unchecked', 'accepted'];
/* What needs a person comes first. Only if nothing is wrong and most details passed, those are shown first. */
function quietOrder(findings) {
  const count = (group) => findings.filter((finding) => groupOf(finding) === group).length;
  const fine = !count('problem') && !count('unreadable') && !count('hard') && count('accepted') >= count('unchecked');
  return fine ? ['accepted', 'unchecked'] : QUIET;
}
/* An answer that ends with a full stop can give a sentence two of them. */
const oneStop = (value) => (value === null || value === undefined ? value : text(value).replace(/(?<!\.)\.\.(?!\.)/g, '.'));

/* What the engine says about a document without saved answers. The app can also have answers for the pages of the final test. */
const SAMPLES_ONLY = 'Only the sample documents have saved answers, so this document could not be read.';
const truer = (words) => (words === SAMPLES_ONLY ? 'Patram has no saved answers for this document, so it could not be read.' : oneStop(words));

/* The values of a finding as they were read from the page: [{ label, value }]. A finding can join two or more mentions of one detail. Its own
   label and answer are the first one, and every mention has a "read" step. The other labels stand in the conflict and in the sentences that
   compare two mentions. A label that the reply does not name is left empty. */
function pageValues(finding) {
  const { label, answer, conflict, field_keys: keys, steps } = finding;
  const read = (Array.isArray(steps) ? steps : []).filter((step) => step && step.tool === 'read')
    .map((step) => (/^Read ([\s\S]+?) from the page(?:, but it is hard to read)?\.$/.exec(text(step.detail)) || /^The prepared answer is ([\s\S]+)\.$/.exec(text(step.detail)) || [])[1]);
  const sides = conflict && Array.isArray(keys) && keys.length > 1 ? [[conflict.left, conflict.left_label], [conflict.right, conflict.right_label]] : [];
  const values = [...new Set([text(answer), ...read].filter(Boolean))];
  for (const step of values.length > 1 ? steps.filter((one) => one && one.tool === 'compare') : []) {  // "Sports fee (Rs. 3,650) and Library fee (Rs. 200) do not match."
    for (const first of values) for (const second of values) {
      const [head, middle, detail] = [' (' + first + ') and ', ' (' + second + ') ', text(step.detail)];
      const [at, end] = [detail.indexOf(head), detail.lastIndexOf(middle)];
      if (first !== second && at > 0 && end > at + head.length && /^(do not match|are similar)/.test(detail.slice(end + middle.length))) sides.push([first, detail.slice(0, at)], [second, detail.slice(at + head.length, end)]);
    }
  }
  return values.map((value, index) => ({ label: index ? text((sides.find(([side]) => text(side) === value) || [])[1]) : text(label), value }));
}
/* What the page says, with one value first, and the proof of that value first too: its piece is the one that is shown. */
function withFirst(finding, page, first) {
  const shows = (proof) => Boolean(first && proof) && text(proof.text).includes(first.value);
  const proof = Array.isArray(finding.proof) ? finding.proof : [];
  return { on_the_page: first ? [first, ...page.filter((one) => one !== first)] : page, proof: [...proof.filter(shows), ...proof.filter((one) => !shows(one))] };
}

/* Patram's answer to a question can differ from the value under the label it named. The engine then gives the value of the page as the
   answer, and Patram's own answer only in one fixed sentence. Here the answer is Patram's again, named by the question like every answer
   without a label, and on_the_page is what the page says, the value of that sentence first. The checks were about the page, so nothing
   confirms this answer. If the sentence names no value that was read here, the answer stays empty: a value of the page is never given as
   Patram's answer. Any other sentence changes nothing. */
function ownAnswer(finding, question) {
  const [start, middle] = ['The answer given was ', ', but the page was read as '];
  const step = (Array.isArray(finding.steps) ? finding.steps : []).find((one) => one && one.tool === 'compare' && one.result === 'disagrees' && text(one.detail).startsWith(start) && text(one.detail).includes(middle));
  if (!step) return finding;
  const page = pageValues(finding);
  const fits = page.filter(({ value }) => step.detail.endsWith(middle + value + '.'));
  const named = fits.length === 1 ? fits[0] : null;
  const given = named ? step.detail.slice(start.length, -(middle + named.value + '.').length).trim() : '';
  const { suggestion } = finding;
  if (given && suggestion && onlyMisread(finding) && text(suggestion.target) === text(finding.label) && sameWords(suggestion.to, given)) return finding;  // a closer look already corrected the page to this answer
  return { ...finding, label: question, answer: given || null, ...withFirst(finding, page, given ? named : null),
    status: 'review', outcome: 'unchecked', independently_checked: false, reason: step.detail, action: finding.reason === step.detail ? finding.action : null, conflict: null, suggestion: null, cause: null };
}
/* Words that limit or deny a value. "No. 5" and "No. of" are short for "number". */
const LIMITS = new RegExp('(?<![\\p{L}\\p{M}\\p{N}])(?:' + ['not', 'no(?!\\.\\s*(?:of |\\S*\\d))', "\\p{L}+n't", 'cannot', 'never', 'none', 'except', 'without', '\\p{L}+ than', 'over', 'under', 'above', 'below', 'at least', 'at most', 'up to', 'upto',
  'minimum', 'maximum', 'about', 'around', 'approximately', 'approx', 'nearly', 'almost', 'between', 'before', 'after', 'until', 'till', 'or', 'exceeding', 'beyond', 'excluding', 'half', 'plus', 'minus',
  'नहीं', 'नही', 'अधिक', 'ज़्यादा', 'ज्यादा', 'कम', 'लगभग', 'करीब', 'क़रीब', 'तक', 'पहले', 'बाद', 'या', 'अथवा', 'बिना', 'न'].map((word) => word.normalize('NFC')).join('|') + ')(?![\\p{L}\\p{M}\\p{N}])|[<>≤≥~+]|(?<![^\\s(])-(?=\\p{Nd})', 'gu');
const MONTH = '(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|जनवरी|फरवरी|फ़रवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|सितम्बर|अक्टूबर|नवंबर|नवम्बर|दिसंबर|दिसम्बर)'.normalize('NFC');
const DATES = new RegExp(['\\p{Nd}{1,2}[/.-]\\p{Nd}{1,2}[/.-]\\p{Nd}{4}', '\\p{Nd}{4}-\\p{Nd}{2}-\\p{Nd}{2}', '\\p{Nd}{1,2}(?:st|nd|rd|th)? (?:of )?' + MONTH + '\\.?,?(?: \\p{Nd}{4})?', MONTH + ' \\p{Nd}{1,2}(?:st|nd|rd|th)?,? \\p{Nd}{4}'].join('|'), 'gu');
/* Do Patram's words say something about the value that the value alone does not: a limiting word or sign, or one more number or date? */
function saysMore(words, value) {
  const [said, shown] = [words, value].map((one) => plainText(one).normalize('NFC').replaceAll('’', "'"));
  const count = (all) => all.reduce((counts, one) => counts.set(one, (counts.get(one) || 0) + 1), new Map());
  const known = count(shown.match(LIMITS) || []);
  const numbers = (all) => (all.replace(DATES, ' 1 ').match(/\p{Nd}+(?:[.,:]\p{Nd}+)*/gu) || []).length;
  return [...count(said.match(LIMITS) || [])].some(([word, times]) => times > (known.get(word) || 0)) || numbers(said) > numbers(shown);
}
/* The answer of a question for the chat. words: what Patram really answered, if the server says it (patrams_words). The engine takes
   "not Rs. 1,000" for the value Rs. 1,000 of the page and may accept that. Then Patram's words are the answer and wait for a person.
   In a problem with several mentions of one detail, the engine always gives the first mention. If Patram's words are another one, they are
   the answer. This only ever takes "confirmed" away: a problem stays a problem. */
function answerOf(raw, question, reply) {
  const finding = ownAnswer(raw, question);
  const words = text(reply).trim();
  if (!words || !text(raw.answer)) return finding;
  const page = pageValues(raw);
  const mention = page.find(({ value }) => oneForm(value) === oneForm(words) && !saysMore(words, value)) || null;
  if (finding.on_the_page) return finding.answer || mention ? finding : { ...finding, answer: words };
  const { suggestion, answer } = finding;
  const misread = onlyMisread(finding);
  const corrected = misread && text(suggestion.target) === text(finding.label);
  const shown = corrected ? suggestion.to : answer;
  if (oneForm(shown) === oneForm(words) && !saysMore(words, shown)) return finding;
  if (mention ? corrected || finding.outcome === 'accepted' : !saysMore(words, shown)) return { ...finding, patrams_words: words };
  const careful = { ...finding, label: question, answer: words, ...withFirst(finding, page, mention), suggestion: null, independently_checked: false, status: finding.status === 'accept' ? 'review' : finding.status };
  return (finding.outcome === 'problem' && !misread) || finding.outcome === 'unreadable' ? careful : { ...careful, outcome: 'unchecked', conflict: null, cause: null, reason: (isSample() ? 'The prepared answer' : 'Patram’s answer') + ' was ' + words + '. The checks were only about ' + text(shown) + ', so the answer as a whole is not confirmed.', action: 'Check on the page whether this is right.' };
}
const pageSays = ({ label, value }) => (label ? 'Under “' + label + '” the page says' : 'The page also says') + ': ' + value;

/* Adds what the page needs to know about each finding, and puts what needs a person first.
   Findings with the same cause are one problem. The API order is kept inside each group. */
function prepareFindings(raw, name = 'finding-') {
  const findings = raw.map((finding, index) => ({
    ...finding,
    key: name + index,
    proof: Array.isArray(finding.proof) ? finding.proof.filter(Boolean) : [],
    steps: Array.isArray(finding.steps) ? finding.steps.filter(Boolean).map((step) => ({ ...step, detail: truer(step.detail) })) : [],
    reason: truer(finding.reason),
    action: oneStop(finding.action),
    lead: null,        // key of the finding this one belongs to, when both have one cause
    misread: onlyMisread(finding),
    hard: finding.outcome === 'unchecked' && OPTIONAL.hardToRead(finding),
  }));
  const problems = new Map();
  for (const finding of findings.filter(({ outcome }) => outcome === 'problem')) {
    const cause = finding.cause || finding.key;
    problems.set(cause, [...(problems.get(cause) || []), finding]);
  }
  const sorted = [...problems.values()].map((problem) => {
    const lead = problem.find((finding) => finding.suggestion) || problem[0];
    const related = problem.filter((finding) => finding !== lead);
    for (const finding of related) Object.assign(finding, { lead: lead.key, misread: lead.misread });
    return [lead, ...related];
  }).sort((a, b) => a[0].misread - b[0].misread);
  return [...sorted.flat(), ...quietOrder(findings).flatMap((group) => findings.filter((finding) => groupOf(finding) === group))];
}

const findingByKey = (key) => (state.pages ? [here(), ...here().answers] : []).flatMap(({ findings }) => findings).find((finding) => finding.key === key);
const relatedTo = (finding) => state.findings.filter((other) => other.lead === finding.key);

function boxesOf(finding) {
  return finding.proof
    .filter((proof) => text(proof.source || 'document').toLowerCase() === 'document')
    .map((proof) => proof.box)
    .filter((box) => Array.isArray(box) && box.length === 4 && box.every(Number.isFinite))
    .map((box) => box.map((n) => Math.min(1, Math.max(0, n))))
    .filter(([left, top, right, bottom]) => right > left && bottom > top);
}

function summarise(result, findings) {
  const { question, document: doc } = result;
  if (!findings.length) {
    return { title: 'Nothing was found to check.', lead: 'Try a clearer photo that shows the whole page, or ask a question about something written on it.' };
  }
  const count = (outcome) => findings.filter((finding) => groupOf(finding) === outcome && !finding.lead).length;
  const misreads = findings.filter((finding) => finding.misread && !finding.lead).length;
  const problems = count('problem') - misreads;
  const [unreadable, hard, unchecked, accepted] = QUIET.map(count);
  if (unreadable === findings.length) {
    if (state.mode === 'recorded' && doc && doc.type === 'Unknown') {
      return { title: 'This document could not be read.', lead: 'It was not shown to Patram when the answers were recorded, so there is nothing to check. Kasauti says so instead of guessing. Try one of the made-up documents.' };
    }
    if (isSample() && doc && doc.type === 'Unknown') {
      return { title: 'This document could not be read.', lead: 'Kasauti says so instead of guessing. In sample mode it can only check the made-up documents, so try one of those.' };
    }
    if (question) {
      return {
        title: 'No clear answer was found.',
        lead: state.mode === 'recorded' ? 'Patram’s answers were recorded before this question was asked, and Kasauti does not guess. It can look up a detail by its name'
          + (state.known.length ? ', such as “' + state.known[0] + '”.' : '.') : 'Kasauti says so instead of guessing. The document may not say. Ask about something written on it'
          + (isSample() ? ', and in sample mode keep to one detail, such as a name, a date or the total.' : '.'),
      };
    }
    return { title: 'No answer could be confirmed.', lead: 'Kasauti says so instead of guessing. Try a sharper, well-lit photo that shows the whole page.' };
  }
  const parts = [[accepted, 'passed'], [unreadable, 'without a clear answer'], [hard, 'hard to read'], [unchecked, 'not independently checked']].filter(([n]) => n).map(([n, words]) => n + ' ' + words);
  const rest = parts.length ? parts.join(', ') + '.' : '';
  const corrected = plural(misreads, 'misread', 'misreads') + ' corrected';
  if (problems) return { title: plural(problems, 'problem', 'problems') + ' found.', lead: [misreads ? corrected + '.' : '', rest].filter(Boolean).join(' ') };
  if (misreads) return { title: corrected + '.', lead: ('The mistake was in the reading. No problem was found in the document itself. ' + rest).trim() };
  if (unreadable) return { title: plural(unreadable, 'answer is', 'answers are') + ' unclear.', lead: 'No problems were found in the rest: ' + rest };
  if (hard) return { title: plural(hard, 'detail is', 'details are') + ' hard to read.', lead: 'A person needs to look. No problems were found in the rest: ' + rest };
  if (question) return { title: 'No problem found.', lead: accepted ? 'Two readings match, another check agrees, and no check disagrees.' : 'But this answer did not pass every check needed to accept it.' };
  if (unchecked > accepted && !OPTIONAL.cutOff(result)) {
    const faint = findings.filter((finding) => finding.outcome === 'unchecked' && finding.steps.some((step) => step.result === 'cannot_tell' && /could not (be )?read/.test(step.detail))).length;
    return { title: 'No problems found, but ' + plural(unchecked, 'detail needs', 'details need') + ' a person to look.',
      lead: rest + (faint > unchecked / 2 ? ' This page is hard to read' : ' Not enough could be checked here') + ', so Kasauti leaves the rest to a person instead of guessing.' };
  }
  return { title: OPTIONAL.cutOff(result) ? 'No problems found in these values.' : 'No problems found.', lead: rest };
}

/* Smooth, repeatable noise, so the same finding always leaves the same streak. */
function grain(x, y, seed) {
  const at = (i, j) => {
    let n = Math.imul(i, 374761393) + Math.imul(j, 668265263) + Math.imul(seed, 144269);
    n = Math.imul(n ^ (n >>> 13), 1274126177);
    return ((n ^ (n >>> 16)) >>> 0) / 4294967295;
  };
  const i = Math.floor(x);
  const j = Math.floor(y);
  const u = (x - i) ** 2 * (3 - 2 * (x - i));
  const v = (y - j) ** 2 * (3 - 2 * (y - j));
  return (at(i, j) * (1 - u) + at(i + 1, j) * u) * (1 - v) + (at(i, j + 1) * (1 - u) + at(i + 1, j + 1) * u) * v;
}

const RUBBED = {
  gold: { dark: [158, 104, 22], light: [255, 226, 138], half: 0.33, dryness: 0.14, strength: 250 },
  pale: { dark: [150, 148, 140], light: [236, 233, 222], half: 0.13, dryness: 0.2, strength: 225 },
  dry: { dark: [118, 124, 138], light: [182, 188, 200], half: 0.2, dryness: 0.44, strength: 185 },
  broken: { dark: [150, 62, 56], light: [255, 158, 148], half: 0.27, dryness: 0.26, strength: 250 },
};

/* A picture of the whole streak. marks: one of the four kinds above for each check. */
function rubStreak(width, height, marks, slots, seed) {
  const scale = Math.min(2, window.devicePixelRatio || 1);
  const w = Math.max(1, Math.round(width * scale));
  const h = Math.max(1, Math.round(height * scale));
  const picture = el('canvas', { width: w, height: h });
  const context = picture.getContext('2d');
  const image = context.createImageData(w, h);
  const long = w / slots;

  // Everything runs on without a gap, whatever its strength. Only a disagreement breaks the stroke.
  // liftFrom and liftTo mark ends where the metal leaves the stone.
  const runs = [];
  marks.forEach((kind, index) => {
    const from = index * long;
    const first = index === 0;
    const last = index === marks.length - 1;
    if (kind === 'broken') {
      runs.push({ kind, from, to: from + long * 0.42, shift: -0.08, liftFrom: first, liftTo: true });
      runs.push({ kind, from: from + long * 0.6, to: from + long, shift: 0.16, liftFrom: true, liftTo: last });
    } else if (!first && marks[index - 1] === kind) Object.assign(runs[runs.length - 1], { to: from + long, liftTo: last });
    else runs.push({ kind, from, to: from + long, shift: 0, liftFrom: first, liftTo: last });
  });

  runs.forEach(({ kind, from, to, shift, liftFrom, liftTo }, number) => {
    const metal = RUBBED[kind];
    const size = to - from;
    const taper = Math.min(size * 0.3, h * 0.5);
    // Where two strengths meet, the stroke changes width gradually and the seam is uneven.
    const before = liftFrom ? metal.half : (metal.half + RUBBED[runs[number - 1].kind].half) / 2;
    const after = liftTo ? metal.half : (metal.half + RUBBED[runs[number + 1].kind].half) / 2;
    const blend = Math.min(size * 0.3, h * 0.45);
    const seam = Math.min(size * 0.2, h * 0.22);
    const uneven = (edge, y) => (grain(edge, y / (2 * scale), seed + 23) - 0.5) * 2 * seam;
    for (let x = Math.max(0, Math.floor(from - (liftFrom ? 0 : seam))); x < Math.min(w, to + (liftTo ? 0 : seam)); x += 1) {
      const px = x / scale;
      const middle = h * (0.5 + shift + (grain(px / 90, 0.5, seed) - 0.5) * 0.14);
      const near = Math.max(0, 1 - Math.max(0, x - from) / blend);
      const far = Math.max(0, 1 - Math.max(0, to - x) / blend);
      const wide = metal.half + (before - metal.half) * near + (after - metal.half) * far;
      const half = Math.max(1.6 * scale, h * wide * (0.86 + 0.28 * grain(px / 26, 7.5, seed)));
      for (let y = 0; y < h; y += 1) {
        const off = Math.abs(y - middle) / half;
        if (off > 1.15) continue;
        if ((!liftFrom && x < from + uneven(Math.round(from), y)) || (!liftTo && x >= to + uneven(Math.round(to), y))) continue;
        const py = y / scale;
        const lines = grain(px / 34, py / 1.3, seed + 3);
        const tooth = grain(px / 1.5, py / 1.5, seed + 5);
        // Each thread of the stroke lifts off at its own place, so the ends are ragged, not cut.
        const inward = Math.min(liftFrom ? x - from : w, liftTo ? to - x : w);
        const lift = taper * grain(2.5, py / 2.1, seed + (x - from < to - x ? 11 : 17));
        const end = Math.max(0, 1 - Math.max(0, inward - lift * 0.7) / (taper * 0.45));
        const cover = lines * 0.55 + tooth * 0.45 - metal.dryness - off ** 3 * 0.4 - end * 0.6;
        if (cover <= 0) continue;
        const shine = Math.min(1, Math.max(0, lines * 0.75 + tooth * 0.35 + (middle - y) / half * 0.16));
        const at = (y * w + x) * 4;
        for (let c = 0; c < 3; c += 1) image.data[at + c] = metal.dark[c] + (metal.light[c] - metal.dark[c]) * shine;
        image.data[at + 3] = Math.min(1, cover * 7) * metal.strength;
      }
    }
  });
  context.putImageData(image, 0, 0);
  return picture;
}

/* ---------- report ---------- */

const answerSource = (finding, reader, unread = false) => {
  if (unread) return 'Not read by Patram: there is no recorded answer for this document';
  if (isSample()) return 'SAMPLE ANSWER prepared in advance, not read by Patram' + (finding && wasCorrected(finding) ? '. ' + PREPARED_MISREAD : '');
  return 'Read by ' + text((reader && reader.name) || 'Patram') + (state.mode === 'recorded' ? ', saved earlier' : '');
};

const reportHead = (name) => ({
  report: isSample() ? name + ' (SAMPLE ANSWERS)' : name,
  notice: state.notice ? state.notice.strong + ' ' + state.notice.rest : null,
  made_at: new Date().toISOString(),
});

/* An answer to a free question: its status is about the answer, and what the engine said about the reading stands apart. */
const answerInReport = ({ asked, status, outcome, independently_checked, action }) => ({ status: asked.status, outcome: outcome === 'accepted' ? 'read_correctly' : outcome, independently_checked: outcome === 'accepted' ? false : independently_checked,
  action: action || 'Check whether this answers the question.', different_answers: asked.differs, engine: { status, outcome, independently_checked } });

/* What the report says about one document. */
function documentReport(result, findings, choices) {
  const summary = summarise(result, findings);
  return {
    investigation_id: result.id,
    reader: result.reader,
    document: result.document,
    question: result.question,
    typed_file: result.records_name,
    summary: [summary.title, summary.lead].filter(Boolean).join(' '),
    details_may_be_missing: OPTIONAL.cutOff(result),
    files_changed: 'None. What a person checked is a note, not a change to a file or to the result of Kasauti.',
    checked_by_a_person: stillWords(countChecks(findings, choices)),
    problems: problemsReport(findings, choices),
    findings: findings.map((finding) => {
      const { key, misread, lead, hard, asked, ...rest } = finding;
      return { answer_source: answerSource(finding, result.reader, notRead(result)), result: asked ? askedWords(finding) : statusWords(finding), same_problem_as: lead ? findings.find((other) => other.key === lead).label : null, ...rest, ...(asked && !asked.exact ? answerInReport(finding) : {}), readings: readingsReport(finding),
        checked_by_a_person: choices[key] ? { value: choices[key].value, how: HOW[choices[key].how], note: personWords(finding, choices[key]) } : personWords(finding) };
    }),
  };
}
/* What one page said to a question. */
function answerReport(view) {
  if (!view.result) return { question: view.question, not_checked: view.error.message };
  const report = documentReport(view.result, view.findings, choicesFor(view));
  const free = view.findings.filter(({ asked }) => asked && !asked.exact);
  return free.length ? { ...report, summary: free.map(askedWords).join('. ') + '.' } : report;
}
const questionReports = ({ answers }) => (answers.length ? { questions: answers.map(answerReport) } : {});
const reportJson = () => JSON.stringify({ ...reportHead('Kasauti findings'), ...documentReport(state.result, state.findings, state.choices), ...questionReports(here()) }, null, 2);

function csvCell(value) {
  let cell = text(value);
  // Stops a spreadsheet from running document text as a formula.
  if (/^[=+\-@\t\r]/.test(cell) && !/^[+-]?\d+([.,]\d+)?$/.test(cell)) cell = "'" + cell;
  return '"' + cell.replaceAll('"', '""') + '"';
}

const CSV_COLUMNS = ['Answer source', 'Document', 'Typed file', 'Question', 'Item', 'Answer', 'Readings that differ', 'Status', 'Outcome', 'Checked by a person (no file was changed)', 'What to do', 'Same problem as', 'Reason', 'Impact', 'Independently checked', 'Proof', 'Conflict', 'Suggested in', 'Suggested from', 'Suggested to', 'Steps', 'Status of the reading (free question)'];
const csvTable = (rows) => '\ufeff' + [CSV_COLUMNS, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n');

function csvRows(result, findings, choices) {
  const rows = findings.map((finding) => {
    const { conflict, suggestion, asked } = finding;
    const free = asked && !asked.exact ? answerInReport(finding) : finding;
    const readings = readingsReport(finding);
    return [
      answerSource(finding, result.reader, notRead(result)), result.document && result.document.name, result.records_name, result.question,
      finding.label, finding.answer, readings.length > 1 ? readings.map(({ read_by: who, value }) => who + ': ' + value).join(' | ') : '', trackWord(free), asked ? askedWords(finding) : statusWords(finding), personWords(finding, choices[finding.key]), free.action, finding.lead && findings.find((other) => other.key === finding.lead).label, finding.reason, finding.impact,
      free.independently_checked ? 'Yes' : 'No',
      finding.proof.map((proof) => text(proof.text)).filter(Boolean).join(' | '),
      conflict ? conflict.left_label + ': ' + text(conflict.left) + ' | ' + conflict.right_label + ': ' + text(conflict.right) : '',
      suggestion && suggestion.target, suggestion && suggestion.from, suggestion && suggestion.to,
      finding.steps.map((step, index) => index + 1 + '. ' + (TOOLS[step.tool] || text(step.tool)) + (STEP_RESULTS[step.result] ? ' (' + resultWords(step) + ')' : '') + ': ' + text(step.detail)).join('\n'),
      free === finding ? '' : trackWord(finding),
    ];
  });
  if (!rows.length) rows.push([answerSource(null, result.reader, notRead(result)), result.document && result.document.name, result.records_name, result.question, 'No findings']);
  return rows;
}
const notCheckedRow = (name, error, question) => CSV_COLUMNS.map((column) => ({ Document: name, Question: question, Outcome: 'Not checked', Reason: error && error.message })[column]);
const answerRows = ({ request, answers }) => answers.flatMap((view) => (view.result ? csvRows(view.result, view.findings, choicesFor(view)) : [notCheckedRow(request.name, view.error, view.question)]));
const reportCsv = () => csvTable([...csvRows(state.result, state.findings, state.choices), ...answerRows(here())]);

function download(content, type, extension, about = state.result.document && state.result.document.name) {
  const name = text(about).replace(/\.[^.]*$/, '').replace(/[^\p{L}\p{N}_-]+/gu, '-').slice(0, 60) || 'document';
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = el('a', { href: url, download: 'kasauti-' + (isSample() ? 'SAMPLE-' : '') + name + '.' + extension });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  announce('Report downloaded.');
}

/* ---------- start ---------- */

setUpForm();
setUpSets();
setUpView();
setUpChat();
$('start-over').addEventListener('click', startOver);
/* What is downloaded is what is on the screen: one document, all pages of a PDF, or the comparison. */
const whichReport = () => {
  if (!$('view-set').hidden) return { csv: setCsv, json: setJson, about: 'comparison' };
  const pages = reportPages();
  return pages ? { csv: () => pagesCsv(pages), json: () => pagesJson(pages), about: state.pages.name } : { csv: reportCsv, json: reportJson };
};
$('download-csv').addEventListener('click', () => { const { csv, about } = whichReport(); download(csv(), 'text/csv;charset=utf-8', 'csv', about); });
$('download-json').addEventListener('click', () => { const { json, about } = whichReport(); download(json(), 'application/json', 'json', about); });
window.addEventListener('resize', () => {
  if (!$('view-result').hidden) showPlace(true);
});

if (inHistory()) history.replaceState(null, '');  // the page was refreshed, so there is no result here any more
window.addEventListener('popstate', onHistory);
window.addEventListener('beforeunload', (event) => {
  if (state.controller || !$('view-result').hidden || !$('view-set').hidden) event.preventDefault();  // the browser asks before the result is lost
});
document.querySelector('.wordmark').addEventListener('click', (event) => {
  if (event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  if ($('view-start').hidden) startOver(); else window.scrollTo(0, 0);
});
document.querySelector('.skip').addEventListener('click', (event) => {
  event.preventDefault();  // a normal jump would add a step to the history
  $('main').focus();
});
loadStart();
loadSets();
loadTry();
