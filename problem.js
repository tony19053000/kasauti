'use strict';
/* A problem in plain words: what does not fit, the values one below the other, and what a person says about it. Loaded before app.js and
   uses its helpers. Everything comes from the check that the engine gives (kasauti/tools.py, cross_checks.py, records.py). A sentence
   this file does not know is shown as it is. "Does not fit" never says which value is wrong. */

/* ---------- exact numbers ----------
   { n, s } is n / 10^s, with n as a BigInt. Money is never a floating point number. */

function parseAmount(value) {
  let plain = text(value).normalize('NFKC').replace(/[०-९]/g, (digit) => digit.charCodeAt(0) - 0x966).replace(/−/g, '-').trim();
  plain = plain.replace(/^(-?)\s*(?:₹|rs\.?|inr|rupees)\s*/i, '$1').replace(/\s*(?:\/-|\/=|only|rupees)$/i, '').trim();
  const found = /^(-?)(\d+|\d{1,3}(?:,\d{2,3})*,\d{3})(?:\.(\d+))?$/.exec(plain);
  if (!found) return null;
  const [, minus, whole, part = ''] = found;
  return { n: BigInt(whole.replaceAll(',', '') + part) * (minus ? -1n : 1n), s: part.length };
}
const atScale = ({ n, s }, scale) => n * 10n ** BigInt(scale - s);
const plus = (a, b, sign = 1n) => { const s = Math.max(a.s, b.s); return { n: atScale(a, s) + sign * atScale(b, s), s }; };
const times = (a, b) => ({ n: a.n * b.n, s: a.s + b.s });
const size = (n) => (n < 0n ? -n : n);
const compareAmounts = (a, b) => { const { n } = plus(a, b, -1n); return n > 0n ? 1 : n < 0n ? -1 : 0; };
/* To a number of decimals, half a unit up, as on a bill. */
function rounded(a, scale) {
  if (a.s <= scale) return { n: atScale(a, scale), s: scale };
  const cut = 10n ** BigInt(a.s - scale);
  return { n: (size(a.n) * 2n + cut) / (2n * cut) * (a.n < 0n ? -1n : 1n), s: scale };
}

/* Writes a calculated number as the page writes its own: with Indian commas, with western ones, or with none. */
function writeAmount(amount, page) {
  let { n, s } = amount;
  const most = Math.max(0, ...page.map((value) => (parseAmount(value) || { s: 0 }).s));
  while (s > most && n % 10n === 0n) { n /= 10n; s -= 1; }
  if (s < most) { n = atScale({ n, s }, most); s = most; }
  const digits = String(size(n)).padStart(s + 1, '0');
  const [whole, part] = [digits.slice(0, digits.length - s), s ? '.' + digits.slice(-s) : ''];
  const plain = page.map((value) => (/\d[\d,]*/.exec(text(value)) || [''])[0]);
  const none = plain.some((value) => /^\d{4,}$/.test(value)) && !plain.some((value) => value.includes(','));
  const western = plain.some((value) => /^\d{3},\d{3}|^\d{1,3}(,\d{3}){2,}$/.test(value));
  const commas = none || whole.length < 4 ? whole : western ? whole.replace(/\B(?=(\d{3})+$)/g, ',') : whole.slice(0, -3).replace(/\B(?=(\d{2})+$)/g, ',') + ',' + whole.slice(-3);
  return (n < 0n ? '-' : '') + commas + part;
}

/* A date as a number that can be compared, or null. In 06/12/2025 the day comes first, as in India. */
function dayNumber(value) {
  const plain = plainText(value).replace(/^[a-z]+day,? /, '').replace(/[.,]+(?= |$)/g, '');
  const named = /^(\d{1,2})(?:st|nd|rd|th)? ([a-z]+) (\d{4})$/.exec(plain) || (/^([a-z]+) (\d{1,2})(?:st|nd|rd|th)? (\d{4})$/.exec(plain) || []).map((part, index, all) => [part, all[2], all[1], all[3]][index]);
  const parts = named.length ? [named[1], MONTHS.indexOf(text(named[2]).slice(0, 3)) + 1, named[3]] : (/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/.exec(plain) || []).slice(1);
  if (!parts.length) return null;
  const [day, month, year] = parts.map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return month && date.getUTCDate() === day && date.getUTCMonth() === month - 1 ? date.getTime() : NaN;  // NaN: written like a date, but there is no such day
}

/* ---------- which kind of problem ---------- */

const TOTAL_WRONG = 'The total does not add up.';
const NUMBERS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'];
const strong = (value, red) => ({ value: text(value), red: Boolean(red) });

/* What a problem is about, for its first finding:
   { kind, title, sentence, rows, made, note, noun, check }
   sentence: pieces, text or { value, red }. rows: { label, value, finding, proof, red, sign, fixed }: fixed ones are not from the page.
   made: rows that were calculated, as [label, value, look]. check(values): what comes out with other values: { ok, words }, or null if
   this cannot be calculated here. */
function problemOf(lead) {
  const members = [lead, ...relatedTo(lead)];
  const against = [...new Set(members.flatMap(({ steps }) => steps.filter(({ result }) => result === 'disagrees').map(({ detail }) => text(detail))))];
  const main = against.find((detail) => text(lead.reason).startsWith(detail)) || '';
  const { conflict } = lead;
  const used = new Set();
  /* The finding on the page that gives this value, and its proof. */
  const row = (label, value, more = {}) => {
    const fits = (one) => !used.has(one) && text(one.answer) === text(value) && (!label || text(one.label) === text(label));
    const finding = members.find(fits) || members.find((one) => !used.has(one) && text(one.answer) === text(value)) || null;
    if (finding && members.length > 1) used.add(finding);
    const says = (proof) => text(proof.text).includes(text(value));
    const proof = finding ? finding.proof.find(says) || finding.proof[0] || null : null;
    return { label: text(label || (finding && finding.label)) || 'Amount', value: text(value), finding, proof, ...more };
  };
  /* Both sides of a conflict. One finding can be about two places, and then each side has its own proof. */
  const sides = () => {
    const places = proofOfSides(lead);
    return [[conflict.left_label, conflict.left], [conflict.right_label, conflict.right]].map(([label, value], index) => {
      if (isTypedFile(label)) return { label: TYPED_FILE, value: text(value), finding: null, proof: null, red: true, fixed: true };
      const one = row(label, value, { red: true });
      return one.finding && members.length > 1 ? one : { ...one, finding: lead, proof: places[index] };
    });
  };
  const known = (kind, title, sentence, rows, more = {}) => ({ kind, title, sentence, rows, made: [], note: rows.some(({ proof }) => proof) ? 'Press a value to see it on the page.' : '', noun: 'a number', check: () => null,
    also: against.filter((detail) => detail !== main && !/^(Letter by letter|A close-up|The prepared close-up|An outside reader)/.test(detail)), ...more });
  const still = (words) => ({ ok: false, words: 'It still does not fit: ' + words });
  const fits = { ok: true, words: 'With your correction it fits.' };
  let found;

  if ((found = /^(.+) = (-?[\d.]+), but the total says (.+)\.$/.exec(main))) {
    const pieces = (' ' + found[1].replace(/^-(?=\S)/, '- ')).replace(/^ (?!- )/, ' + ').split(/ ([+-]) /).slice(1);
    const parts = Array.from({ length: pieces.length / 2 }, (_, index) => row('', pieces[index * 2 + 1], { minus: pieces[index * 2] === '-' }));
    const total = row(conflict ? conflict.right_label : '', found[3], { red: true });
    const rows = [...parts, total];
    const [ending] = /, [^,]+$/.exec(parts[0].label) || [''];  // "Question 1, Marks" and "Question 2, Marks"
    if (ending && parts.every(({ label }) => label.endsWith(ending))) for (const one of rows) if (one.label.endsWith(ending)) one.label = one.label.slice(0, -ending.length);
    const page = rows.map(({ value }) => value);
    const add = (values) => values.slice(0, -1).reduce((sum, value, index) => plus(sum, value, parts[index].minus ? -1n : 1n), { n: 0n, s: 0 });
    const numbers = page.map(parseAmount);
    if (parts.length > 1 && numbers.every(Boolean) && compareAmounts(add(numbers), parseAmount(found[2]) || { n: 0n, s: 0 }) === 0) {
      const sum = add(numbers);
      const made = writeAmount(sum, page);
      const many = (NUMBERS[parts.length] || String(parts.length)) + ' ';
      const about = parts.some(({ label }) => /mark|question|section/i.test(label)) || /mark/i.test(total.label + ending) ? 'marks' : parts.every(({ value }) => /^\d{1,3}$/.test(value)) ? 'numbers' : 'amounts';
      const gap = plus(sum, numbers.at(-1), -1n);
      return known('sum', TOTAL_WRONG, ['The ' + many + about + ' make ', strong(made), ', but the page says ', strong(found[3], true), '.'], rows, {
        made: [['Added up', made, 'line']], after: [['Difference', writeAmount({ n: size(gap.n), s: gap.s }, page), 'small']],
        note: 'One of the ' + about + ' may be wrong too. Press any of them to see it on the page.', about, right: 'If the ' + about + ' are right, the total should be ' + made + '.',
        check: (values) => {
          const now = values.map(parseAmount);
          const [total_, sum_] = [now.at(-1), add(now)];
          return compareAmounts(sum_, total_) === 0 ? { ok: true, words: 'With your correction it adds up.', made: writeAmount(sum_, values) } : { ok: false, made: writeAmount(sum_, values), words: 'It still does not add up: the ' + about + ' make ' + writeAmount(sum_, values) + ', but the total says ' + values.at(-1) + '.' };
        } });
    }
  }
  if (conflict && (found = /^The figures say (.+), but the words say (.+), which is ([\d.]+)\.$/.exec(main))) {
    const rows = sides();
    const said = parseAmount(found[3]);
    const page = [rows[0].value];
    if (said && parseAmount(rows[0].value)) {
      const means = writeAmount(said, page);
      const gap = plus(said, parseAmount(rows[0].value), -1n);
      return known('words', 'The figures and the words are different.', ['The figures say ', strong(rows[0].value, true), ', but the words mean ', strong(means, true), '.'], rows, {
        after: [['The words mean', means], ['Difference', writeAmount({ n: size(gap.n), s: gap.s }, page), 'small']], right: 'Ask which of the two amounts is meant.',
        free: [1], check: ([figures, words]) => (words !== rows[1].value ? null : compareAmounts(parseAmount(figures), said) === 0 ? fits : still('the figures say ' + figures + ', but the words mean ' + means + '.')) });
    }
  }
  if (conflict && main === `${conflict.left_label} (${conflict.left}) comes after ${conflict.right_label} (${conflict.right}).`) {
    return known('order', 'The dates do not fit.', ['“' + text(conflict.left_label) + '” is ', strong(conflict.left, true), ', but “' + text(conflict.right_label) + '” is ', strong(conflict.right, true), '. That is earlier.'], sides(), {
      noun: 'a date', dates: true, check: ([first, second]) => (dayNumber(first) <= dayNumber(second) ? fits : still(first + ' comes after ' + second + '.')) });
  }
  if (conflict && (found = /^The dates give an age of (.+) at graduation, which is not believable\.$/.exec(main))) {
    return known('age', 'The dates do not fit.', ['With these dates, somebody finished at the age of ', strong(found[1], true), '. That is not believable.'], sides(), { noun: 'a date', dates: true, after: [['Age at graduation', found[1]]] });
  }
  if (conflict && main === 'The graduation date is before the date of birth.') {
    return known('age', 'The dates do not fit.', ['The graduation date is before the date of birth.'], sides(), { noun: 'a date', dates: true, check: ([born, done]) => (dayNumber(born) < dayNumber(done) ? null : still(done + ' is not after ' + born + '.')) });
  }
  if ((found = /^(.+) is not a real date\.$/.exec(main))) {
    return known('date', 'This date does not exist.', ['The page says ', strong(found[1], true), ', but there is no such day.'], [row(lead.label, found[1], { red: true, finding: lead, proof: lead.proof[0] || null })], {
      noun: 'a date', check: ([value]) => (Number.isFinite(dayNumber(value)) ? { ok: true, words: 'With your correction it is a real date.' } : dayNumber(value) === null ? null : still('there is no ' + value + '.')) });
  }
  if (conflict && (found = /^(.+) is above the maximum of (.+)\.$/.exec(main))) {
    const [value, most] = sides();
    return known('max', 'A number is above its maximum.', ['“' + text(conflict.left_label) + '” is ', strong(value.value, true), ', but the maximum is ', strong(most.value), '.'], [value, { ...most, red: false }], {
      check: (values) => { const [a, b] = values.map(parseAmount); return compareAmounts(a, b) <= 0 ? fits : still(values[0] + ' is above ' + values[1] + '.'); } });
  }
  if ((found = /^(.+) is below zero\.$/.exec(main))) return known('max', 'A number is below zero.', ['The page says ', strong(found[1], true), '.'], conflict ? sides().map((one, index) => ({ ...one, red: !index })) : [row(lead.label, found[1], { red: true })]);
  if (conflict && (found = /^(.+) x (.+) = ([\d.]+), but the amount says (.+)\.$/.exec(main))) {
    const rows = [row('', found[1]), row('', found[2]), row(conflict.right_label, found[4], { red: true })];
    const page = rows.map(({ value }) => value);
    const numbers = page.map(parseAmount);
    if (numbers.every(Boolean)) {
      const product = (now) => rounded(times(now[0], now[1]), Math.max(now[2].s, Math.min(2, now[0].s + now[1].s)));
      const written = (now, values) => writeAmount(product(now), values);
      const gap = plus(product(numbers), numbers[2], -1n);
      return known('product', 'Quantity times rate does not give the amount.', [strong(rows[0].value), ' x ', strong(rows[1].value), ' makes ', strong(written(numbers, page)), ', but the page says ', strong(rows[2].value, true), '.'], rows, {
        made: [['Multiplied', written(numbers, page), 'line']], after: [['Difference', writeAmount({ n: size(gap.n), s: gap.s }, page), 'small']], note: 'The quantity or the rate may be wrong too. Press a value to see it on the page.',
        right: 'If the quantity and the rate are right, the amount should be ' + written(numbers, page) + '.',
        check: (values) => { const now = values.map(parseAmount); return compareAmounts(rounded(times(now[0], now[1]), now[2].s), now[2]) === 0 ? { ...fits, made: written(now, values) } : { ...still(values[0] + ' x ' + values[1] + ' makes ' + written(now, values) + ', but the amount says ' + values[2] + '.'), made: written(now, values) }; } });
    }
  }
  if (conflict && (found = /^([\d.]+)% of (.+) is ([\d.]+), but (.+) says (.+)\.$/.exec(main))) {
    const rows = [row('', found[2]), row(conflict.right_label, found[5], { red: true })];
    const [page, rate] = [rows.map(({ value }) => value), parseAmount(found[1])];
    if (page.every(parseAmount)) {
      const tax = (base) => { const { n, s } = times(base, rate); return rounded({ n, s: s + 2 }, 2); };
      const should = writeAmount(tax(parseAmount(page[0])), page);
      return known('tax', 'The tax does not fit.', [found[1] + '% of ', strong(page[0]), ' is ', strong(should), ', but the page says ', strong(page[1], true), '.'], rows, { made: [[found[1] + '% of it', should, 'line']], right: 'If the taxable amount is right, the tax should be ' + should + '.',
        note: 'The taxable amount may be wrong too. Press a value to see it on the page.',
        check: (values) => { const [base, now] = values.map(parseAmount); return size(atScale(plus(tax(base), now, -1n), 2)) <= (now.s ? 10n : 100n) ? { ...fits, made: writeAmount(tax(base), values) } : { ...still(found[1] + '% of ' + values[0] + ' is ' + writeAmount(tax(base), values) + ', but the page says ' + values[1] + '.'), made: writeAmount(tax(base), values) }; } });
    }
  }
  if (conflict && /^.+ is .+, but .+ is .+\. These two must be equal\./.test(main)) {
    return known('tax', 'The tax does not fit.', [text(conflict.left_label) + ' is ', strong(conflict.left, true), ', but ' + text(conflict.right_label) + ' is ', strong(conflict.right, true), '. These two must be equal.'], sides(), {
      check: (values) => (compareAmounts(...values.map(parseAmount)) === 0 ? fits : still(values[0] + ' and ' + values[1] + ' are not equal.')) });
  }
  if (conflict && (found = /^(.+) is a ([A-Z][a-z]+day), not a ([A-Z][a-z]+day)\.$/.exec(main))) {
    const rows = members.map((one) => ({ label: text(one.label), value: text(one.answer), finding: one, proof: one.proof[0] || null, red: true }));
    return known('weekday', 'The weekday does not fit the date.', [strong(found[1], true), ' is a ' + found[2] + ', but the page says ', strong(found[3], true), '.'], rows, { noun: 'a date', dates: true, free: rows.map((_, index) => index) });
  }
  if (conflict && isTypedFile(conflict.right_label)) {
    const equal = (value) => sameWords(value, conflict.right) || (parseAmount(value) && parseAmount(conflict.right) && compareAmounts(parseAmount(value), parseAmount(conflict.right)) === 0);
    const [paper, typed] = sides();
    return known('typed', 'The paper and the typed file are different.', ['The paper says ', strong(conflict.left, true), ', but the typed file says ', strong(text(conflict.right) || 'nothing', true), '.'], [{ ...paper, label: text(lead.label) + ' on the paper', finding: lead, proof: paper.proof || lead.proof[0] || null }, typed], {
      noun: parseAmount(conflict.left) ? 'a number' : 'it', free: [0], check: ([value]) => (equal(value) ? fits : still('the typed file says ' + (text(conflict.right) || 'nothing') + '.')) });
  }
  if ((found = /^Roll number (.+) (is not in the typed file|appears (\d+) times in the typed file)\.$/.exec(main))) {
    return known('typed', found[3] ? 'The roll number is in the typed file more than once.' : 'The roll number is not in the typed file.', ['Patram read ', strong(found[1], true), '.' + (found[3] ? ' The typed file has it ' + found[3] + ' times.' : ' The typed file has no such number.')],
      [{ label: text(lead.label) + ', as Patram read it', value: text(lead.answer), finding: lead, proof: lead.proof[0] || null, red: true }, { label: TYPED_FILE, value: found[3] ? found[3] + ' times' : 'Not in it', finding: null, proof: null, red: true, fixed: true }], { free: [0] });
  }
  if (conflict && (found = [' do not match.', ' are similar but not the same.'].find((end) => main === `${conflict.left_label} (${conflict.left}) and ${conflict.right_label} (${conflict.right})${end}`))) {
    const [a, b] = [conflict.left, conflict.right];
    const [dates, amounts] = [Number.isFinite(dayNumber(a)) && Number.isFinite(dayNumber(b)), parseAmount(a) && parseAmount(b)];
    return known('same', found.includes('similar') ? 'A name is written in two ways.' : dates ? 'Two dates do not match.' : amounts ? 'Two amounts do not match.' : 'Two details do not match.', ['“' + text(conflict.left_label) + '” says ', strong(a, true), ', but “' + text(conflict.right_label) + '” says ', strong(b, true), '.'], sides(), {
      noun: dates ? 'a date' : amounts ? 'a number' : 'it', free: dates || amounts ? [] : [0, 1], dates, check: ([one, two]) => (oneForm(one) === oneForm(two) ? fits : still(one + ' and ' + two + ' are not the same.')) });
  }
  // Not known here: the words of the engine, and the values of the problem as they are.
  return known('other', '', [whyShort(lead)], members.map((one) => ({ label: text(one.label), value: text(one.answer), finding: one, proof: one.proof[0] || null, red: true })), { noun: 'it', free: members.map((_, index) => index), also: [] });
}
const titleOf = (problem) => problem.title || spokenPieces(problem.sentence);
const spokenPieces = (pieces) => pieces.map((piece) => (typeof piece === 'string' ? piece : piece.value)).join('');

/* What the ring round a value says: the values that do not fit together are red. The parts of a sum only belong to it. */
function ringLook(finding) {
  if (tabOf(finding) !== 'problem') return tabOf(finding);
  const lead = rowOf(finding);
  if (correctedNow(lead)) return problemOf(lead).rows.some((row) => row.finding === finding && row.red) ? 'yours' : 'part';
  return problemOf(lead).rows.some((row) => row.finding === finding && row.red) ? 'problem' : 'part';
}

/* ---------- the values, one below the other ---------- */

const decisionOf = (lead) => (pageOf(lead).choices[lead.key] || {}).decision || null;

/* With the correction of a person the values fit, so nothing is marked in red any more. */
const correctedNow = (lead) => (decisionOf(lead) || {}).recalculated === 'fits';

function drawProblem(lead) {
  const problem = problemOf(lead);
  const decision = decisionOf(lead);
  const editing = state.correcting && state.correcting.key === lead.key ? state.correcting : null;
  const { rows, made, after = [], sentence, also, note } = problem;
  const names = rows.length === 2 && rows.every(({ red, value }) => red && !parseAmount(value) && !Number.isFinite(dayNumber(value) ?? NaN)) ? rows.map(({ value }) => value) : null;
  const line = ([label, value, look = '']) => el('div', { class: 'sum-row made ' + look }, el('span', null, label), el('b', null, value));
  const drawn_ = rows.map((row, index) => {
    const { finding, proof, fixed, minus } = row;
    const calm = row.red && correctedNow(lead);
    const red = row.red && !calm;
    const label = [red ? el('i', { 'aria-hidden': 'true' }, '!') : null, el('span', null, (minus ? 'Less ' : '') + row.label + (row.red && ['sum', 'product', 'tax'].includes(problem.kind) && made.length ? ' on the page' : ''))].filter(Boolean);
    const corrected = decision && decision.values && decision.values[index] !== row.value ? decision.values[index] : null;
    const value = corrected ? [el('s', null, row.value), ' ', el('span', { class: 'by-you' }, corrected)] : names ? differing(row.value, names[1 - index]) : [row.value];
    const long = isLong(row.value) || row.value.length > 26 ? ' long' : '';
    const look = 'sum-row' + (red ? ' red' : '') + long;
    if (editing && !fixed) {
      const id = lead.key + '-value-' + index;
      return el('div', { class: look + ' edit' }, el('label', { for: id }, ...label), el('input', { type: 'text', id, value: editing.values[index], autocomplete: 'off', 'aria-describedby': lead.key + '-error', oninput: (event) => { editing.values[index] = event.target.value; event.target.removeAttribute('aria-invalid'); },
        onfocus: () => { if (finding && state.selected !== finding.key) { state.selected = finding.key; drawRings(); showPlace(); } } }));
    }
    if (!finding || fixed) return el('div', { class: look }, el('span', { class: 'sum-label' }, ...label), el('b', null, ...value));
    const picked = state.picked && state.picked.key === lead.key && state.picked.row === index;
    const [box] = proof ? boxesOf({ proof: [proof] }) : [];
    const picture = picked && box && cutting(box);
    return el('div', { class: 'sum-item' },
      el('button', { type: 'button', class: look, 'aria-pressed': String(Boolean(picked)), onclick: () => pickRow(lead, index) }, el('span', { class: 'sum-label' }, ...label), el('b', null, ...value)),
      picture ? sized(el('span', { class: 'sum-piece' }, picture), picture) : picked ? el('span', { class: 'sum-piece soft' }, 'The place on the page is not known.', ...(proof && !sameWords(proof.text, row.value) ? [' It was read from ', el('q', null, short(sentenceWith(proof, row.value))), '.'] : [])) : null);
  });
  const total = made.length ? drawn_.pop() : null;
  // After a correction, what was calculated is calculated from the corrected values.
  const now = decision && decision.values ? made.map(([label, value, look]) => [label, decision.made || value, look]) : made;
  const last = decision && decision.values ? after.filter(([, , look]) => look !== 'small') : after;
  const spelled = spelledOf(lead);  // Patram had repaired a misspelt name at first
  return [
    el('p', { class: 'problem-sentence' }, ...sentence.map((piece) => (typeof piece === 'string' ? piece : el('b', { class: (piece.red ? 'red' : '') + (piece.value.length > 24 ? ' long' : '') }, piece.value)))),
    spelled && conflictHas(lead, spelled.first) ? el('p', { class: 'problem-also' }, (isSample() ? 'The first reading gave' : 'Patram first read') + ' both as ' + spelled.first + '. Letter by letter, they differ.') : null,
    ...also.map((words) => el('p', { class: 'problem-also' }, 'Also: ' + words)),
    el('div', { class: 'sums', role: 'group', 'aria-label': 'The values of this problem' }, ...drawn_, ...now.map(line), total, ...last.map(line)),
    note && !editing && !decision ? el('p', { class: 'soft problem-note' }, note) : null,
    decideProblem(lead, problem, decision, editing),
  ].filter(Boolean);
}

const conflictHas = ({ conflict }, value) => Boolean(conflict) && [conflict.left, conflict.right].map(text).includes(value);

/* The sentence of a proof in which the value stands. */
const sentenceWith = (proof, value) => text(proof.text).split(/(?<=[.!?])\s+/).find((part) => part.includes(text(value))) || text(proof.text);

function pickRow(lead, index) {
  const { finding } = problemOf(lead).rows[index];
  const same = state.picked && state.picked.key === lead.key && state.picked.row === index;
  state.picked = same ? null : { key: lead.key, row: index };
  select(finding.key);
  const button = $(lead.key).querySelectorAll('.sum-row')[$(lead.key).querySelectorAll('.sum-row.made.line').length && index === problemOf(lead).rows.length - 1 ? index + 1 : index];
  if (button) button.focus({ preventScroll: true });
}

/* ---------- where is the mistake? ---------- */

const HOW_PROBLEM = { none: 'says that nothing is wrong here', paper: 'says that the mistake is on the paper', typed_file: 'says that the mistake is in the typed file', patram: 'says that Patram misread it, and corrected it' };

function decideProblem(lead, problem, decision, editing) {
  const block = el('section', { class: 'check' + (decision ? ' done' : ''), 'aria-label': 'Where is the mistake?' });
  if (decision) {
    block.append(el('div', { class: 'decided' }, el('p', { class: 'yours' }, icon('yours'), decision.words), ...decision.more.map((words) => el('p', null, words)), el('p', { class: 'soft' }, decision.where === 'patram' ? 'Corrected by you. It is your word, and Kasauti did not confirm it.' : decision.where === 'none' ? 'Your decision. Kasauti still sees a difference.' : 'Your decision. Kasauti changes no file.')),
      el('button', { type: 'button', class: 'link undo', 'aria-label': 'Undo: ' + titleOf(problem), onclick: () => settleProblem(lead, null) }, 'Undo'));
    return block;
  }
  if (editing) {
    const error = el('p', { class: 'typing-error', id: lead.key + '-error', role: 'alert' });
    block.append(el('p', { class: 'asks' }, 'Type what the paper really says.'), el('div', { class: 'choices' },
      el('button', { type: 'button', class: 'button main', onclick: () => checkAgain(lead, problem, editing, error) }, 'Check again'),
      el('button', { type: 'button', class: 'button', onclick: () => { state.correcting = null; select(lead.key); $(lead.key).querySelector('section.check button').focus({ preventScroll: true }); } }, 'Cancel')), error);
    block.addEventListener('keydown', (event) => { if (event.key === 'Escape') event.stopPropagation(); });
    return block;
  }
  const button = (words, onclick, look = 'button main') => el('button', { type: 'button', class: look, onclick }, words);
  const { suggestion } = lead;
  const paper = { where: 'paper', words: 'The mistake is on the paper. Ask for a corrected one.', more: problem.right ? [problem.right] : [] };
  const file = { where: 'typed_file', words: 'The mistake is in the typed file.', more: [suggestion && isTypedFile(suggestion.target) && /^Change .+ in your typed file\.$/.test(text(lead.action)) ? text(lead.action) : 'Correct it there.'] };
  block.append(el('p', { class: 'asks' }, 'Where is the mistake?'), el('div', { class: 'choices' },
    problem.kind === 'typed' ? button('In the typed file', () => settleProblem(lead, file)) : null, button('On the paper', () => settleProblem(lead, paper), problem.kind === 'typed' ? 'button' : 'button main'),
    button(isSample() ? 'The reading is wrong' : 'Patram misread ' + problem.noun, () => {
      state.correcting = { key: lead.key, values: problem.rows.map(({ value }) => value) };
      state.picked = null;
      select(lead.key);
      const input = $(lead.key).querySelector('.sum-row.red input') || $(lead.key).querySelector('.sum-row input');
      input.focus({ preventScroll: true });
      input.select();
    }, 'button'),
    button('Nothing is wrong', () => settleProblem(lead, { where: 'none', words: 'You say nothing is wrong here.', more: [] }), 'link nothing')));
  return block;
}

/* Calculates again with what the person typed. It is exact, and nothing is sent. */
function checkAgain(lead, problem, editing, error) {
  const values = editing.values.map((value) => value.trim());
  const inputs = [...$(lead.key).querySelectorAll('.sum-row input')];
  const refuse = (index, words) => { error.textContent = words; const input = $(lead.key + '-value-' + index); if (input) { input.setAttribute('aria-invalid', 'true'); input.focus(); } };
  const { rows, dates, free = [], kind } = problem;
  for (const [index, row] of rows.entries()) {
    if (row.fixed || values[index] === row.value) continue;
    if (!values[index]) return refuse(index, 'Type what you see on the paper first.');
    if ([...values[index]].length > LONGEST_TYPED) return refuse(index, 'This is too long. Type only this one value.');
    if (free.includes(index)) continue;
    if (dates || kind === 'date' ? dayNumber(values[index]) === null : !parseAmount(values[index])) return refuse(index, dates || kind === 'date' ? 'Type a date, such as 6 December 2025.' : 'Type a number, such as 5,60,000.');
  }
  if (values.every((value, index) => value === rows[index].value)) { error.textContent = 'Change the value that was misread first.'; inputs[0].focus(); return undefined; }
  const result = problem.check(values);
  return settleProblem(lead, { where: 'patram', values, words: result ? result.words : 'Your correction is kept.', made: result && result.made, recalculated: result ? (result.ok ? 'fits' : 'does not fit') : 'not calculated', more: [] });
}

/* Notes a decision about the whole problem at every value of it, or undoes it. The result of the engine stays as it is. */
function settleProblem(lead, decision) {
  const page = pageOf(lead);
  const { rows } = problemOf(lead);
  for (const finding of [lead, ...relatedTo(lead)]) {
    delete page.choices[finding.key];
    if (!decision) continue;
    const at = rows.findIndex((row, index) => row.finding === finding && decision.values && decision.values[index] !== row.value);
    const corrected = at >= 0 ? decision.values[at] : null;
    page.choices[finding.key] = { value: corrected || text(finding.answer), how: decision.where === 'patram' ? (corrected ? 'corrected' : 'kept') : 'on_' + decision.where, problem: lead.key, ...(finding === lead ? { decision } : {}) };
  }
  state.correcting = null;
  state.picked = null;
  announce(decision ? [decision.words, ...decision.more].join(' ') : 'Your decision was undone.');
  if (page === here()) drawMarks();
  select(lead.key);
  const block = $(lead.key).querySelector('section.check');
  block.classList.add('fresh');
  block.querySelector('button').focus({ preventScroll: true });
}

/* ---------- report ---------- */

/* Every problem of a page in plain words, with what a person said about it. */
function problemsReport(findings, choices) {
  return findings.filter((finding) => finding.outcome === 'problem' && !finding.lead && !finding.misread).map((lead) => {
    const { title, sentence, rows } = withFindings(findings, () => problemOf(lead));
    const { decision } = choices[lead.key] || {};
    return { problem: title || spokenPieces(sentence), explanation: spokenPieces(sentence), values: rows.map(({ label, value }) => ({ label, value })),
      decision: decision ? { said_by: 'a person, not confirmed by Kasauti', where_is_the_mistake: { none: 'nowhere, nothing is wrong', paper: 'on the paper', typed_file: 'in the typed file', patram: 'Patram misread it' }[decision.where], result: [decision.words, ...decision.more].join(' '),
        ...(decision.values ? { corrected_values: rows.flatMap(({ label, value }, index) => (decision.values[index] !== value ? [{ label, read: value, corrected: decision.values[index] }] : [])), recalculated: decision.recalculated } : {}) } : null };
  });
}
/* The findings of another page than the one on the screen. */
function withFindings(findings, work) {
  const before = state.findings;
  state.findings = findings;
  try { return work(); } finally { state.findings = before; }
}
