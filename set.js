'use strict';
/* Several documents of one person, and where they do not say the same. Loaded before app.js and uses its helpers.
   The comparison is made by the backend (bundle/). This page never says which document is right. */

const FEWEST = 2;
const MOST = 6;
const DIFFERENT_PEOPLE = 'These documents may belong to different people.';
const NOT_SURE_TOGETHER = 'Kasauti cannot tell whether these documents belong together.';
/* Does the server's reason speak of different people? If it only found too little in common, that is no sign of it. */
const namesOthers = ({ reason }) => /different people|may be two people/.test(text(reason));
const tooLittle = (matter) => !namesOthers(matter) && /Only the name agrees|No detail shows for certain/.test(text(matter.reason));
/* What the page calls each outcome. An outcome it does not know is treated as "cannot_tell". */
const ACROSS = {
  differs: { words: 'Does not match', look: 'problem' },
  unjudged: { words: 'Does not match', look: 'problem' },  // found by this page, see unjudgedOf
  check: { words: 'Please check', look: 'check' },
  agrees: { title: 'The same in the documents', words: 'The same', look: 'confirmed' },
  twice: { title: 'One document gives a second, unclear reading', words: 'Please check', look: 'check', folded: true },
  single: { title: 'Only in one document', words: 'Only in one', look: 'info', folded: true },
  cannot_tell: { title: 'Kasauti cannot tell', words: 'Cannot tell', look: 'check', folded: true },
};
/* The document that may not belong to the others and is the only reason for this finding, or null. */
const outsideOf = ({ outside }) => (Number.isInteger(outside) ? outside : null);
const outcomeOf = (item) => (!Object.hasOwn(ACROSS, item.outcome) ? 'cannot_tell' : item.outcome === 'check' && onlySecondReading(item) ? 'twice' : item.outcome);
/* All documents give the same value, and the only other one is a second reading in a document that also gives that value,
   under a label that is not certain. It stays something to check, but it is no difference between the documents. */
function onlySecondReading({ values, outside }) {
  if (Number.isInteger(outside)) return false;
  const others = (value) => values.filter((other) => other !== value && other.document === value.document);
  const second = values.filter((value) => value.uncertain === 'its label is not certain' && others(value).length);
  const rest = values.filter((value) => !second.includes(value));
  return second.length > 0 && rest.every((value) => value.counted !== false && plainText(value.value) === plainText(rest[0].value));
}

const sets = {
  available: false,  // does this server compare several documents?
  adding: false,     // the next chosen images are laid beside those already there
  current: null,     // { reply, documents, across, apart }: the comparison on the screen
};

/* ---------- choosing several documents ---------- */

function chooseFiles(files, add) {
  if (!files.length) return;
  const before = !add ? [] : state.papers.length ? state.papers.map(({ file }) => file) : state.file ? [state.file] : [];
  const all = [...before, ...files];
  if (files.some(isPdf)) {
    if (all.length > 1) formError('Choose a PDF by itself. Its pages are checked one by one, and they are not compared with other files.'); else openPdf(files[0]);
    return;
  }
  const problem = files.map(fileProblem).find(Boolean)
    || (all.length > 1 && !sets.available ? 'Choose one image at a time.' : '')
    || (all.length > MOST ? 'Choose up to ' + MOST + ' documents that belong together. These would be ' + all.length + '.' : '');
  if (problem) { formError(problem); return; }
  if (all.length === 1) { setPapers([]); setFile(all[0]); } else { setFile(null); setPapers(all); }
}

function setPapers(files) {
  for (const { url } of state.papers) if (!sets.current || !sets.current.documents.some(({ image }) => image === url)) URL.revokeObjectURL(url);
  state.papers = files.map((file) => ({ file, url: URL.createObjectURL(file) }));
  const many = files.length > 1;
  $('chosen-set').hidden = !many;
  if (!many) return $('chosen-list').replaceChildren();
  $('drop-empty').hidden = true;
  $('remove-file').hidden = false;
  $('remove-file').textContent = 'Remove all';
  $('add-file').hidden = files.length >= MOST;
  $('file-label').textContent = 'Choose other images';
  $('chosen-count').textContent = files.length + ' documents. Kasauti compares them with each other.';
  $('chosen-list').replaceChildren(...state.papers.map(({ file, url }, index) => el('li', null,
    el('img', { src: url, alt: '' }),
    el('span', { class: 'chosen-name' }, file.name),
    el('button', { type: 'button', class: 'link', 'aria-label': 'Remove ' + file.name, onclick: () => {
      const left = state.papers.filter((_, other) => other !== index).map((paper) => paper.file);
      if (left.length === 1) { setPapers([]); setFile(left[0]); } else setPapers(left);
      ($('chosen-list').querySelector('button') || $('file')).focus();
    } }, 'Remove'))));
  announce($('chosen-count').textContent);
}

/* The sample sets, as cards with several papers. A server without them simply shows none. */
async function loadSets() {
  let list = [];
  try {
    const { samples } = await api('/api/bundle/samples');
    list = Array.isArray(samples) ? samples : [];
    sets.available = true;
  } catch { /* one document at a time */ }
  $('file').multiple = sets.available;
  if (!state.file && !state.papers.length) $('file-label').textContent = 'Choose a file';
  if (sets.available) $('file-hint').textContent = 'PDF or photo, up to 15 MB. Or ' + FEWEST + ' to ' + MOST + ' photos that belong together.';
  $('sets-list').hidden = !list.length;
  $('sets-list').replaceChildren(...list.map((sample) => card('sample-set', sample.documents.slice(0, 3).map((page) => text(page.image_url)), text(sample.title),
    plural(sample.documents.length, 'document', 'documents') + ' of one person', () => investigateSet({
      sampleId: sample.id,
      documents: sample.documents.map((page) => ({ name: text(page.name), image: text(page.image_url) })),
    }))));
}

/* ---------- asking ---------- */

async function investigateSet(request) {
  forgetSet();
  forgetPages();
  formError('');
  const full = { ...request, image: request.documents[0].image };
  state.lastRequest = full;
  state.result = null;
  if (!inHistory()) history.pushState({ kasauti: true }, '');
  const controller = new AbortController();
  state.controller = controller;
  showWorking(full);
  try {
    const body = new FormData();
    if (request.sampleId) body.append('sample_id', request.sampleId);
    else for (const { file } of request.documents) body.append('files', file);
    if (request.records) body.append('records', request.records);
    const reply = await api('/api/bundle', { method: 'POST', body, signal: controller.signal });
    if (state.controller !== controller) return;
    sets.current = readSet(reply, full);
    sets.current.pages = pagesOfSet(sets.current);
    clearForm();
    history.replaceState({ kasauti: true, set: true }, '');
    drawSet();
  } catch (error) {
    if (state.controller === controller) { forgetSet(); showFailure(error); }
  } finally {
    if (state.controller === controller) stopWorking();
  }
}

function forgetSet() {
  if (sets.current) for (const { image, file } of sets.current.documents) if (file) URL.revokeObjectURL(image);
  sets.current = null;
}

/* Brings the reply into the order in which it is shown. */
function readSet(reply, request) {
  const matter = reply.same_matter || {};
  if (!Array.isArray(reply.documents) || reply.documents.length !== request.documents.length || !Array.isArray(reply.across)) throw new ApiError('unusable', '');
  const documents = reply.documents.map((entry, number) => {
    const { result } = entry;
    if (result && !(Array.isArray(result.findings) && result.findings.every((finding) => finding && Object.hasOwn(OUTCOMES, finding.outcome)))) throw new ApiError('unusable', '');
    return { ...request.documents[number], number, entry, result, findings: result ? prepareFindings(result.findings) : [], choices: {} };
  });
  nameDocuments(documents);
  // Documents that do not fit the others are named. Without a clear larger group, nobody can say which one does not fit.
  const groups = Array.isArray(matter.groups) ? matter.groups : [];
  const [largest, second] = [...groups].sort((a, b) => b.length - a.length);
  const apart = new Set(groups.length > 1 && largest.length > second.length ? groups.filter((group) => group !== largest).flat() : []);
  for (const { number, entry } of documents) if (apart.has(entry.same_as)) apart.add(number);
  const unjudged = unjudgedOf(documents, reply.across);
  const across = Object.keys(ACROSS).flatMap((outcome) => [...unjudged, ...reply.across].filter((item) => outcomeOf(item) === outcome));
  const compared = new Set(groups.flat());
  return { reply, matter, documents, across, unjudged, apart, compared, groups, records: request.records || null };
}

/* The server compares only the kinds of detail it has rules for (bundle/meanings.py). Under any other label, two documents can say different
   things too, such as a fee. Those are shown in the same way, because the page only compares and never says which value is right. If one side
   is not certain, it is only something to check. Left out are the number and the date of the paper itself, which
   every paper has of its own. */
const OF_THE_PAPER = /^(document|invoice|receipt|bill|challan|voucher|slip|letter|form|page|serial)( no| number| date)$|^(date|dated|issue date|issued on|date of issue)$/;
function unjudgedOf(documents, across) {
  const entries = documents.flatMap(({ number, findings }) => findings.filter((finding) => valueOf(finding) && !isUnnamed(finding) && !OF_THE_PAPER.test(plainText(finding.label).replace(/[^\p{L}\p{N}]+/gu, ' ').trim()))
    .map((finding) => ({ label: text(finding.label), place: number, value: valueOf(finding), finding })));
  const judged = (same) => across.some(({ values }) => values.some((one) => same.some(({ label }) => label === one.label)) && same.every(({ place }) => values.some((one) => one.document === place)));
  const certain = (same) => differentUnderOneLabel(same.filter(({ finding }) => finding.outcome === 'accepted')).length > 0;
  return differentUnderOneLabel(entries).filter((same) => !judged(same)).map((same) => ({
    label: same[0].label, outcome: certain(same) ? 'unjudged' : 'check', outside: null,
    values: same.map(({ place, value, finding }) => ({ document: place, name: text(documents[place].entry.name), label: text(finding.label), value, finding: finding.id, status: finding.status, box: boxesOf(finding)[0] || null,
      uncertain: finding.outcome === 'accepted' ? null : 'Kasauti did not confirm this value' })),
    reason: 'The same label has different values in these documents.', action: 'Compare it yourself.' }));
}

/* ---------- names of the documents ---------- */

const listed = (names) => (names.length < 2 ? names.join('') : names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1]);
const short = (value) => (text(value).length > 60 ? text(value).slice(0, 57).trimEnd() + '…' : text(value));
const plainText = (value) => text(value).toLowerCase().replace(/\s+/g, ' ').trim();
const capital = (words) => words.charAt(0).toUpperCase() + words.slice(1);

/* What cameras, scanners and programs call a file. Alone, such a word says nothing. */
const NO_NAME = /^(img|image|dsc|dscn|pxl|mvimg|photo|pic|picture|scan|scanned|screenshot|whatsapp|file|doc|document|page|copy|at|am|pm|new|untitled)$/i;
/* The telling words of every file name: "trek_4_bus_pass.png" gives ["bus", "pass"]. Numbers are left out, and so is the beginning that all have
   in common, if a real word is left everywhere. */
function wordsOfFiles(files) {
  const all = files.map((file) => file.replace(/\.\w+$/, '').split(/[^\p{L}\p{M}\p{N}]+/u).filter((word) => word && !/^\p{N}+$/u.test(word) && !(word.length >= 6 && /\p{N}/u.test(word))));
  const first = all[0] || [];
  let common = 0;
  while (common < first.length && all.every((words) => (words[common] || '').toLowerCase() === first[common].toLowerCase())) common += 1;
  const tells = (words) => words.some((word) => [...word].length > 2 && !NO_NAME.test(word));
  while (common && !all.every((words) => tells(words.slice(common)))) common -= 1;
  return all.map((words) => (tells(words) ? words.slice(common) : []));
}

/* Gives every document a short name of its own: its kind of paper, if no other has it and it says more than "Document" or "Bill", else the
   words of its file, else "Document 3". Two are never called the same. */
function nameDocuments(documents) {
  const kind = ({ result }) => { const type = text(result && result.document && result.document.type); return /^(unknown|document|bill)?$/i.test(type) ? '' : type; };
  const files = wordsOfFiles(documents.map(({ entry }) => text(entry.name)));
  for (const [index, page] of documents.entries()) {
    const own = kind(page) && documents.filter((other) => kind(other).toLowerCase() === kind(page).toLowerCase()).length === 1 ? kind(page) : '';
    page.title = capital(own || files[index].map((word) => ([...word].length === 1 ? word.toUpperCase() : word)).join(' ')).slice(0, 40).trim() || 'Document ' + (index + 1);
  }
  const names = documents.map(({ title }) => title.toLowerCase());
  for (const [index, page] of documents.entries()) if (names.filter((name) => name === names[index]).length > 1) page.title += ' ' + (index + 1);
}
/* In a sentence: "the bus pass", but "document 3", "card A" and "NA01" */
function inWords({ title }) {
  const small = /^\p{Lu}(\p{Lu}|\P{L})/u.test(title) ? title : title.charAt(0).toLowerCase() + title.slice(1);
  return (/ \p{L}$|\p{N}/u.test(title) ? '' : 'the ') + small;
}
const theDocuments = (numbers) => listed(numbers.map((number) => inWords(sets.current.documents[number])));

/* A sentence of the server with these names instead of the files. It says too that differences are not listed; this page lists them. */
function inOurWords(sentence) {
  const { documents } = sets.current;
  let left = text(sentence).replace(' So differences between them are not listed as problems.', '');
  const names = documents.map(({ entry }) => text(entry.name));
  const shown = documents.map((page, index) => [names.filter((name) => name === names[index]).length > 1 ? names[index] + ' (document ' + (index + 1) + ')' : names[index], page]).sort(([a], [b]) => b.length - a.length);
  shown.forEach(([name], index) => { left = left.replaceAll(name, '\u0000' + index + '\u0000'); });
  // A name at the start of a sentence begins with a capital letter.
  return left.replace(/\u0000(\d+)\u0000/g, (_, index, at) => (at === 0 || /[.!?] $/.test(left.slice(0, at)) ? capital(inWords(shown[index][1])) : inWords(shown[index][1]))).trim();
}

/* ---------- which values are the same ---------- */

/* A document outside the group is shown, but it can neither confirm nor contradict the others. If no documents belong
   together, nothing is counted, and then no value stands apart from the others. */
const leftOut = (value, item) => value.counted === false && item.values.some((other) => other.counted);

/* The different wordings of one detail, each with the documents that give it. */
function valuesOf(item) {
  const found = new Map();
  for (const { value, document } of item.values) {
    const same = found.get(plainText(value));
    if (same) same.documents.add(document); else found.set(plainText(value), { value, documents: new Set([document]) });
  }
  return [...found.values()].map(({ value, documents }) => ({ value, documents: [...documents] }));
}

const TITLES = /^(mr|mrs|ms|miss|dr|prof|shri|smt|sri)\.? /;
/* "Mr. Asha Verma" and "asha verma" are one name, "NC-2021" and "NC 2021" one number. */
const formOf = (value, kind) => (kind === 'name' ? plainText(value).replace(TITLES, '').split(/[\s.]+/).filter(Boolean).sort().join(' ') : kind === 'id' ? plainText(value).replace(/[^\p{L}\p{M}\p{N}]/gu, '') : oneForm(value));

/* Is it certain that the documents say different things here? Not if only a label, a reading or the meaning of a value is in doubt. */
const surelyDiffers = (item) => ['differs', 'unjudged'].includes(outcomeOf(item)) || (outcomeOf(item) === 'check' && /It is not certain that (these documents belong|this document belongs)/.test(text(item.reason)));

/* The clear values in groups, the largest first: [{ value, documents, odd }]. odd: it differs from the value that most documents give, or no
   value has a majority. It never means that this value is wrong. */
function sidesOf(item) {
  const groups = new Map();
  for (const one of item.values) {
    if (one.uncertain || (leftOut(one, item) && !surelyDiffers(item))) continue;
    const form = formOf(one.value, item.kind);
    const group = groups.get(form) || { form, value: one.value, documents: new Set() };
    group.documents.add(one.document);
    groups.set(form, group);
  }
  const sides = [...groups.values()].sort((a, b) => b.documents.size - a.documents.size);
  const most = sides.length > 1 && sides[0].documents.size > 1 && sides[0].documents.size > sides[1].documents.size;
  return sides.map((side, index) => ({ ...side, documents: [...side.documents], odd: surelyDiffers(item) && sides.length > 1 && !(most && index === 0) }));
}

/* "Rs. 3,200 in 2 documents, but Rs. 2,300 in the receipt." as pieces: text, or { value, odd } */
function sentenceOf(item) {
  const clear = sidesOf(item);
  const sides = clear.length ? clear : valuesOf(item);  // nothing is certain: every document says so itself
  const said = ({ value, documents, odd }) => [{ value, odd }, ' in ' + (documents.length > 1 ? documents.length + ' documents' : theDocuments(documents))];
  const pieces = sides.flatMap((side, index) => [index === 0 ? '' : index === 1 ? (surelyDiffers(item) ? ', but ' : ', ') : index === sides.length - 1 ? ' and ' : ', ', ...said(side)]);
  if (pieces.length) pieces.push('.');
  if (clear.length) for (const { value, document, uncertain } of item.values) if (uncertain) pieces.push((pieces.length ? ' ' : '') + 'Not certain in ' + theDocuments([document]) + ': ', { value, odd: false }, '.');
  return pieces;
}
const spoken = (pieces) => pieces.map((piece) => (typeof piece === 'string' ? piece : text(piece.value))).join('');

/* ---------- words ---------- */

/* That two files may show the same paper is a side note, not a part of the verdict: [the reason, ...the notes] */
const photoNotes = (reason) => {
  const notes = text(reason).match(/[^ ]+ may be another picture of the same paper as .+?\.(?= |$)/g) || [];
  return [notes.reduce((left, note) => left.replace(note, ''), text(reason)).replace(/ {2,}/g, ' ').trim(), ...notes];
};
const strangerTitle = (number) => (tooLittle(sets.current.matter) ? 'Kasauti cannot tell whether ' + theDocuments([number]) + ' belongs to the others' : capital(theDocuments([number])) + ' may belong to someone else');
const isCopy = ({ entry }) => entry.same_as !== null && entry.same_as !== undefined;
const isDifference = (item) => ['differs', 'unjudged'].includes(outcomeOf(item));
/* These are shown large, one below the other. All others stand in lists. */
const isShownLarge = (item) => isDifference(item) || outcomeOf(item) === 'check';

/* Between two people a difference is no problem, if every reading of it is certain. */
const isOrdinary = (item) => isShownLarge(item) && item.values.every((one) => !one.uncertain) && sidesOf(item).length > 1;

function setWords() {
  const { across, matter, documents, compared, groups, apart } = sets.current;
  const of = (outcome) => across.filter((item) => outcomeOf(item) === outcome).length;
  const [check, unknown, agrees, twice] = ['check', 'cannot_tell', 'agrees', 'twice'].map(of);
  const differs = across.filter(isDifference).length;
  const outside = [...new Set(across.map(outsideOf))].filter((number) => number !== null);
  const lost = documents.some((page) => !isCopy(page) && !compared.has(page.number));
  const [reason, ...photos] = photoNotes(matter.reason);
  const strangers = matter.answer === 'no' || (matter.answer !== 'yes' && (groups.length > 1 || namesOthers(matter)));
  const alone = outside.length === 1 ? outside[0] : apart.size === 1 ? [...apart][0] : null;
  const people = strangers && (alone === null ? namesOthers(matter) : !tooLittle(matter));
  const inside = of('differs') > 0 && apart.size > 0;  // a real difference between the documents that do belong together
  const doubted = alone !== null ? strangerTitle(alone) + '.' : people ? DIFFERENT_PEOPLE : NOT_SURE_TOGETHER;
  let title;
  if (people && !inside) title = doubted;
  else if (differs) title = plural(differs, 'detail does', 'details do') + ' not match.';
  else if (strangers) title = doubted;
  else if (compared.size < 2) title = 'These documents could not be compared.';
  else if (check || unknown) title = 'No certain difference, but ' + (check + unknown === 1 ? 'one detail needs' : check + unknown + ' details need') + ' a person to look.';
  else title = twice ? 'No certain difference was found.' : 'No difference was found.';
  const ours = inOurWords(reason);
  const nothing = (/(?:^|\. )([^.]*gave no details that can be compared[^.]*\.)/.exec(ours) || ['', ''])[1];
  const onlyName = strangers && !people && alone !== null && /Only the name agrees/.test(reason);
  const together = onlyName ? ['Only the name shows that ' + theDocuments([alone]) + ' belongs to the others. Two people can have the same name.', nothing].filter(Boolean).join(' ') : ours;
  const others = people && !inside;
  // Two people rightly have two names and two birth dates: that is said once, and no detail is called a problem.
  const ordinary = others ? across.filter(isOrdinary).length : 0;
  const expected = ordinary ? ' For two people, different details are normal. If all documents should be about one person, look for the wrong one.' : '';
  const reasonOnce = ours.replace(/\s*The documents may belong to different people\./, title === DIFFERENT_PEOPLE ? '' : '$&');
  return {
    title, people: others,
    // That these may be different people comes first. Whether they belong together at all is a quiet sentence after the details.
    doubt: others ? reasonOnce + expected : people ? (inside ? (alone !== null ? strangerTitle(alone) : 'Some of these documents may belong to someone else') + '. ' : '') + ours : '',
    together: people ? '' : together,
    photos: inOurWords(photos.join(' ')),
    counts: [[documents.length, 'documents', ''], [agrees, agrees === 1 ? 'detail is the same' : 'details are the same', 'confirmed'], [ordinary, ordinary === 1 ? 'detail is different' : 'details are different', ''], [check + (others ? differs : 0) - ordinary, 'to compare yourself', 'check']].filter(([n]) => n),
    summary: [title, ...across.filter(isShownLarge).map((item) => text(item.label) + ': ' + spoken(sentenceOf(item))), people ? ours : together].filter(Boolean).join(' '),
  };
}

/* ---------- drawing ---------- */

function drawSet() {
  const { reply, documents, across } = sets.current;
  showView('set');
  state.pages = sets.current.pages;
  state.talking = false;
  drawChatButton();
  const unread = documents.every(({ result }) => notRead(result));
  showMode(reply.reader, unread, documents.filter(({ result }) => result && !notRead(result)).map(({ result }) => savedOn(result.reader)));
  const words = setWords();
  const say = (id, sentence) => { $(id).hidden = !sentence; $(id).textContent = sentence; };
  $('set-title').textContent = words.title;
  $('set-counts').replaceChildren(...words.counts.flatMap(([n, what, look], index) => [index ? el('span', { 'aria-hidden': 'true' }, '•') : '', el('span', { class: 'count ' + look }, el('b', null, String(n)), ' ' + what)]));
  say('set-doubt', words.doubt);
  say('set-together', words.together);
  say('set-photos', words.photos && 'Side note: ' + words.photos);
  $('view-set').classList.toggle('strangers', words.people);
  sets.current.summary = words.summary;
  $('set-details').replaceChildren(...across.filter(isShownLarge).map(detailBlock));
  $('set-lists').replaceChildren(...['agrees', 'twice', 'single', 'cannot_tell'].map((outcome) => [outcome, across.filter((item) => outcomeOf(item) === outcome)]).filter(([, items]) => items.length).map(listOf));
  $('set-how').hidden = !across.length;
  $('set-how').open = false;
  $('set-how-list').replaceChildren(...across.flatMap((item) => [el('dt', null, text(item.label)), el('dd', null, [inOurWords(item.reason), item.action && !isDifference(item) ? inOurWords(item.action) : ''].filter(Boolean).join(' '))]));
  $('set-documents').replaceChildren(...documents.map(documentItem));
  announce(words.summary);
  $('set-title').focus({ preventScroll: true });
}

/* A long file name may only break after a _ or -, not inside a word. */
const breakable = (name) => name.split(/(?<=[_-])/).flatMap((part) => [part, el('wbr')]);

/* One detail that is not the same: what it is on the left, and on the right only the documents that give it. */
function detailBlock(item, index) {
  const { documents } = sets.current;
  const differs = isDifference(item);
  const ordinary = $('view-set').classList.contains('strangers') && isOrdinary(item);  // two people rightly have two names
  const sides = sidesOf(item);
  const sideOf = (one) => (one.uncertain ? null : sides.find(({ form }) => form === formOf(one.value, item.kind)));
  const rank = (one) => { const at = sides.indexOf(sideOf(one)); return at < 0 ? sides.length : at; };
  const given = item.values.filter((one, at) => item.values.findIndex((other) => other.document === one.document && plainText(other.value) === plainText(one.value)) === at).sort((a, b) => rank(a) - rank(b));
  const without = documents.filter((page) => !isCopy(page) && page.findings.some((finding) => finding.answer) && !item.values.some(({ document }) => document === page.number));
  const id = 'detail-' + index;
  return el('section', { class: 'detail ' + outcomeOf(item) + (ordinary ? ' ordinary' : ''), 'aria-labelledby': id },
    el('div', { class: 'detail-say' },
      el('h2', { id }, ordinary ? null : icon(differs ? 'problem' : 'check'), el('span', null, text(item.label))),
      el('p', { class: 'detail-sentence' }, ...sentenceOf(item).map((piece) => (typeof piece === 'string' ? piece : el('b', { class: (piece.odd ? 'odd' : '') + (text(piece.value).length > 24 ? ' long' : '') }, short(piece.value))))),
      ordinary ? null : el('p', { class: 'detail-ask' }, differs ? 'Which one is right?' : 'Please check'),
      without.length ? el('p', { class: 'soft' }, 'Not in ' + (without.length > 1 ? 'the other ' + without.length + ' documents' : theDocuments([without[0].number]))) : null),
    el('ol', { class: 'detail-papers' }, ...given.map((one) => paperOf(item, one, sideOf(one), sides))));
}

const goodBox = (box) => Array.isArray(box) && box.length === 4 && box.every(Number.isFinite) && box[2] > box[0] && box[3] > box[1];
const HIGH = 5 / 14;  // a piece of a page is this high for its width

/* One document that gives the detail: a piece of its page with a ring round the value, and the value. A press opens it there. */
function paperOf(item, one, side, sides) {
  const page = sets.current.documents[one.document];
  const odd = Boolean(side && side.odd);
  const other = odd && sides.find((another) => another !== side);
  const { width, height } = (page.result && page.result.document) || {};
  const sheet = el('span', { class: 'piece-sheet' }, el('img', { src: page.image, alt: '' }));
  if (goodBox(one.box) && width > 0 && height > 0) {
    const tall = height / width / HIGH;  // the page, measured in pieces
    sheet.style.top = -100 * Math.max(0, Math.min(Math.max(0, tall - 1), (one.box[1] + one.box[3]) / 2 * tall - 0.58)) + '%';
    const ring = el('span', { class: 'value-ring' });
    place(ring, one.box, 1.8, width / height);
    sheet.append(ring);
  }
  const placed = sheet.childElementCount > 1;  // without a known place no piece of the page is shown, because it would be the wrong one
  const finding = page.findings.find((found) => found.id === one.finding);
  return el('li', { class: odd ? 'odd' : null, 'data-document': page.number },
    el('b', { class: 'paper-title' }, page.title),
    el('span', { class: 'paper-file' }, ...breakable(text(page.entry.name))),
    el('button', { type: 'button', class: 'paper-piece' + (placed ? '' : ' no-place'), 'aria-label': 'Open ' + inWords(page) + ' at ' + text(item.label) + ', ' + short(one.value), onclick: () => { openDocument(page.number, true); if (finding) goTo(finding.key); } }, placed ? sheet : 'Its place on the page was not found. Open the page'),
    el('p', { class: 'paper-value' + (isLong(one.value) ? ' long' : '') }, ...(other && item.kind === 'name' ? differing(one.value, other.value) : [text(one.value)])),
    one.uncertain ? el('p', { class: 'soft' }, 'Please check. Not certain: ' + text(one.uncertain) + '.') : null,
    leftOut(one, item) ? el('p', { class: 'soft' }, 'It is not certain that this document belongs to the others.') : null);
}

/* The other details as lists: label, value, and a word about it. */
function listOf([outcome, items]) {
  const { title, words, look, folded } = ACROSS[outcome];
  const row = (item) => el('div', { class: 'detail-row' }, el('span', { class: 'detail-label' }, text(item.label)),
    el('span', { class: 'detail-value' }, ...valuesOf(item).flatMap(({ value, documents }, index) => [index ? ', ' : '', short(value), outcome === 'agrees' ? '' : el('span', { class: 'soft' }, ' in ' + theDocuments(documents))]),
      outcome === 'agrees' && item.values.some((one) => one.uncertain) ? el('span', { class: 'soft' }, ' Not certain in ' + theDocuments(item.values.filter((one) => one.uncertain).map((one) => one.document)) + '.') : ''),
    el('span', { class: 'status ' + look }, icon(look), words));
  return folded ? el('details', { class: 'fold list ' + outcome + '-list' }, el('summary', null, title + ' (' + items.length + ')'), ...items.map(row))
    : el('section', { class: 'list ' + outcome + '-list' }, el('h2', null, title, ' ', el('span', null, String(items.length))), ...items.map(row));
}

function stillToCheck({ findings, choices }) {
  const { all, left } = countChecks(findings, choices);
  return !all ? '' : left ? left + ' to check' : 'All checked by you';
}

/* Every document can be opened here, also one without any difference. */
function documentItem(page) {
  const { number, entry, result, findings, title } = page;
  const { matter, apart } = sets.current;
  const problems = findings.filter((finding) => finding.outcome === 'problem' && !finding.lead).length;
  const note = isCopy(page) ? 'The same picture as ' + text(sets.current.documents[entry.same_as].entry.name) + '. It counts only once.'
    : !result ? 'This document could not be read. ' + plainTrouble(text(entry.error && entry.error.message))
      : !findings.some((finding) => finding.answer) ? 'No details could be read here.'
        : apart.has(number) && !tooLittle(matter) ? 'This document may belong to someone else.' : '';
  return el('li', { 'data-document': number },
    result ? el('button', { type: 'button', class: 'link', onclick: () => openDocument(number, true) }, title) : el('b', null, title),
    el('span', { class: 'paper-file' }, ...breakable(text(entry.name))),
    el('span', { class: 'soft paper-still' }, [problems ? plural(problems, 'problem', 'problems') : '', result ? stillToCheck(page) : ''].filter(Boolean).join(', ')),
    note ? el('span', { class: 'soft' }, note) : null);
}

/* ---------- one document of the set, and back ----------
   In the browser's history the comparison is one step after the start, and an opened document one more. */

const openFromSet = () => Boolean(sets.current && history.state && history.state.document !== undefined);

function openDocument(number, step) {
  if (!sets.current.documents[number].result) return;
  if (step) history.pushState({ kasauti: true, set: true, document: number }, '');
  openPage(number);
}

/* The documents as pages of one upload, so that a question can be about all of them. */
function pagesOfSet({ documents, records }) {
  return { single: true, set: true, name: 'comparison', of: documents.length, at: 0, questions: [], list: documents.map(({ number, entry, result, findings, choices, file, image, name, title }) => (
    { number: number + 1, title, result, findings, choices, error: entry.error || null, answers: [], request: { file: file || null, image, name: text(name || entry.name), question: '', records, fixed: !file } })) };
}

/* Shows what a step in the history stands for. False if it is not about several documents. */
function setFromHistory() {
  const at = history.state;
  if (!at || !at.set || !sets.current) return false;
  if (!state.asking) {  // a question goes on while somebody looks at another document
    if (state.controller) state.controller.abort();
    stopWorking();
  }
  if (at.document !== undefined) { openDocument(at.document, false); return true; }
  drawSet();
  if (sets.returnTo !== undefined) {  // the chat was closed: everything is where it was
    window.scrollTo({ top: sets.returnTo, behavior: 'instant' });
    $('ask-open').focus({ preventScroll: true });
    sets.returnTo = undefined;
  }
  return true;
}

/* ---------- report ---------- */

function setJson() {
  const { reply, documents, summary, pages } = sets.current;
  return JSON.stringify({
    ...reportHead('Kasauti comparison of ' + documents.length + ' documents'),
    comparison_id: reply.id, reader: reply.reader, typed_file: reply.records_name, summary,
    files_changed: 'None. Kasauti does not say which document is right.',
    same_matter: reply.same_matter, across: reply.across, different_under_one_label: sets.current.unjudged.map(({ label, outcome, reason, values }) => ({ label, result: ACROSS[outcome].words, reason, values: values.map(({ document, name, value, status }) => ({ document: name, short_name: documents[document].title, value, status })) })),
    documents: documents.map(({ number, entry, result, findings, choices, title }) => ({ name: entry.name, short_name: title, same_picture_as: entry.same_as === null ? null : reply.documents[entry.same_as].name, error: entry.error, ...(result ? { ...documentReport(result, findings, choices), ...questionReports(pages.list[number]) } : {}) })),
  }, null, 2);
}

/* "Receipt: trek_3_receipt.png" */
const named = ({ title }, file) => title + ': ' + text(file);
/* The comparison first, then the rows of every document, in the same columns as the report on one document. */
function setCsv() {
  const { reply, documents, across, pages } = sets.current;
  const row = (values) => CSV_COLUMNS.map((column) => values[column]);
  const common = { 'Answer source': answerSource(null, reply.reader, documents.every(({ result }) => notRead(result))), Document: 'All documents together', 'Typed file': reply.records_name };
  const rows = [row({ ...common, Item: 'Do they belong together?', Answer: reply.same_matter.answer, Reason: reply.same_matter.reason })];
  for (const item of across) {
    rows.push(row({ ...common, Item: item.label, Answer: item.values.map(({ document, name, value }) => named(documents[document], name) + ': ' + text(value)).join(' | '), Outcome: ACROSS[outcomeOf(item)].words, 'What to do': item.action, Reason: item.reason }));
  }
  const at = CSV_COLUMNS.indexOf('Document');
  for (const page of documents) {
    const { number, entry, result, findings, choices } = page;
    if (result) rows.push(...[...csvRows(result, findings, choices), ...answerRows(pages.list[number])].map((cells) => cells.with(at, named(page, entry.name))));
    else rows.push(row({ ...common, Document: named(page, entry.name), Outcome: 'Not checked', Reason: entry.error ? plainTrouble(text(entry.error.message)) : 'The same picture as ' + reply.documents[entry.same_as].name }));
  }
  return csvTable(rows);
}

function setUpSets() {
  $('back-to-set').addEventListener('click', () => history.back());
}
