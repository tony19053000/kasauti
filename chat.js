'use strict';
/* Questions about everything that was uploaded: all pages of a PDF, or all documents of a set, in one talk. A question goes to every
   checked page, and each page answers alone. Patram gives the answer, and Kasauti checks it like any other value. No text here is made
   up: an answer is what the server sent, and without one Kasauti says so. Loaded before app.js and uses its helpers.

   state.pages.questions are the questions in their order. What a page said to them stands in its "answers":
   { question, result, findings, error }. */

/* ---------- what belongs to which page ---------- */

const pageOf = (finding) => state.pages.list.find(({ findings, answers }) => findings.includes(finding) || answers.some((view) => view.findings.includes(finding)));
/* The same value can stand in the findings of a page and in an answer of that page. The first one carries what a person decided. */
const printOf = (finding) => JSON.stringify([finding.label, finding.field_keys, finding.answer]);
function firstOf(finding) {
  const page = pageOf(finding);
  if (page.findings.includes(finding)) return finding;
  return [page, ...page.answers].flatMap(({ findings }) => findings).find((other) => printOf(other) === printOf(finding)) || finding;
}
const choiceOf = (finding) => pageOf(finding).choices[firstOf(finding).key];
const choicesFor = ({ findings }) => Object.fromEntries(findings.map((finding) => [finding.key, choiceOf(finding)]).filter(([, choice]) => choice));

/* The pages that can be asked. A document of a sample set has saved answers only for the whole document. */
const askable = () => state.pages.list.filter(({ result, request }) => result && !notRead(result) && !request.fixed);

/* "Page 1", or the short name of the document; see nameDocuments. */
const placeName = ({ number, title }) => (state.pages.set ? title : 'Page ' + number);
const placesOf = (pages) => (state.pages.set ? 'in ' + theDocuments(pages.map(({ number }) => number - 1)) : 'on ' + listed(pages.map((page) => placeName(page).toLowerCase())));

/* The names of the details that were read, without doubles: first what has a problem, then one from each page in turn. */
function knownDetails() {
  const names = askable().map(({ findings }) => findings.filter((finding) => finding.answer && !finding.lead && !isUnnamed(finding)));
  const turns = Array.from({ length: Math.max(0, ...names.map(({ length }) => length)) }, (_, turn) => names.map((list) => list[turn]).filter(Boolean)).flat();
  return [...new Set([...turns.filter((finding) => tabOf(finding) === 'problem'), ...turns].map((finding) => text(finding.label)))];
}

/* ---------- opening and closing ----------
   The button at the top opens the chat in the place of the findings, and closing it shows them exactly as they were. */

function drawChatButton() {
  const { length } = state.pages.questions;
  $('ask-open').hidden = !askable().length;
  // While other pages are still being checked, a question would be a second request to Patram at the same time.
  const { rest } = state.pages;
  $('ask-open').setAttribute('aria-disabled', String(Boolean(rest)));
  if (rest) $('ask-open').setAttribute('aria-label', 'Ask when all pages are checked'); else $('ask-open').removeAttribute('aria-label');
  $('ask-open').title = rest ? 'Ask when all pages are checked' : '';
  $('ask-open').querySelector('.word').textContent = rest ? 'Ask when all pages are checked' : 'Ask';
  $('ask-open').querySelector('.about').textContent = rest ? '' : ' about this page';
  $('ask-open').setAttribute('aria-expanded', String(state.talking));
  $('ask-count').hidden = !length;
  $('ask-count').replaceChildren(String(length), el('span', { class: 'visually-hidden' }, length === 1 ? ' question asked' : ' questions asked'));
}

function openChat() {
  const comparison = $('view-result').hidden && { top: window.scrollY };
  if (comparison) {  // the chat stands beside a document, so the first one is opened with it
    const first = state.pages.list.indexOf(askable()[0]);
    history.pushState({ kasauti: true, set: true, document: first }, '');
    openPage(first);
  }
  const view = $('viewport');
  state.before = { comparison, at: state.pages.at, selected: state.selected, zoom: state.zoom, top: window.scrollY, page: [view.scrollLeft, view.scrollTop] };
  state.talking = true;
  state.selected = null;
  $('chat-title').textContent = 'Ask about ' + (state.pages.set ? 'these ' + state.pages.list.length + ' documents' : 'this document');
  $('listing').hidden = true;
  $('chat').hidden = false;
  drawChatButton();
  drawAskHint();
  if (!state.controller) drawTalk();
  drawRings();
  moveThread();
  window.scrollTo({ top: 0, behavior: 'instant' });
  $('ask-question').focus({ preventScroll: true });
  toEnd();
}

function closeChat() {
  const { comparison, at, selected, zoom, top, page, changed } = state.before;
  if (comparison) { sets.returnTo = comparison.top; history.back(); return; }  // see setFromHistory
  state.talking = false;
  lookAt(at);
  state.selected = selected;
  if (changed) drawPanel();
  $('chat').hidden = true;
  $('listing').hidden = false;
  $('listing').classList.add('back');
  drawChatButton();
  drawRings();
  setZoom(zoom);
  window.scrollTo({ top, behavior: 'instant' });
  $('viewport').scrollTo({ left: page[0], top: page[1], behavior: 'instant' });
  $('ask-open').focus({ preventScroll: true });
  moveThread();
}

/* Another page, or another document, comes to the left. The findings behind the chat stay as they are. */
function lookAt(at) {
  if (at === state.pages.at) return;
  state.pages.at = at;
  const page = here();
  state.lastRequest = { ...page.request, choices: page.choices };
  Object.assign(state, { result: page.result, findings: page.findings, choices: page.choices, selected: null });
  showMode(page.result.reader, notRead(page.result));
  showPaper(page.result, page.request);
  drawMarks();
  setZoom(1);
}

/* ---------- the talk ---------- */

const questionSaid = (question) => el('li', { class: 'question' }, el('span', { class: 'visually-hidden' }, 'You asked: '), question);
const said = (who, ...rest) => el('li', { class: 'answer' }, el('p', { class: 'who' }, who), ...rest);
const reader = () => (isSample() ? 'Prepared answer' : 'Patram');

function drawTalk() {
  const { questions } = state.pages;
  $('chat-hint').hidden = questions.length > 0;
  $('talk').replaceChildren(...questions.flatMap((question) => [questionSaid(question), answerSaid(question)]));
  markChosen();
}
/* The last question and what follows it are in view. */
function toEnd() {
  const last = [...$('talk').querySelectorAll('.question')].pop();
  if (last) $('chat-room').scrollTo({ top: last.offsetTop - 4, behavior: calmMotion() ? 'auto' : 'smooth' });
}

const valueOf = (finding) => text(wasCorrected(finding) ? finding.suggestion.to : finding.answer);
/* An answer, or at least what the page says where Patram's answer differed and cannot be repeated. */
const saysSomething = (finding) => Boolean(valueOf(finding) || finding.on_the_page);
/* What was found: [{ page, finding }], in the order of the pages. */
const hitsOf = (question) => state.pages.list.flatMap((page) => page.answers.filter((view) => view.question === question).flatMap(({ findings }) => findings.filter(saysSomething).map((finding) => ({ page, finding }))));

/* A value without what does not change it: "Rs. 49,500/-" and "49,500.00" are the same amount, "6 December 2025" and "06/12/2025" the
   same day (the day comes first, as in India). */
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
function oneForm(value) {
  const plain = plainText(value).replace(/\b(rs|inr)\b\.?|₹|\/-/g, ' ').replace(/(?<=\d),(?=\d)/g, '').replace(/[^\p{L}\p{M}\p{N}.%/-]+/gu, ' ').replace(/\.(?!\d)/g, '').replace(/(?<=\d)\.0+(?![\d.])/g, '').replace(/ +/g, ' ').trim();
  const [, day, name, year] = /^(\d{1,2})(?:st|nd|rd|th)? ([a-z]+) (\d{4})$/.exec(plain) || [];
  const month = name && MONTHS.indexOf(name.slice(0, 3)) + 1;
  const date = month ? [day, month, year] : (/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/.exec(plain) || []).slice(1);
  return date.length ? date.map(Number).join('/') : plain;
}
const plainLabel = (label) => plainText(label).normalize('NFC').replace(/[^\p{L}\p{M}\p{N}]+/gu, ' ').trim() || plainText(label);
/* The labels under which two places say something different: [[entry, ...], ...], for entries { label, place, value }.
   Two places that share one value under the label are not different. */
function differentUnderOneLabel(entries) {
  const byLabel = new Map();
  for (const entry of entries) {
    const label = plainLabel(entry.label);
    byLabel.set(label, [...(byLabel.get(label) || []), entry]);
  }
  return [...byLabel.values()].filter((same) => {
    const said = [...new Set(same.map(({ place }) => place))].map((place) => new Set(same.filter((one) => one.place === place).map(({ value }) => oneForm(value))));
    return said.some((one, index) => said.slice(index + 1).some((other) => ![...one].some((value) => other.has(value))));
  });
}
/* The pages that give the same detail differently. */
function pagesThatDiffer(hits) {
  const entries = hits.filter(({ finding }) => valueOf(finding)).map(({ page, finding }) => ({ label: finding.label, place: page, value: valueOf(finding) }));
  const pages = differentUnderOneLabel(entries).flat().map(({ place }) => place);
  return state.pages.list.filter((page) => pages.includes(page));
}

/* ---------- what an answer is worth ----------
   Every page is asked alone, and Patram often gives the nearest amount or date of a page that does not hold the answer. Kasauti checks
   only that a value was read correctly, not that it answers the question. So an answer is "Confirmed" only if the question is exactly the
   label of the value. This changes no status of the engine and can only take "confirmed" away. */

/* The label that the value of an answer has on its page, or '' if none is known. */
const labelOnPage = (finding) => (finding.on_the_page ? text((finding.on_the_page[0] || {}).label) : isUnnamed(finding) || (finding.field_keys || []).includes('asked_question') ? '' : text(finding.label));

/* The value itself was read the same twice and by the ordinary text reader, and nothing speaks against it but a sum with a wrong total.
   The total of that sum is no such part. */
function onlyItsSum({ outcome, steps, conflict, suggestion, unclear, answer }) {
  const against = steps.filter(({ result }) => result === 'disagrees');
  const agrees = (tool) => steps.some((step) => step.tool === tool && step.result === 'agrees' && (tool !== 'second_reader' || step.confirms === true));
  return outcome === 'problem' && !suggestion && !unclear && agrees('zoom_in') && agrees('second_reader') && against.length > 0
    && against.every(({ tool, detail }) => tool === 'check_logic' && / \+ .+ = .+, but the total says /.test(detail)) && Boolean(conflict) && oneForm(conflict.right) !== oneForm(answer);
}

/* Do the pages give different answers to a question that is not the label of all of them? */
function answersDiffer(question, hits = hitsOf(question)) {
  const given = hits.filter(({ finding }) => valueOf(finding));
  return new Set(given.map(({ finding }) => oneForm(valueOf(finding)))).size > 1 && !given.every(({ finding }) => plainLabel(labelOnPage(finding)) === plainLabel(question));
}
/* Notes on every answer to one question how it is shown: { exact, differs, tab, words, status }. The screen and the reports use only this. */
function weighAnswers(question) {
  const hits = hitsOf(question);
  const differs = answersDiffer(question, hits);
  for (const { finding } of hits) {
    const before = tabOf(finding);
    const exact = !differs && Boolean(labelOnPage(finding)) && plainLabel(labelOnPage(finding)) === plainLabel(question);
    const tab = before === 'confirmed' && differs ? 'check' : before;
    const words = tab === 'confirmed' ? (exact ? 'Confirmed' : 'Read correctly') : tab === 'check' ? 'Please check' : onlyItsSum(finding) ? 'Read correctly, but a sum in its table does not fit.' : 'Problem';
    finding.asked = { exact, differs, tab, words, status: exact || finding.status !== 'accept' ? finding.status : 'review' };
  }
}
/* The same for the reports, in full. */
function askedWords(finding) {
  const { exact, differs, tab, words } = finding.asked;
  const reading = finding.outcome === 'accepted' && !exact ? 'Read correctly' : tab === 'problem' && words !== 'Problem' ? words.replace(/\.$/, '') : statusWords(finding);
  return reading + (differs ? '. ' + differentWords() + ' Check which one fits the question' : finding.outcome === 'accepted' && !exact ? '. Not checked: whether it answers the question' : '');
}
const differentWords = () => 'The ' + (state.pages.set ? 'documents' : 'pages') + ' give different answers.';

/* Everything that was found to one question, then where nothing was found, and what could not be asked. */
function answerSaid(question) {
  const { list } = state.pages;
  const hits = hitsOf(question);
  const views = list.map((page) => ({ page, view: page.answers.find((one) => one.question === question) }));
  const none = views.filter(({ view }) => view && view.result && !view.findings.some(saysSomething));
  const failed = views.filter(({ view }) => view && view.error);
  const unread = list.filter(({ result, error }) => error || (result && notRead(result)));
  const differs = answersDiffer(question, hits);
  const different = differs ? [] : pagesThatDiffer(hits);
  const notes = [
    !hits.length && notAllPages() ? 'Only ' + notAllPages().replace(/ checked$/, ' checked, so the answer may stand on another page.') : '',
    hits.length && none.length ? 'Not found ' + (none.length > 3 ? (state.pages.set ? 'in ' : 'on ') + none.length + ' other ' + (state.pages.set ? 'documents' : 'pages') : placesOf(none.map(({ page }) => page))) + '.' : '',
    ...failed.map(({ page, view }) => placeName(page) + ' gave no answer. ' + (view.error.message === NOTHING_USABLE ? 'Patram’s reply for it could not be used.' : view.error.message || 'Kasauti’s server cannot be reached.')),
    unread.length ? listed(unread.map(placeName)) + (unread.length > 1 ? ' were' : ' was') + ' not read, so ' + (unread.length > 1 ? 'they were' : 'it was') + ' not asked.' : '',
    hits.length && notAllPages() ? notAllPages() + '.' : '',
  ].filter(Boolean).map((words) => el('p', { class: 'hint' }, words));
  if (!hits.length) return said('Kasauti', el('p', null, 'No clear answer was found.'), none.length ? el('p', { class: 'hint' }, summarise(none[0].view.result, none[0].view.findings).lead) : null, ...notes);
  const node = said(reader(), differs ? el('p', { class: 'different first' }, differentWords() + ' Check which one fits your question.') : null, el('div', { class: 'hits' }, ...hits.map(hitSaid)), different.length ? el('p', { class: 'different' }, 'Different ' + placesOf(different) + '.') : null, ...notes);
  node.classList.toggle('several', hits.length > 1);
  return node;
}

/* One value that was found: where, what, its status on that page, and its place cut out. */
function hitSaid({ page, finding }) {
  const twin = firstOf(finding);
  const listedThere = page.findings.includes(twin);  // it has a row in the list of its page, so everything about it stands there
  const picture = cutting(boxesOf(finding)[0], page.result.document, page.request.image);
  const { exact, tab, words, status } = finding.asked;
  const [choice, many, label] = [choiceOf(finding), state.pages.list.length > 1, labelOnPage(finding)];
  const show = () => chooseHit(page, finding);
  const showing = 'Show it ' + (many ? placesOf([page]) : 'on the page');
  return el('div', { class: 'hit', id: finding.key },
    many ? el('button', { type: 'button', class: 'where', title: showing, onclick: show }, placeName(page)) : null,
    many && state.pages.set ? el('span', { class: 'paper-file' }, ...breakable(text(page.request.name))) : null,
    valueOf(finding) ? el('p', { class: 'value' }, valueOf(finding)) : el('p', null, (isSample() ? 'The prepared answer' : 'Patram’s answer') + ' was different from what the page says.'),
    exact || finding.on_the_page ? null : el('p', { class: 'hint wrap-any under' }, label ? 'Under “' + label + '”' : 'It has no known label on the page.'),
    el('p', { class: 'status ' + (choice ? 'yours' : tab) + (words === 'Read correctly' ? ' only-read' : '') }, icon(choice ? 'yours' : tab), el('span', { class: 'visually-hidden' }, trackWord({ status }) + '. '), choice ? YOURS : words),
    ...(finding.on_the_page || []).map((one) => el('p', { class: 'hint wrap-any' }, pageSays(one))),
    finding.patrams_words ? el('p', { class: 'hint wrap-any' }, (isSample() ? 'The prepared answer: ' : 'Patram’s words: ') + finding.patrams_words) : null,
    picture ? sized(el('button', { type: 'button', class: 'piece', 'aria-label': showing, title: showing, onclick: show }, picture), picture) : null,
    listedThere ? el('button', { type: 'button', class: 'link', onclick: () => openValue(page, twin) }, 'Open this value') : null,
    listedThere ? null : decide(twin), listedThere ? null : howChecked(finding));
}

/* The page of an answer comes to the left, with a ring round its place. */
function chooseHit(page, finding) {
  lookAt(state.pages.list.indexOf(page));
  state.selected = finding.key;
  drawRings();
  showPlace();
  markChosen();
  window.scrollTo({ top: 0, behavior: calmMotion() ? 'auto' : 'smooth' });
}
function markChosen() {
  for (const hit of $('talk').querySelectorAll('.hit')) hit.classList.toggle('looked-at', hit.id === state.selected);
}

/* Leaves the chat and opens the value in the list of its page. */
function openValue(page, finding) {
  const at = state.pages.list.indexOf(page);
  const { comparison, at: before } = state.before;
  if (state.pages.set) history.replaceState({ kasauti: true, set: true, document: at }, '');
  if (at !== before || comparison) openPage(at);
  goTo(finding.key);
}

/* Saved answers cannot answer a new question, only give a detail that Patram already read. So some are offered. */
function drawAskHint() {
  const live = state.mode === 'live';
  const { questions, set } = state.pages;
  const offered = knownDetails().filter((label) => !questions.includes(label)).slice(0, 5);
  const [many, papers] = [askable().length > 1, set ? 'documents' : 'pages'];
  $('chat-hint').textContent = live ? 'Patram looks for the answer ' + (set ? 'in ' : 'on ') + (many ? 'all ' + papers : set ? 'the document' : 'the page') + '. Kasauti checks that a value is read correctly, not that it fits your question.'
    : (isSample() ? 'The prepared answers' : 'Patram’s answers') + ' are saved. Ask for a detail by its name' + (many ? ', on all ' + papers + ' at once' : '') + '.';
  $('ask-question').placeholder = live ? 'Your question' : 'Name a detail';
  $('ask-known').hidden = !offered.length;
  if (questions.length) $('ask').before($('ask-known')); else $('chat-hint').after($('ask-known'));
  $('ask-known').replaceChildren(...offered.map((label) => el('button', { type: 'button', class: 'button', onclick: () => { if (!state.controller) askQuestion(label); } }, short(label))));
}

/* ---------- asking ---------- */

const AT_ONCE = 2;

/* Asks every page, two at a time. Gives one answer for each page, in the same order: { question, result, findings, error }. */
async function askPages(pages, question, signal, name) {
  const answers = [];
  const waiting = [...pages.entries()];
  const next = async () => {
    for (let job = waiting.shift(); job; job = waiting.shift()) {
      const [index, page] = job;
      try {
        const result = await ask({ ...page.request, question }, signal);
        answers[index] = { question, result, findings: prepareFindings(result.findings.map((finding) => answerOf(finding, question, result.patrams_words)), name + index + '-'), error: null };
      } catch (error) {
        if (error.name === 'AbortError') throw error;
        answers[index] = { question, result: null, findings: [], error };
      }
    }
  };
  await Promise.all(Array.from({ length: AT_ONCE }, next));
  return answers;
}

/* The result stays while Patram looks for the answer, and nothing is lost if that fails. */
async function askQuestion(question) {
  const upload = state.pages;
  const pages = askable();
  const controller = new AbortController();
  state.controller = controller;
  state.asking = true;
  drawTalk();
  $('chat-hint').hidden = true;
  $('ask').before($('ask-known'));  // the talk begins, so the suggestions go to the question line
  const looking = 'Looking ' + (pages.length > 1 ? (upload.set ? 'in ' : 'on ') + pages.length + (upload.set ? ' documents' : ' pages') : 'for it');
  const waiting = said(reader(), el('p', { class: 'waiting' }, looking, el('b', { 'aria-hidden': 'true' }, '...')));
  $('talk').append(questionSaid(question), waiting);
  $('ask-question').value = '';
  drawSend(true);
  toEnd();
  announce(looking + '.');
  let trouble = '';
  try {
    upload.asked = (upload.asked || 0) + 1;
    const answers = await askPages(pages, question, controller.signal, 'answer-' + upload.asked + '-');
    if (state.controller !== controller) return;
    if (answers.every(({ error }) => error)) throw answers[0].error;
    // Asked again, a question takes the place of the old one.
    for (const page of upload.list) page.answers = page.answers.filter((one) => one.question !== question);
    pages.forEach((page, index) => page.answers.push(answers[index]));
    upload.questions = [...upload.questions.filter((one) => one !== question), question];
    weighAnswers(question);
  } catch (error) {
    trouble = error.name === 'AbortError' ? 'Stopped. There is no answer.' : 'There is no answer. ' + (error.message || 'Kasauti’s server cannot be reached.');
  } finally {
    if (state.controller === controller) { stopWorking(); state.asking = false; }
    drawSend(false);
  }
  if (state.pages !== upload || ($('view-result').hidden && $('view-set').hidden)) return;
  drawChatButton();
  if (trouble) {
    waiting.replaceWith(said('Kasauti', el('p', null, trouble)));
    announce(trouble);
    if (!$('ask-question').value) $('ask-question').value = question;
    return;
  }
  if (!state.talking) return;
  drawTalk();
  drawAskHint();
  const [first] = hitsOf(question);
  // If the answers differ, none of them is picked out.
  if (first && !first.finding.asked.differs) chooseHit(first.page, first.finding); else { state.selected = null; drawRings(); markChosen(); }
  toEnd();
  if (document.activeElement === document.body) $('ask-question').focus({ preventScroll: true });  // the suggestion that was pressed is gone
  const node = $('talk').lastElementChild;
  node.classList.add('fresh');
  announce(node.innerText);
}

function drawSend(asking) {
  $('ask-send').type = asking ? 'button' : 'submit';  // so Enter in the text box never presses Stop
  $('ask-send').textContent = asking ? 'Stop' : 'Ask';
}

function setUpChat() {
  $('ask-open').addEventListener('click', () => { if (state.pages.rest) announce('You can ask when all pages are checked.'); else if (state.talking) closeChat(); else openChat(); });
  $('chat-close').addEventListener('click', closeChat);
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && state.talking && !$('view-result').hidden) closeChat(); });
  $('ask-send').addEventListener('click', (event) => {
    if (!state.controller) return;
    event.preventDefault();  // after the stop it is "Ask" again, and this same click would send the question once more
    state.controller.abort();
  });
  $('ask').addEventListener('submit', (event) => {
    event.preventDefault();
    const question = $('ask-question').value.trim();
    if (state.controller) return;  // one question at a time; what was typed stays
    if (question) askQuestion(question); else $('ask-question').focus();
  });
}
