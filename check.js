'use strict';
/* What a person decides about a value that Kasauti did not accept. Loaded before app.js and uses its helpers.
   A choice is a note of the person. It never changes a finding, a status, a count of accepted values or a file. */

const LONGEST_TYPED = 200;
const YOURS = 'Checked by you';

/* A value somebody has to look at: it was not accepted, and there is something to look at. */
const needsPerson = (finding) => finding.outcome !== 'accepted' && Boolean(text(finding.answer) || boxesOf(finding).length || finding.on_the_page);
const isTypedFile = (label) => text(label) === TYPED_FILE;
const sameWords = (a, b) => { const plain = (value) => plainText(value).replace(/(?<=\d)[, ](?=\d)/g, ''); return plain(a) === plain(b); };

/* ---------- what was read ---------- */

/* What the step says it read, if that is not the first reading. The sentences come from kasauti/tools.py. A sentence this does
   not know gives nothing: a reading is never guessed. */
function otherReading(step, first) {
  const detail = text(step.detail);
  if (step.tool === 'zoom_in') {
    const after = /^(?:Letter by letter, )?(?:a|the prepared) close-up (says|may say) /i.exec(detail);
    if (!after) return null;
    const rest = detail.slice(after[0].length);
    const ends = after[1] === 'may say' ? [', but it is hard to read there too.']
      : [', not ' + first, '. It is not certain whether that means the same as ', ', which is only partly the same as '];
    const end = ends.map((words) => rest.lastIndexOf(words)).find((at) => at > 0);
    return end === undefined ? null : { who: 'second', value: rest.slice(0, end), sure: after[1] === 'says' };
  }
  if (step.tool !== 'second_reader') return null;
  const found = /^An outside reader reads (.+?)(?:, not |\. It is not certain whether )/.exec(detail) || /^The text reader saw (.+) here, but both readings /.exec(detail);
  return found && { who: 'reader', value: found[1], sure: true };
}

/* The readings of one value: [{ who, value }], the first one first, and the others only if they differ from it. */
function ownReadings(finding) {
  const { suggestion, steps } = finding;
  const first = text(finding.answer);
  const all = [{ who: 'first', value: first, sure: true }, ...steps.map((step) => otherReading(step, first)).filter(Boolean)];
  if (suggestion && text(suggestion.target) === text(finding.label)) all.push({ who: 'second', value: text(suggestion.to), sure: true });
  const differs = all.slice(1).filter(({ value }) => value && !sameWords(value, first));
  return [all[0], ...['second', 'reader'].flatMap((who) => differs.filter((one) => one.who === who).slice(0, 1))].filter(({ value }) => value);
}
/* A finding about two mentions of one detail has a first reading for each, so there the two mentions are given instead. */
function readingsOf(finding) {
  const { on_the_page: page } = finding;
  if (page) return [{ who: 'answer', value: text(finding.answer) }, ...page.map(({ label, value }) => ({ who: 'place', value, label }))].filter(({ value }) => value);
  const { conflict } = finding;
  const both = conflict && Array.isArray(finding.field_keys) && finding.field_keys.length > 1 && !isTypedFile(conflict.right_label);
  return both ? [conflict.left, conflict.right].map((value, side) => ({ who: 'mention', value: text(value), label: text(side ? conflict.right_label : conflict.left_label) })).filter(({ value }) => value) : ownReadings(finding);
}

const whoRead = ({ who, label, sure }) => ({
  first: isSample() ? 'First reading (prepared)' : 'Patram read first',
  second: (isSample() ? 'Second reading, close-up (prepared)' : 'Patram read the second time, in a close-up') + (sure ? '' : ', not clearly'),
  reader: 'An ordinary text reader saw',
  mention: label,
  answer: isSample() ? 'Prepared answer' : 'Patram answered',
  place: label ? 'Under “' + label + '” the page says' : 'The page also says',
})[who];

/* What a person can choose with one click: every reading, and what the typed file says. A shortened text cannot be chosen.
   If the other side of a problem is a value of its own, such as the end date, each side is asked about alone. */
function optionsOf(finding) {
  const readings = finding.lead || relatedTo(finding).length ? ownReadings(finding) : readingsOf(finding);
  const { conflict } = finding;
  const typed = conflict && isTypedFile(conflict.right_label) && text(conflict.right) ? [{ who: 'typed_file', value: text(conflict.right) }] : [];
  const all = [...readings, ...typed].filter(({ value }) => !value.endsWith('…'));
  return all.filter(({ value }, index) => !all.slice(0, index).some((other) => sameWords(other.value, value)));
}

const HOW = { first: 'chose the first reading', second: 'chose the second reading', reader: 'chose what the ordinary text reader saw', mention: 'chose one of the two places', answer: 'chose the answer to the question', place: 'chose what stands under the label', typed_file: 'chose what the typed file says', typed: 'typed it', corrected: 'corrected what Patram misread', kept: 'corrected another value of the same problem', on_none: 'said that nothing is wrong here', on_paper: 'said that the mistake is on the paper', on_typed_file: 'said that the mistake is in the typed file' };

/* What a choice means for the correction that Kasauti suggested, or null if it suggested none. */
function correctionWords(finding, choice) {
  if (!finding.suggestion) return null;
  return sameWords(choice.value, finding.suggestion.to) ? 'Correction confirmed' : sameWords(choice.value, finding.suggestion.from) ? 'Kept as it is' : 'Neither the old nor the suggested value';
}

/* ---------- counting ---------- */

function countChecks(findings, choices) {
  const all = findings.filter(needsPerson);
  const open = all.filter(({ key }) => !choices[key]);
  return { all: all.length, left: open.length, open };
}

function stillWords({ all, left }) {
  if (!all) return '';
  if (!left) return all === 1 ? 'You checked the one value that needed you.' : 'You checked all ' + all + ' values that needed you.';
  return left + ' of ' + plural(all, 'value', 'values') + ' still ' + (left === 1 ? 'needs' : 'need') + ' you.';
}

/* ---------- deciding ---------- */

/* Notes what a person decided, or undoes it. After a choice the next open value comes by itself, a moment later. */
function settle(finding, choice) {
  const page = pageOf(finding);
  if (choice) page.choices[finding.key] = choice; else delete page.choices[finding.key];
  const count = countChecks(page.findings, page.choices);
  announce((choice ? YOURS + ': ' + short(choice.value) + '.' : 'Your choice was undone.') + ' ' + stillWords(count));
  if (page === here()) drawMarks();
  if (state.talking) {
    state.before.changed = true;
    drawTalk();
    return;
  }
  select(finding.key);
  const block = $('findings').querySelector('section.check');
  block.classList.add('fresh');
  block.querySelector('button').focus({ preventScroll: true });
  if (!choice || !count.left) return;
  const at = state.findings.indexOf(finding);
  const next = count.open.find((one) => state.findings.indexOf(one) > at) || count.open[0];
  setTimeout(() => { if (state.selected === finding.key && state.choices[finding.key] === choice && !state.talking) goTo(next.key); }, 900);
}

const undoButton = (finding) => el('button', { type: 'button', class: 'link undo', 'aria-label': 'Undo: ' + nameOf(finding), onclick: () => settle(finding, null) }, 'Undo');

/* Asks what the paper says, or shows what a person decided. */
function decide(finding) {
  if (!needsPerson(finding)) return null;
  const choice = choiceOf(finding);
  const block = el('section', { class: 'check' + (choice ? ' done' : ''), 'aria-label': 'Your check of ' + nameOf(finding) });
  if (choice) {
    const { suggestion } = finding;
    const correction = correctionWords(finding, choice);
    block.append(el('p', { class: 'yours' }, icon('yours'), choice.value), el('span', { class: 'soft' }, YOURS), undoButton(finding));
    if (suggestion && isTypedFile(suggestion.target) && correction !== 'Kept as it is') block.append(el('p', { class: 'hint' }, text(finding.action) + ' Kasauti changes no file.'));
    return block;
  }
  const options = optionsOf(finding);
  const mentions = options.some(({ who }) => who === 'mention');
  // One long value stands right above the button, so it is not written on it again.
  const says = ({ who, value }) => (options.length === 1 ? (value.length > 30 ? 'Yes, it says this' : 'Yes, it says ' + short(value)) : (mentions ? 'The right one is ' : 'It says ') + short(value)) + (who === 'typed_file' ? ', like the typed file' : '');
  const typing = typingForm(finding, () => { typing.hidden = true; own.hidden = false; own.focus(); });
  const own = el('button', { type: 'button', class: 'button', 'aria-expanded': 'false', onclick: () => { typing.hidden = false; own.hidden = true; typing.querySelector('input').focus(); } }, mark('pen'), 'Type it myself');
  const asked = tabOf(finding) === 'problem' && (finding.lead || relatedTo(finding).length) ? text(finding.label) + ': what does the paper say?' : mentions ? 'Which one is right?' : options.length === 1 ? 'Does the paper say this?' : 'What does the paper say?';
  block.append(el('p', { class: 'asks' }, asked), el('div', { class: 'choices' },
    ...options.map((option) => el('button', { type: 'button', class: 'button main', onclick: () => settle(finding, { value: option.value, how: option.who }) }, says(option))), own), typing);
  return block;
}

function typingForm(finding, close) {
  const id = finding.key + '-typed';
  const input = el('input', { type: 'text', id, autocomplete: 'off', placeholder: 'What you see on the paper', 'aria-label': nameOf(finding) + ', as you see it on the paper', 'aria-describedby': id + '-error' });
  const error = el('p', { class: 'typing-error', id: id + '-error', role: 'alert' });
  const form = el('form', { class: 'typing', novalidate: true, hidden: true }, input, el('button', { type: 'submit', class: 'button main' }, 'Save'), el('button', { type: 'button', class: 'button', onclick: close }, 'Cancel'), error);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const value = input.value.trim();
    const problem = !value ? 'Type what you see on the paper first.' : [...value].length > LONGEST_TYPED ? 'This is too long: ' + [...value].length + ' characters. Type only this one value, up to ' + LONGEST_TYPED + '.' : '';
    error.textContent = problem;
    if (problem) { input.setAttribute('aria-invalid', 'true'); input.focus(); } else settle(finding, { value, how: 'typed' });
  });
  form.addEventListener('keydown', (event) => { if (event.key === 'Escape') { event.stopPropagation(); close(); } });
  return form;
}

/* ---------- why a value was accepted ---------- */

const CONFIRMED_BY = [
  [(step) => step.source === 'typed_file', () => 'your typed file'],
  [(step) => step.tool === 'check_logic', (step) => (/^[^.]*=[^.]*/.test(step.detail) ? 'the sum (' + text(step.detail).replace(/\.$/, '') + ')' : 'a check of the numbers')],
  [(step) => step.tool === 'compare' && step.source !== 'typed_file', () => 'the same detail elsewhere on the page'],
  [(step) => step.tool === 'second_reader', () => 'an ordinary text reader'],
];

/* Said only if the steps show it. Otherwise the reason of the engine is shown. */
function whyAccepted(finding) {
  const twice = finding.steps.some((step) => step.tool === 'zoom_in' && step.result === 'agrees');
  const others = CONFIRMED_BY.flatMap(([fits, words]) => { const step = finding.steps.find((one) => one.confirms === true && one.result === 'agrees' && fits(one)); return step ? [words(step)] : []; });
  if (finding.outcome !== 'accepted' || !twice || !others.length) return text(finding.reason);
  return (isSample() ? 'The two prepared readings are the same, and ' : 'Patram read it the same way twice, and ') + listed(others) + (others.length > 1 ? ' agree.' : ' agrees.');
}

/* ---------- report ---------- */

/* What the report says about the person's part. An accepted value needs nobody, so it says nothing. */
function personWords(finding, choice) {
  if (!needsPerson(finding)) return null;
  if (!choice) return 'not checked by a person yet';
  if (choice.problem) return 'a person ' + { corrected: 'corrected this to ' + choice.value + ', which Kasauti did not confirm', kept: 'corrected another value of the same problem', on_none: HOW_PROBLEM.none, on_paper: HOW_PROBLEM.paper, on_typed_file: HOW_PROBLEM.typed_file }[choice.how] + (choice.decision ? '. ' + [choice.decision.words, ...choice.decision.more].join(' ') : '');
  const correction = correctionWords(finding, choice);
  return 'checked by a person: ' + choice.value + (correction ? ' (' + correction.toLowerCase() + ')' : '');
}
const readingsReport = (finding) => [...(finding.patrams_words ? [{ read_by: whoRead({ who: 'answer' }), value: finding.patrams_words }] : []), ...readingsOf(finding).map((reading) => ({ read_by: whoRead(reading), value: reading.value }))];
