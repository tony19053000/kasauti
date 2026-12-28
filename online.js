/* Only in the online demo: there is no server and no Patram behind it. Every request of the page is answered from a file with the answer
   that the real app gave to the very same request (tools/make_online_demo.py). Anything else is refused, never guessed. */
(() => {
  const real = window.fetch.bind(window);
  const NO_PATRAM = 'This online demo has no Patram behind it, only its saved answers for the samples. To check your own document, run Kasauti with Patram: see github.com/tony19053000/kasauti.';
  const hex = async (bytes) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map((b) => b.toString(16).padStart(2, '0')).join('');
  const plain = (question) => question.toLowerCase().replace(/[?.!।]+$/, '').replace(/\s+/g, ' ').trim();
  const reply = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

  async function saved(path, form, question) {
    const parts = [];
    for (const [name, value] of form) {
      if (name === 'question') continue;
      parts.push(name + '=' + (typeof value === 'string' ? value : await hex(await value.arrayBuffer())));
    }
    if (question !== null) parts.push('question=' + question);
    const key = (await hex(new TextEncoder().encode([path, ...parts.sort()].join('\n')))).slice(0, 24);
    const response = await real('answers/' + key + '.json');
    return response.ok ? response.json() : null;
  }

  window.fetch = async (path, options = {}) => {
    if (typeof path !== 'string' || !path.startsWith('/api/')) return real(path, options);
    if (options.method !== 'POST') return real('answers' + path.slice(4) + '.json', options);
    const asked = options.body.get('question');
    const found = await saved(path, options.body, asked ? plain(asked) : null) || (asked ? await saved(path, options.body, '*') : null);
    if (options.signal && options.signal.aborted) throw new DOMException('Stopped', 'AbortError');
    if (!found) return reply(422, { error: { code: 'online_demo', message: NO_PATRAM } });
    if (asked && found.body.question) found.body.question = asked;
    return reply(found.status, found.body);
  };
})();
