'use strict';
/* The results page. Every number comes from results.json, which tools/make_results_json.py builds from the
   real result files. If that file is missing, the page says so and shows no numbers.
   "Misread" means: not what the page says at that place. It was counted value by value after the test (evaluation/new_final/audit/). */

const TYPES = { salary_slip: 'a salary slip', agreement_or_notice: 'an agreement', bill: 'a bill', mark_sheet: 'a mark sheet', certificate: 'a certificate', letter: 'a letter' };

const $ = (id) => document.getElementById(id);
function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) if (value !== null && value !== undefined && value !== false) node.setAttribute(key === 'class' ? 'class' : key, value === true ? '' : value);
  node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}
const number = (n) => n.toLocaleString('en-US');
const percent = (share) => (share > 0 && share < 0.1 ? (share * 100).toFixed(1) : Math.round(share * 100)) + '%';
const outOf = (part) => number(part.count) + ' of ' + number(part.of);
const plural = (n, one, many) => number(n) + ' ' + (n === 1 ? one : many);
const range = (part, between = ' to ') => (part.interval95 ? percent(part.interval95[0]) + between + percent(part.interval95[1]) : null);
const share = (part) => outOf(part) + ' (' + percent(part.share) + ')';
const misread = (part) => ({ count: part.misread, of: part.of, share: part.misread / part.of, interval95: part.interval95 });

const ICONS = { problem: 'M12 3.4L12 14.4M12 20.4L12 20.5', confirmed: 'M4 12.8L9.6 18.4L20.4 6.2' };
function icon(kind) {
  const [svg, path] = ['svg', 'path'].map((tag) => document.createElementNS('http://www.w3.org/2000/svg', tag));
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('class', 'mark');
  path.setAttribute('d', ICONS[kind]);
  svg.append(path);
  return el('span', { class: 'icon ' + kind, 'aria-hidden': 'true' }, svg);
}
const words = (sentence) => el('p', null, sentence);
/* One number, large, with what it means. */
const figure = (value, name, more, className) => el('div', { class: 'figure ' + (className || '') }, el('p', { class: 'big' }, value), el('p', { class: 'name' }, name), el('p', { class: 'more' }, more));
const table = (head, rows) => el('table', null, el('thead', null, el('tr', null, head.map((one) => el('th', { scope: 'col' }, one)))), el('tbody', null, rows));
/* "25 of 2,037" with its share below, or "none of 1,052". */
const cell = (part, className) => el('td', { class: className }, part.misread ? [outOf(misread(part)) + ' ', el('span', { class: 'share' }, percent(part.misread / part.of))] : 'none of ' + number(part.of));

/* ---------- what everybody should see first ---------- */

function drawHeadline(test) {
  const { patram_alone: alone, kasauti: ours } = test.groups.all.misread;
  $('headline-test').textContent = 'Tested once, on ' + number(test.pages) + ' new pages that were not used to build it';
  $('headline').replaceChildren(el('span', null, 'Patram misread ' + outOf(misread(alone)) + ' values.'), ' ',
    el('span', { class: 'ours' }, 'Kasauti accepted ' + (ours.misread ? number(ours.misread) + ' of these ' : 'none of these ') + number(alone.misread) + '.'));
  const { sets, pages_with_a_file: helped, replies_missing: missing } = test.without_typed_file;
  $('headline-file').replaceChildren('The ' + number(helped.handwritten_sheets) + ' handwritten sheets and ' + number(helped.printed) + ' printed mark sheets were checked together with a typed results file. ',
    el('b', null, 'Without it, Kasauti accepted ' + (sets.all.misread ? number(sets.all.misread) + ' of the ' : 'none of the ') + number(alone.misread) + ' misread values.'), missing ? ' ' + number(missing) + ' close-ups were never recorded for that count.' : '');
}

/* ---------- the price ---------- */

function drawPrice(test) {
  const { accepted, misread: { patram_alone: alone, kasauti: ours } } = test.groups.all;
  const waiting = alone.of - ours.of;
  $('price-figures').replaceChildren(
    figure(percent(accepted.share), 'accepted', outOf(accepted) + ' labelled values', 'confirmed'),
    figure(percent(1 - accepted.share), 'go to a person', number(accepted.of - accepted.count) + ' of ' + number(accepted.of) + ' labelled values'),
    figure(number(ours.misread), 'misread among the accepted', (ours.misread ? '' : 'none ') + 'of ' + number(ours.of) + ' accepted values', 'confirmed'));
  $('price-bar').firstElementChild.style.width = accepted.share * 100 + '%';
  $('price-notes').replaceChildren(
    el('p', null, el('b', null, 'None in this test does not mean never.'), ' There may still be a misread accepted value on up to ' + percent(ours.pages_up_to95) + ' of pages like these. We found ' + (ours.pages_with_one || 'none') + ' on ' + number(ours.pages) + ' pages.'),
    el('p', null, el('b', null, 'The price:'), ' Patram gave ' + number(alone.of) + ' values, and Kasauti held back ' + number(waiting) + '. ' + number(waiting - (alone.misread - ours.misread)) + ' of those were read rightly, and a person still has to look at them. That is the cost of stopping the other ' + number(alone.misread - ours.misread) + '.'),
    el('p', null, el('b', null, 'The rule:'), ' accepted only when Patram reads it the same way twice, another check agrees, and no check disagrees.'));
}

/* ---------- the weak side, as open as the strong one ---------- */

function drawWeak(test) {
  const { all, known_layouts: old, new_layouts: fresh } = test.groups;
  const { wrong_totals: totals } = test;
  $('weak-figures').replaceChildren(
    figure(outOf(fresh.named), 'planted mistakes named on page layouts it has never seen', 'On layouts it was built with: ' + outOf(old.named), 'problem'),
    figure(number(totals.length) + ' of ' + number(all.wrong_totals_accepted.of), 'wrong totals accepted without noticing', (totals.length && totals.length === fresh.wrong_totals_accepted.count ? 'All on such new layouts. ' : '') + 'Patram read them rightly, but the sum on the page is wrong', 'problem'),
    figure(outOf(all.false_alarms), 'correct pages got a false “problem”', 'Nothing was wrong on these pages', 'problem'));
  $('weak-notes').replaceChildren(words('In all, it named ' + outOf(all.named) + ' planted mistakes, such as a wrong sum, an impossible date or a typing mistake. It missed the other ' + number(all.named.of - all.named.count) + ', so a page without a warning can still have a mistake.'));
}

/* ---------- side by side ---------- */

function drawMisread(test) {
  const { groups, written_by_hand: hand, misreadings } = test;
  const { patram_alone: alone } = groups.all.misread;
  const row = (name, pair, className) => el('tr', { class: className }, el('th', { scope: 'row' }, name), cell(pair.patram_alone), cell(pair.kasauti, 'ours'));
  $('misread-table').replaceChildren(table(['', 'Patram alone: misread', 'Kasauti: misread among accepted'], [
    row('All pages', groups.all.misread, 'all'), row('All pages, without the typed results files', { patram_alone: alone, kasauti: test.without_typed_file.sets.all }), row('Made-up printed pages', groups.printed.misread),
    row('Handwritten sheets', groups.handwriting.misread), row('Of these sheets, only the numbers written by hand', hand)]));
  $('misread-notes').replaceChildren(
    words('Misread means: the value is not what the page says at that place. We counted this after the test, partly by hand. ' + number(misreadings.filter((one) => one.hard_for_a_person).length) + ' of the ' + number(misreadings.length) + ' misread values are hard to read for a person too.'),
    words('“Patram alone” means that every value Patram gives is used.' + (range(alone) ? ' Its true share is probably between ' + range(alone, ' and ') + ' of the values.' : '') + ' Kasauti’s column is the part of these values that it accepted.'));
}

/* ---------- details ---------- */

function drawSets(test) {
  const { printed, handwriting } = test.groups;
  const { written_by_hand: hand } = test;
  const line = (name, value) => el('tr', null, el('th', { scope: 'row' }, name), ...[printed, handwriting].map((group) => el('td', null, value(group))));
  const tally = (part) => (part.misread ? outOf(misread(part)) : 'none of ' + number(part.of));
  const byHand = test.misreadings.filter((one) => one.written_by_hand && one.kasauti_without_typed_file === 'accept').length;
  $('sets').lastElementChild.replaceChildren(
    table(['', 'Made-up documents', 'Real handwritten digits'], [
      line('New pages', (group) => number(group.pages)), line('Values misread by Patram', (group) => tally(group.misread.patram_alone)), line('Misread among accepted', (group) => tally(group.misread.kasauti)),
      line('Labelled values accepted', (group) => share(group.accepted)), line('Planted mistakes named', (group) => outOf(group.named)), line('Correct pages with a false “problem”', (group) => outOf(group.false_alarms))]),
    words('Made-up documents: mark sheets, bills, salary slips, certificates, letters and agreements. We made them, with blur, tilt, shadow and photocopy marks. Half have planted mistakes.'),
    words('Real handwritten digits: written by real people, from the public set MNIST, placed on made-up mark sheets. These are not real exam sheets. The sheets also have printed values, such as the maximum marks.'),
    words('Patram misread ' + outOf(misread(hand.patram_alone)) + ' numbers written by hand (' + percent(hand.patram_alone.share) + ').' + (hand.not_returned ? ' It left out ' + number(hand.not_returned) + ' more.' : '') + ' Kasauti accepted ' + number(hand.kasauti.of) + ' of the ' + number(hand.numbers) + ' (' + percent(hand.kasauti.of / hand.numbers)
      + '), and ' + (hand.kasauti.misread ? number(hand.kasauti.misread) : 'none') + ' of the misread ones. The others go to a person. That is with the typed results file. Without it, Kasauti accepted ' + (byHand || 'none') + ' of these ' + number(hand.patram_alone.misread) + ' misread numbers.'));
}

function drawCounting(test) {
  const { misreadings, kinds } = test;
  const hard = misreadings.filter((one) => one.hard_for_a_person).length;
  $('how').lastElementChild.replaceChildren(
    el('p', null, 'This count was not in the plan we fixed before the test. We made it after the test, value by value, because our automatic scoring also calls some rightly read values wrong. A program settled most values. For the others we looked at the page and wrote down the reason. The folder ',
      el('code', null, 'evaluation/new_final/audit/'), ' holds every decision.'),
    words('Right is what the page says, also when the page has a spelling mistake or a wrong sum on purpose. ' + number(hard) + ' of the ' + number(misreadings.length) + ' misread values are hard to read for a person too. We still count them.'),
    words('Not counted as misread: ' + number(kinds.heading.patram_alone) + ' headings and column numbers that Patram gave as if they were values. Kasauti accepted ' + number(kinds.heading.kasauti) + ' of them, such as “Rs” for “What you earned”. They stand on the page, but they are of no use.'));

  $('every').querySelector('summary').textContent = 'All ' + number(misreadings.length) + ' misread values';
  $('every').lastElementChild.replaceChildren(table(['Page', 'Detail', 'The page says', 'Patram read', 'Kasauti'], misreadings.map((one) => el('tr', null,
    el('td', null, one.page), el('td', null, one.label + (one.written_by_hand ? ' (handwritten)' : '')), el('td', null, one.page_says), el('td', null, one.read), el('td', null, one.kasauti === 'accept' ? 'Accepted' : 'Not accepted' + (one.kasauti_without_typed_file === 'accept' ? '. Accepted without the typed file' : ''))))));
}

function drawWrong({ wrong_totals: totals }) {
  $('wrong').querySelector('summary').textContent = 'The ' + plural(totals.length, 'wrong total', 'wrong totals') + ' it accepted';
  $('wrong').lastElementChild.replaceChildren(
    el('ul', null, totals.map((one) => el('li', null, icon('problem'), el('span', null, 'On ' + (TYPES[one.type] || 'a page') + ': ' + one.mistake + ' ', el('span', { class: 'soft' }, one.page))))),
    words('Patram read these totals as they are printed, and Kasauti did not notice that the sum is wrong.'));
}

function drawReceipts(receipts) {
  $('receipts').lastElementChild.replaceChildren(
    words('Not in the new test. Practice numbers only. These ' + number(receipts.pages) + ' receipts were also used while we improved Kasauti. So this is not a test result, and new receipts may go worse.'),
    words('Kasauti accepted ' + outOf(receipts.accepted) + ' labelled values (' + percent(receipts.accepted.share) + '). ' + outOf(receipts.not_the_answer) + ' accepted values are not the answer in the public list. ' + outOf(receipts.false_alarms) + ' receipts got a false alarm.'),
    words('Photos of real receipts from Indonesia, from the public set CORD v2. Only totals, taxes and payments are judged; ' + number(receipts.not_judged) + ' more accepted values are not in the public answer list. We did not look at each value here. No mistakes were planted.'));
}

function drawSource(receipts) {
  $('made-from').textContent = 'Patram 1.5, version ' + receipts.model_revision.slice(0, 10) + '. Kasauti, version ' + receipts.engine_code.slice(0, 10) + ', finished before anybody read an answer for the new pages.';
}

/* ---------- the command ---------- */

$('copy').addEventListener('click', async () => {
  let said = 'Copied';
  try {
    await navigator.clipboard.writeText($('command').textContent);
  } catch {  // the browser does not allow it: the command is marked, so that it can be copied by hand
    getSelection().selectAllChildren($('command'));
    said = 'Marked';
  }
  $('copy').textContent = said;
  $('live').textContent = said === 'Copied' ? 'The command was copied.' : 'The command is marked. Copy it with the keyboard.';
  setTimeout(() => { $('copy').textContent = 'Copy'; }, 2000);
});

/* ---------- start ---------- */

function waiting(title, words, again) {
  $('results').hidden = true;
  $('waiting').hidden = false;
  $('waiting-title').textContent = title;
  $('waiting-text').textContent = words;
  $('waiting-again').hidden = !again;
}

async function start() {
  let data;
  try {
    const response = await fetch('results.json', { cache: 'no-cache' });
    if (response.status === 404) return waiting('The results are being recorded.', 'Patram is still reading the test pages. This page shows numbers only when the real ones are ready.');
    if (!response.ok) throw new Error('status ' + response.status);
    data = await response.json();
  } catch (error) {
    console.error(error);
    return waiting('The results could not be loaded.', 'Check your connection, and that Kasauti’s server is running.', true);
  }
  const { test, receipts } = data;
  drawHeadline(test);
  drawPrice(test);
  drawWeak(test);
  drawMisread(test);
  drawSets(test);
  drawCounting(test);
  drawWrong(test);
  drawReceipts(receipts);
  drawSource(receipts);
  $('waiting').hidden = true;
  $('results').hidden = false;
}

document.querySelector('.skip').addEventListener('click', (event) => { event.preventDefault(); $('main').focus(); });
start().catch((error) => {
  console.error(error);
  waiting('The results could not be shown.', 'The results file is not complete. No numbers are shown, so that none of them can be wrong.');
});
