'use strict';
/* A PDF is opened by the server (pdf/), which sends back pictures of its pages. From then on each page is an ordinary image, checked
   on its own. Pages are never compared with each other, and nothing here says so. Loaded before app.js and uses its helpers. */

const MAX_PDF_BYTES = 15 * 1024 * 1024;
const isPdf = (file) => file.type === 'application/pdf' || /\.pdf$/i.test(file.name);

const pdf = {
  opening: null,   // an AbortController while the server draws previews
  file: null,      // the PDF whose pages are shown for choosing
  chosen: [],      // the numbers of the chosen pages
  most: 6,
};
/* The pages that were checked together: { name, of, single, set, questions, list: [{ number, request, result, findings, choices, error, answers }], at }.
   One image is a list of one page. The documents of a set are a list too, and each stands alone like one image: single and set.
   questions and answers: see chat.js. The choices of a page are also about its answers. */
const here = () => state.pages.list[state.pages.at];

/* ---------- opening a PDF and choosing pages ---------- */

async function askPdf(file, pages, signal) {
  const body = new FormData();
  body.append('file', file);
  if (pages) body.append('pages', pages.join(','));
  const reply = await api('/api/pdf', { method: 'POST', body, signal });
  if (!Array.isArray(reply.pages) || !reply.pages.length || !reply.pages.every((page) => /^data:image\/(png|jpeg);base64,/.test(page.image))) throw new ApiError('unusable', '');
  return reply;
}

/* A page as a file, as if somebody had chosen a picture of it. */
function pageFile(pdfName, { number, image }) {
  const [head, data] = image.split(',');
  const bytes = Uint8Array.from(atob(data), (letter) => letter.charCodeAt(0));
  return new File([bytes], pdfName + ', page ' + number, { type: head.slice(5).split(';')[0] });
}

const pdfTrouble = (file, error) => '“' + file.name + '” could not be opened. ' + (error.kind === 'offline' ? 'Kasauti’s server cannot be reached.'
  : error.kind === 'server' && error.status !== 404 && error.message ? error.message : 'Save the page as an image and choose that.');

function forgetPdf() {
  if (pdf.opening) pdf.opening.abort();
  Object.assign(pdf, { opening: null, file: null, chosen: [] });
  $('pdf-opening').hidden = true;
  $('pdf-pages').hidden = true;
  $('pdf-list').replaceChildren();
}

async function openPdf(file) {
  setPapers([]);
  setFile(null);
  if (file.size > MAX_PDF_BYTES) return formError('“' + file.name + '” is larger than 15 MB. Save the pages you need as a smaller PDF.');
  if (!file.size) return formError('“' + file.name + '” is empty. Choose another file.');
  const opening = pdf.opening = new AbortController();
  $('drop-empty').hidden = true;
  $('pdf-opening').hidden = false;
  $('pdf-opening').textContent = 'Opening “' + file.name + '”.';
  $('remove-file').hidden = false;
  announce($('pdf-opening').textContent);
  try {
    const reply = await askPdf(file, null, opening.signal);
    const only = reply.page_count === 1 ? await askPdf(file, [1], opening.signal) : null;
    if (pdf.opening !== opening) return;
    pdf.opening = null;
    if (only) { setFile(pageFile(file.name, only.pages[0])); return; }
    $('pdf-opening').hidden = true;
    showPdf(file, reply);
  } catch (error) {
    if (pdf.opening !== opening) return;
    setFile(null);
    formError(pdfTrouble(file, error));
  }
}

function showPdf(file, { pages, most_at_once: most }) {
  Object.assign(pdf, { file, most: most || 6, chosen: pages.slice(0, most || 6).map(({ number }) => number) });
  $('pdf-pages').hidden = false;
  $('file-label').textContent = 'Choose another file';
  $('pdf-name').textContent = file.name;
  $('pdf-size').textContent = pages.length + ' pages · ' + weightOf(file);
  $('pdf-choose').open = false;
  $('pdf-list').replaceChildren(...pages.map(({ number, image }) => el('li', null, el('label', null,
    el('input', { type: 'checkbox', value: number, checked: pdf.chosen.includes(number), onchange: choosePage }),
    el('img', { src: image, alt: '' }), el('span', null, 'Page ' + number)))));
  choosePage();
  announce(file.name + ', ' + pages.length + ' pages. ' + $('pdf-count').textContent);
}

/* Counts the chosen pages. When the most are chosen, the others wait. */
function choosePage() {
  const boxes = [...$('pdf-list').querySelectorAll('input')];
  pdf.chosen = boxes.filter((box) => box.checked).map((box) => Number(box.value));
  const full = pdf.chosen.length >= pdf.most;
  for (const box of boxes) box.disabled = full && !box.checked;
  $('pdf-count').textContent = pdf.chosen.length + ' of ' + boxes.length + ' chosen.' + (boxes.length > pdf.most ? ' Up to ' + pdf.most + ' at a time.' : '');
  $('pdf-choose-title').textContent = pdf.chosen.length === boxes.length ? 'Choose pages' : pdf.chosen.length + ' of ' + boxes.length + ' pages will be checked. Choose pages';
}

/* ---------- our made-up documents, put into the upload box with one click ---------- */

/* How our own documents are shown. One that is not named here keeps the name that the server gives it. */
const TRY = {
  rent_two_mistakes: { title: 'Rent agreement, two mistakes', words: 'PDF, 2 pages. The dates and the total do not fit.', picture: 'samples/rent_two_mistakes.webp' },
  rent_correct: { title: 'Rent agreement, correct', words: 'PDF, 2 pages. The same agreement without the mistakes.', picture: 'samples/rent_correct.webp' },
  rent_photo: { title: 'Rent agreement, blurred photo', words: 'The first page, photographed.' },
};

async function loadTry() {
  let documents = [];
  try { ({ documents } = await api('/api/try')); } catch { /* an app without them */ }
  if (!Array.isArray(documents) || !documents.length) return;
  $('try').replaceChildren(...documents.map((one) => {
    const { title, words, picture } = TRY[one.id] || { title: text(one.title), words: '' };
    const item = card('own', [picture || text(one.url)], title, words, (event) => tryDocument(one, event.currentTarget));
    item.firstChild.dataset.id = one.id;
    return item;
  }));
  $('try').hidden = $('try-note').hidden = false;
}

/* The same way as a file that somebody chooses: chooseFiles does the rest. */
async function tryDocument({ name, url }, button) {
  button.disabled = true;
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error('status ' + response.status);
    chooseFiles([new File([await response.blob()], text(name), { type: response.headers.get('content-type').split(';')[0] })], false);
    $('drop').tabIndex = -1;  // the pressed button is hidden now, so the keyboard goes on from here
    $('drop').focus({ preventScroll: true });
    window.scrollTo({ top: window.scrollY, behavior: 'instant' });  // ends a scroll to the samples that still runs, which would pull the page away again
    $('drop').scrollIntoView({ block: 'nearest', behavior: calmMotion() ? 'auto' : 'smooth' });
  } catch (error) {
    console.error(error);
    formError('This document could not be loaded. Check that Kasauti’s server is running, then try again.');
  } finally { button.disabled = false; }
}

/* ---------- checking the chosen pages, one after the other ----------
   The first page that can be checked is opened at once. The others go on behind it, still one after the other, so Patram never gets two
   pages at a time. state.pages.rest is the AbortController of that work, and null when nothing goes on any more. */

const EVERY_PAGE = ['records_too_large', 'bad_records', 'question_too_long'];  // it would be the same on every page

async function investigatePages(request) {
  forgetSet();
  forgetPages();
  const before = state.lastRequest;
  state.lastRequest = request;
  if (before && before.file) releaseImage(before.image);
  state.result = null;
  if (!inHistory()) history.pushState({ kasauti: true }, '');
  const controller = new AbortController();
  state.controller = controller;
  showWorking({ ...request, image: request.preview });
  const list = [];
  const drop = () => { for (const page of list) URL.revokeObjectURL(page.request.image); };
  try {
    $('working-title').textContent = 'Opening the PDF';
    const { pages, page_count: of } = await askPdf(request.pdf, request.pages, controller.signal);
    for (const page of pages) {
      const file = pageFile(request.name, page);
      list.push({ number: page.number, result: null, findings: [], choices: {}, error: null, answers: [],
        request: { file, image: URL.createObjectURL(file), name: file.name, question: request.question, records: request.records, page: page.number } });
    }
    if (state.controller === controller) drawScan(list.map((page) => page.request.image));
    for (const [index, page] of list.entries()) {
      moveScan(index);
      $('working-title').textContent = 'Page ' + (index + 1) + ' of ' + list.length;
      await checkPage(page, controller.signal);
      if (page.result) break;
    }
    if (state.controller !== controller) return drop();
    const first = list.findIndex((page) => page.result);
    if (first < 0) throw list[0].error;
    state.pages = { name: request.name, of, list, at: first, questions: [], rest: null, behind: false };
    if (list.some(isWaiting)) Object.assign(state.pages, { rest: new AbortController(), behind: true });
    if (hasProblem(list[first])) state.pages.found = list[first];
    openPage(first, true);
    clearForm();
    if (state.pages.rest) checkTheRest(state.pages);  // not awaited: the first page is already on the screen
  } catch (error) {
    drop();
    if (state.controller === controller) { state.lastRequest = request; showFailure(error); }
  } finally {
    if (state.controller === controller) stopWorking();
  }
}

const hasProblem = ({ result, findings }) => Boolean(result) && findings.some((finding) => finding.outcome === 'problem' && !finding.lead && !finding.misread);

/* The first page with a problem is what somebody came for. It is opened by itself as long as nobody has touched the page that is there.
   Otherwise the line below the tabs leads to it. */
function leadToProblem(pages, page) {
  if (pages.found || !hasProblem(page)) return;
  pages.found = page;
  if (state.pages === pages && !pages.touched && !$('view-result').hidden && $('chat').hidden) openPage(pages.list.indexOf(page));
}
for (const kind of ['pointerdown', 'keydown', 'wheel', 'touchmove']) document.addEventListener(kind, () => { if (state.pages && !$('view-result').hidden) state.pages.touched = true; }, { capture: true, passive: true });

const isWaiting = ({ result, error }) => !result && !error;

/* Checks what is still waiting, one page after the other, while somebody reads. It changes only the tabs and the line below them. */
async function checkTheRest(pages) {
  const { rest, list } = pages;
  for (let page = list.find(isWaiting); page; page = list.find(isWaiting)) {
    pages.now = page;
    drawProgress(pages);
    try { await checkPage(page, rest.signal); } catch (error) {
      if (error.name === 'AbortError') return;  // stopRest has said what happens to the pages
      page.error = error;
    }
    if (pages.rest !== rest) return;
    leadToProblem(pages, page);
    const { wanted } = pages;
    if (wanted && wanted.page === page) {
      pages.wanted = null;
      const waited = state.pages === pages && !$('view-result').hidden && pages.at === wanted.at && state.selected === wanted.selected && $('chat').hidden && !document.querySelector('#view-result input:focus');
      if (page.result && waited) openPage(pages.list.indexOf(page));
    }
    if (state.pages === pages) announce('Page ' + page.number + ': ' + (page.error ? 'could not be checked' : pageWords(page).toLowerCase()) + '.');
  }
  pages.rest = pages.now = null;
  drawProgress(pages);
  if (state.pages !== pages) return;
  state.known = knownDetails();
  if (!$('view-result').hidden) drawChatButton();
}

/* "Stop", a new document, or the way back to the start. What was checked stays, and the other pages can be checked later. */
function stopRest(pages) {
  if (!pages || !pages.rest) return;
  const { rest } = pages;
  pages.rest = pages.now = null;
  for (const page of pages.list.filter(isWaiting)) page.error = { kind: 'stopped', message: 'You stopped before this page was checked.' };
  rest.abort();
  drawProgress(pages);
  if (state.pages === pages && !$('view-result').hidden) { state.known = knownDetails(); drawChatButton(); }
}

/* The tabs and the line about the work behind them. What somebody reads, the focus and the place on the screen stay where they are. */
function drawProgress(pages) {
  if (state.pages !== pages || $('view-result').hidden) return;
  const active = [...$('pages').children].indexOf(document.activeElement);
  const stopping = document.activeElement === $('pages-stop');
  const top = () => $('result-title').getBoundingClientRect().top;
  const before = top();
  $('pages').style.minHeight = $('pages').offsetHeight + 'px';
  drawPages();
  drawDocument();
  if (active >= 0) $('pages').children[active].focus({ preventScroll: true });
  if (stopping && !pages.rest) $('result-title').focus({ preventScroll: true });
  const moved = top() - before;
  if (moved && window.scrollY > 0) window.scrollBy({ top: moved, behavior: 'instant' });
}

async function checkPage(page, signal) {
  try {
    page.result = await ask(page.request, signal);
    page.findings = prepareFindings(page.result.findings);
    page.error = null;
  } catch (error) {
    if (error.name === 'AbortError' || EVERY_PAGE.includes(error.code)) throw error;
    page.error = error;  // the other pages can still be checked
  }
}

/* ---------- turning the pages of a result ---------- */

/* One image is kept like a PDF with one page. */
function keepSingle(result, request) {
  state.pages = { single: true, name: request.name, of: 1, at: 0, questions: [], list: [{ number: 1, request, result, findings: prepareFindings(result.findings), choices: {}, error: null, answers: [] }] };
}

/* arriving: it comes from the working screen, where its picture stands in the middle. */
function openPage(at, arriving) {
  state.pages.at = at;
  const page = here();
  const middle = arriving && $('working-pages').querySelector('.now');
  const from = middle && middle.getBoundingClientRect();
  state.lastRequest = { ...page.request, choices: page.choices };
  showResult(page.result, state.lastRequest, from);
}

/* The page takes its turn behind the others, so Patram never gets two at once. It is opened when it is checked, but only for somebody who
   waited for it: who has turned to another page, opened the chat or a value, or is typing, is not pulled away. */
function tryPageAgain(at) {
  const { pages } = state;
  const page = pages.list[at];
  page.error = null;
  pages.wanted = { page, at: pages.at, selected: state.selected };
  announce('Checking page ' + page.number + '.');
  if (pages.rest) return drawProgress(pages);
  Object.assign(pages, { rest: new AbortController(), behind: true });
  drawChatButton();
  checkTheRest(pages);
}

function pageWords(page) {
  const { error, result, findings } = page;
  if (error) return error.kind === 'stopped' ? 'Check now' : 'Try again';
  if (!result) return page === state.pages.now ? 'Checking' : 'Waiting';
  if (notRead(result)) return 'Not read';
  const problems = findings.filter((finding) => finding.outcome === 'problem' && !finding.lead && !finding.misread).length;  // as in hasProblem
  return problems ? plural(problems, 'problem', 'problems') : 'No problem';
}

/* The page switch: every page with its number of problems. */
function drawPages() {
  const { single, list, at } = state.pages;
  $('pages').hidden = Boolean(single);
  const press = (page, index) => (page.error ? tryPageAgain(index) : page.result ? openPage(index) : announce('Page ' + page.number + ' is not checked yet.'));
  $('pages').replaceChildren(...list.map((page, index) => el('button', { type: 'button', class: 'page-link', 'aria-current': index === at ? 'page' : null, 'aria-disabled': isWaiting(page) ? 'true' : null, onclick: (event) => press(page, index, event.currentTarget) },
    'Page ' + page.number, el('span', { class: /^\d/.test(pageWords(page)) ? 'broken' : pageWords(page) === 'No problem' ? 'visually-hidden' : null }, page.error ? 'Not checked. ' : '', pageWords(page), isWaiting(page) && page === state.pages.now ? el('b', { class: 'dots', 'aria-hidden': 'true' }, '...') : null))));
  const { rest, behind, of } = state.pages;
  // The line stays when the work is over, so that nothing below it moves up under the eyes of somebody who reads.
  $('pages-progress').hidden = !behind;
  $('pages-stop').hidden = !rest;
  const { found } = state.pages;
  if (found && list[at] === found) state.pages.seen = true;
  $('pages-found').hidden = !found || Boolean(state.pages.seen);
  if (found) $('pages-found').textContent = 'Go to the problem on page ' + found.number;
  const checked = list.filter(({ result }) => result).length;
  $('pages-done').textContent = !behind ? '' : rest ? list.filter((page) => !isWaiting(page)).length + ' of ' + list.length + ' pages checked' : checked === of ? 'All ' + of + ' pages checked' : checked + ' of ' + of + ' pages checked';
}

/* The pictures of an opened document of several belong to the comparison, which forgets them itself. */
function forgetPages() {
  stopRest(state.pages);
  if (state.pages && !state.pages.set) for (const { request } of state.pages.list) URL.revokeObjectURL(request.image);
  state.pages = null;
}

/* "6 of 8 pages were checked", or nothing if every page was sent and came back. A page that Patram has not read says so itself. */
function notAllPages() {
  const { set, of, list } = state.pages;
  const checked = list.filter(({ result }) => result && !notRead(result)).length;
  return set || !checked || (list.length >= of && list.every(({ result }) => result)) ? '' : checked + ' of ' + of + ' pages ' + (checked === 1 ? 'was' : 'were') + ' checked';
}

/* The report of a PDF has all checked pages. */
const reportPages = () => (state.pages && !state.pages.single ? state.pages.list : null);

function pagesCsv(list) {
  const part = notAllPages();
  return csvTable([...(part ? [CSV_COLUMNS.map((column) => ({ Document: state.pages.name, Item: 'Pages', Outcome: part })[column])] : []), ...list.flatMap(({ request, result, findings, choices, error, answers }) => (result ? [...csvRows(result, findings, choices), ...answerRows({ request, answers })] : [notCheckedRow(request.name, error || { message: 'Not checked yet.' })]))]);
}
function pagesJson(list) {
  return JSON.stringify({ ...reportHead('Kasauti findings, page by page'), notice: isSample() ? state.notice.strong + ' ' + state.notice.rest : 'Each finding says who read it.', document: state.pages.name, pages_in_the_document: state.pages.of, pages_checked: notAllPages() || 'All pages were checked',
    note: 'Each page was checked alone. The pages were not compared with each other.',
    pages: list.map(({ number, request, result, findings, choices, error, answers }) => ({ page: number, ...(result ? { ...documentReport(result, findings, choices), questions: answers.map(answerReport) } : { document: { name: request.name }, not_checked: error ? error.message : 'Not checked yet.' }) })) }, null, 2);
}
