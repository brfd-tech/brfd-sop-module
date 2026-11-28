/* Read the SOG section pages from the department extranet and split them into individual SOGs.

   READ ONLY. It sends only GET requests and works on copies of the pages in memory. It never writes to the site.
   Run it in a browser tab where you are already signed in to the extranet (it uses that session; it never
   needs or asks for a password). See README.md in this folder.

   window.pullSogPages(known)  ->  { sogs: [...], missing: [...], groupHeadings: [...] }
     known: the list of SOG numbers to pull, such as ["1.1", "2.1.1", "2.1.2", ...]. The list is the
            department's own decision of what counts as one SOG (heading levels on the site are not
            consistent), so it comes from the SOGs already in the SOG module ("Formerly" numbers).
*/
window.SOG_PAGES = {
  1: 'section-1-administration',
  2: 'section-2-personnel-procedures',
  3: 'section-3-division-procedures',
  4: 'section-4-emergency-response-procedures',
  5: 'section-5-vehicles-and-equipment-procedures',
  6: 'section-6-property-insurance-association-of-louisiana-pial-requirements-reserved',
};
window.SOG_PHONE = /\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b/;

window.pullSogPages = async (known, opts = {}) => {
  const base = opts.base || 'https://batonrougefiredepartment.com/docs/rules-sog/';
  const knownSet = new Set(known);
  const clean = (s) => s.replace(/\s*#\s*$/, '').replace(/\s+/g, ' ').trim();
  const numTok = (s) => { const m = clean(s).match(/^(\d+(?:\.\d+)*)\.?:?(\s|$)/); return m ? m[1] : null; };
  const isHead = (e) => /^H[1-6]$/.test(e.tagName);
  const sogs = [], missing = [], groupHeadings = [];

  for (const sec of Object.keys(window.SOG_PAGES)) {
    const res = await fetch(base + window.SOG_PAGES[sec] + '/', { credentials: 'same-origin' });   // GET only
    if (!res.ok) throw new Error('Section ' + sec + ' page returned ' + res.status);
    const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
    const root = doc.querySelector('#betterdocs-single-content');
    if (!root) throw new Error('Section ' + sec + ': content area not found (is the browser signed in?)');
    const kids = [...root.children];
    const tok = kids.map((k) => (isHead(k) ? numTok(k.textContent) : null));
    const first = {};
    tok.forEach((t, i) => { if (t && !(t in first)) first[t] = i; });

    // 1. where each known SOG starts and ends
    const mine = known.filter((n) => n.split('.')[0] === sec).filter((n) => {
      if (n in first) return true;
      missing.push(n); return false;
    });
    const ranges = mine.map((n) => {
      const start = first[n];
      let end = start + 1;
      for (; end < kids.length; end++) {
        const t = tok[end];
        if (!t || t === n) continue;
        const depth = t.split('.').length;
        if (knownSet.has(t) || (depth >= 2 && depth <= 3 && t.startsWith(sec + '.') && !t.startsWith(n + '.'))) break;
      }
      return { n, start, end };
    }).sort((a, b) => a.start - b.start);

    // 2. text between SOGs (group headings and their introductions) goes to the SOG that follows,
    //    which is how the SOGs were first imported. The group heading itself is not copied.
    let prevEnd = 0;
    for (const r of ranges) {
      r.intro = [];
      for (let k = prevEnd; k < r.start; k++) {
        if (isHead(kids[k]) && tok[k]) { groupHeadings.push(clean(kids[k].textContent).slice(0, 60)); continue; }   // numbered group heading: not copied
        r.intro.push(kids[k]);                                                                                      // everything else is kept
      }
      prevEnd = r.end;
    }

    // 3. build each SOG
    for (const r of ranges) {
      const wrap = doc.createElement('div');
      r.intro.forEach((b) => wrap.appendChild(b.cloneNode(true)));
      for (let k = r.start + 1; k < r.end; k++) wrap.appendChild(kids[k].cloneNode(true));
      wrap.querySelectorAll('a').forEach((a) => {                       // the "#" anchor links next to headings
        if ((a.getAttribute('href') || '').startsWith('#') && !a.textContent.replace('#', '').trim()) a.remove();
      });
      wrap.querySelectorAll('figure').forEach((f) => {                   // WordPress wraps tables AND pictures in <figure>
        const table = f.querySelector('table');
        if (table) f.replaceWith(table); else if (!f.querySelector('img,iframe,video,audio,object,embed')) f.remove();
      });
      const placeholder = (text) => { const p = doc.createElement('p'); p.textContent = text; return p; };
      let images = 0, embeds = 0;
      wrap.querySelectorAll('img').forEach((img) => {
        images++;
        const host = img.closest('figure') || img;
        host.replaceWith(placeholder('[Image omitted: see original page]'));
      });
      wrap.querySelectorAll('iframe,video,audio,object,embed').forEach((e) => { if (!wrap.contains(e)) return; embeds++; (e.closest('figure') || e).replaceWith(placeholder('[Embedded content omitted: see original page]')); });
      wrap.querySelectorAll('script,style').forEach((e) => e.remove());
      const heading = clean(kids[r.start].textContent);
      const text = wrap.textContent;
      sogs.push({
        number: r.n,
        title: heading.replace(/^\d+(?:\.\d+)*\.?:?\s*/, '').replace(/[:\s]+$/, ''),
        heading, level: Number(kids[r.start].tagName[1]), section: Number(sec), html: wrap.innerHTML, chars: text.length,
        images, embeds, phoneNumbers: (text.match(new RegExp(window.SOG_PHONE.source, 'g')) || []).length,
      });
    }
  }
  return { sogs, missing, groupHeadings };
};

/* One download of everything (needs the person's OK in the browser): window.downloadSogPull(result) */
window.downloadSogPull = (result, name = 'sog_pull.json') => {
  const blob = new Blob([JSON.stringify({ pulledAt: new Date().toISOString(), source: location.origin, ...result })],
                        { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
};
