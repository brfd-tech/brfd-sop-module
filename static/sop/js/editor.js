/*
 * Small rich text editor for SOG drafting. No outside libraries.
 * Any <textarea class="rich"> becomes an editor. The textarea stays in the form and holds the HTML.
 * The server sanitizes again on save, so this file is a convenience and not a security boundary.
 */
(function () {
  var ALLOWED = {P:1,BR:1,H1:1,H2:1,H3:1,H4:1,H5:1,H6:1,UL:1,OL:1,LI:1,STRONG:1,EM:1,U:1,TABLE:1,THEAD:1,TBODY:1,TR:1,TH:1,TD:1,A:1,DEL:1,INS:1,MARK:1,SUP:1,SUB:1,BLOCKQUOTE:1};
  var RENAME = {B:'STRONG', I:'EM', DIV:'P'};
  var DROP = {SCRIPT:1, STYLE:1, META:1, LINK:1, IFRAME:1, OBJECT:1, EMBED:1, IMG:1, SVG:1, FORM:1, INPUT:1, BUTTON:1};

  function cleanNode(node, doc) {
    var out = doc.createDocumentFragment();
    Array.prototype.forEach.call(node.childNodes, function (n) {
      if (n.nodeType === 3) { out.appendChild(doc.createTextNode(n.nodeValue)); return; }
      if (n.nodeType !== 1) return;
      var tag = n.tagName.toUpperCase();
      if (DROP[tag]) return;
      var target = RENAME[tag] || tag;
      if (!ALLOWED[target]) { out.appendChild(cleanNode(n, doc)); return; }   // unwrap unknown tags such as span and font
      var el = doc.createElement(target.toLowerCase());
      if (target === 'A') {
        var href = (n.getAttribute('href') || '').trim();
        if (/^(https?:|mailto:|#)/i.test(href)) el.setAttribute('href', href);
      }
      if (target === 'TD' || target === 'TH') {
        ['colspan', 'rowspan'].forEach(function (a) { if (n.getAttribute(a)) el.setAttribute(a, n.getAttribute(a)); });
      }
      el.appendChild(cleanNode(n, doc));
      out.appendChild(el);
    });
    return out;
  }
  function cleanHTML(html) {
    var doc = new DOMParser().parseFromString('<body>' + html + '</body>', 'text/html');
    var box = document.createElement('div');
    box.appendChild(cleanNode(doc.body, document));
    return box.innerHTML;
  }

  function button(label, title, fn, state) {
    var b = document.createElement('button');
    b.type = 'button'; b.textContent = label; b.title = title; b.className = 'rt-btn';
    b.addEventListener('mousedown', function (e) { e.preventDefault(); });   // keep the selection in the editor
    b.addEventListener('click', fn);
    if (state) { b.setAttribute('aria-pressed', 'false'); b._state = state; }
    return b;
  }

  function init(textarea) {
    var wrap = document.createElement('div'); wrap.className = 'rt';
    var bar = document.createElement('div'); bar.className = 'rt-bar'; bar.setAttribute('role', 'toolbar'); bar.setAttribute('aria-label', 'Formatting');
    var ed = document.createElement('div'); ed.className = 'rt-area doc'; ed.contentEditable = 'true';
    ed.setAttribute('role', 'textbox'); ed.setAttribute('aria-multiline', 'true'); ed.setAttribute('aria-label', 'Document text');
    ed.innerHTML = textarea.value;
    textarea.parentNode.insertBefore(wrap, textarea);
    wrap.appendChild(bar); wrap.appendChild(ed); wrap.appendChild(textarea);
    textarea.style.display = 'none';
    var dirty = false, source = false;

    function sync() { textarea.value = source ? textarea.value : cleanHTML(ed.innerHTML); }
    function changed() { dirty = true; sync(); }
    function cmd(name, value) { ed.focus(); document.execCommand(name, false, value || null); changed(); refresh(); }
    function refresh() {
      var sel = window.getSelection();
      var inside = sel.rangeCount && ed.contains(sel.anchorNode) && !source;
      Array.prototype.forEach.call(bar.querySelectorAll('.rt-btn'), function (b) {
        if (!b._state) return;
        var on = false;
        try { on = !!(inside && b._state()); } catch (e) { on = false; }
        b.classList.toggle('active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
    }
    function inBlock(selector) {   // headings and table headers are bold by default, so Bold should not light up there
      var n = window.getSelection().anchorNode; n = n && n.nodeType === 3 ? n.parentNode : n;
      return !!(n && n.closest && ed.contains(n) && n.closest(selector));
    }
    function inAnchor() {
      var n = window.getSelection().anchorNode; n = n && n.nodeType === 3 ? n.parentNode : n;
      return !!(n && n.closest && ed.contains(n) && n.closest('a'));
    }
    function inCell() {
      var s = window.getSelection(); if (!s.rangeCount) return null;
      var n = s.anchorNode; n = n && n.nodeType === 3 ? n.parentNode : n;
      return n && ed.contains(n) ? n.closest('td,th') : null;
    }

    var fmt = document.createElement('select'); fmt.title = 'Paragraph style'; fmt.className = 'rt-select';
    [['p', 'Paragraph'], ['h2', 'Heading 2'], ['h3', 'Heading 3'], ['h4', 'Heading 4'], ['h5', 'Heading 5'], ['blockquote', 'Quote']].forEach(function (o) {
      var op = document.createElement('option'); op.value = o[0]; op.textContent = o[1]; fmt.appendChild(op);
    });
    fmt.addEventListener('change', function () { cmd('formatBlock', '<' + fmt.value + '>'); });
    bar.appendChild(fmt);

    bar.appendChild(button('B', 'Bold (Ctrl+B)', function () { cmd('bold'); }, function () { return document.queryCommandState('bold') && !inBlock('h1,h2,h3,h4,h5,h6,th'); }));
    bar.appendChild(button('I', 'Italic (Ctrl+I)', function () { cmd('italic'); }, function () { return document.queryCommandState('italic'); }));
    bar.appendChild(button('U', 'Underline (Ctrl+U)', function () { cmd('underline'); }, function () { return document.queryCommandState('underline'); }));
    bar.appendChild(button('• List', 'Bulleted list', function () { cmd('insertUnorderedList'); }));
    bar.appendChild(button('1. List', 'Numbered list', function () { cmd('insertOrderedList'); }, function () { return document.queryCommandState('insertOrderedList'); }));
    bar.appendChild(button('Indent', 'Indent list item', function () { cmd('indent'); }));
    bar.appendChild(button('Outdent', 'Outdent list item', function () { cmd('outdent'); }));
    bar.appendChild(button('Link', 'Add a link', function () {
      var url = window.prompt('Web address (https://...) or email (mailto:...)');
      if (url && /^(https?:|mailto:)/i.test(url.trim())) cmd('createLink', url.trim());
      else if (url) window.alert('Only https, http, and mailto links are allowed.');
    }));
    bar.appendChild(button('Unlink', 'Remove link', function () { cmd('unlink'); }));
    (function () { var l = bar.querySelector('.rt-btn[title="Add a link"]'); l._state = inAnchor; l.setAttribute('aria-pressed', 'false'); })();
    bar.appendChild(button('Table', 'Insert a table (lit when the cursor is in a table)', function () {
      var r = parseInt(window.prompt('Rows', '3'), 10), c = parseInt(window.prompt('Columns', '2'), 10);
      if (!(r > 0 && c > 0 && r <= 40 && c <= 12)) return;
      var h = '<table><tbody>';
      for (var i = 0; i < r; i++) { h += '<tr>'; for (var j = 0; j < c; j++) h += (i === 0 ? '<th>&nbsp;</th>' : '<td>&nbsp;</td>'); h += '</tr>'; }
      cmd('insertHTML', h + '</tbody></table><p><br></p>');
    }, function () { return !!inCell(); }));
    bar.appendChild(button('+Row', 'Add a row below the cursor', function () {
      var td = inCell(); if (!td) return window.alert('Click inside a table cell first.');
      var tr = td.parentNode, copy = tr.cloneNode(true);
      Array.prototype.forEach.call(copy.children, function (x) { x.innerHTML = '&nbsp;'; });
      tr.parentNode.insertBefore(copy, tr.nextSibling); changed();
    }));
    bar.appendChild(button('+Col', 'Add a column to the right', function () {
      var td = inCell(); if (!td) return window.alert('Click inside a table cell first.');
      var idx = Array.prototype.indexOf.call(td.parentNode.children, td), table = td.closest('table');
      Array.prototype.forEach.call(table.rows, function (row) {
        var ref = row.children[idx], cell = document.createElement(ref && ref.tagName === 'TH' ? 'th' : 'td');
        cell.innerHTML = '&nbsp;'; row.insertBefore(cell, ref ? ref.nextSibling : null);
      });
      changed();
    }));
    bar.appendChild(button('-Row', 'Delete the row', function () {
      var td = inCell(); if (!td) return; var tr = td.parentNode, t = td.closest('table');
      if (t.rows.length > 1) tr.parentNode.removeChild(tr); else t.parentNode.removeChild(t); changed();
    }));
    bar.appendChild(button('-Col', 'Delete the column', function () {
      var td = inCell(); if (!td) return; var idx = Array.prototype.indexOf.call(td.parentNode.children, td), t = td.closest('table');
      Array.prototype.forEach.call(t.rows, function (row) { if (row.children[idx]) row.removeChild(row.children[idx]); });
      if (!t.rows[0] || !t.rows[0].children.length) t.parentNode.removeChild(t); changed();
    }));
    bar.appendChild(button('Delete table', 'Delete the whole table', function () {
      var td = inCell(); if (!td) return; var t = td.closest('table'); t.parentNode.removeChild(t); changed();
    }));
    bar.appendChild(button('Clear', 'Clear formatting', function () { cmd('removeFormat'); }));
    bar.appendChild(button('Undo', 'Undo (Ctrl+Z)', function () { cmd('undo'); }));
    bar.appendChild(button('Redo', 'Redo', function () { cmd('redo'); }));
    var srcBtn = button('HTML', 'Show or hide the HTML source', function () {
      if (!source) { textarea.value = cleanHTML(ed.innerHTML); textarea.style.display = 'block'; ed.style.display = 'none'; source = true; srcBtn.classList.add('on'); }
      else { ed.innerHTML = cleanHTML(textarea.value); textarea.style.display = 'none'; ed.style.display = ''; source = false; srcBtn.classList.remove('on'); sync(); }
    });
    bar.appendChild(srcBtn);

    // Pasting from Word or a web page: keep structure, drop styling.
    ed.addEventListener('paste', function (e) {
      var cd = e.clipboardData || window.clipboardData; if (!cd) return;
      e.preventDefault();
      var html = cd.getData('text/html');
      if (html) document.execCommand('insertHTML', false, cleanHTML(html));
      else document.execCommand('insertText', false, cd.getData('text'));
      changed();
    });
    ed.addEventListener('input', changed);
    document.addEventListener('selectionchange', refresh);
    ed.addEventListener('mouseup', refresh); ed.addEventListener('keyup', refresh); ed.addEventListener('focus', refresh);
    ed.addEventListener('blur', function () { setTimeout(refresh, 0); });
    textarea.addEventListener('input', function () { dirty = true; });
    ed.addEventListener('keyup', function () {
      var n = window.getSelection().anchorNode; n = n && n.nodeType === 3 ? n.parentNode : n;
      var blk = n && n.closest ? n.closest('h2,h3,h4,h5,blockquote,p') : null;
      var name = blk ? blk.tagName.toLowerCase() : 'p'; if ([].some.call(fmt.options, function (o) { return o.value === name; })) fmt.value = name;
    });
    var form = textarea.closest('form');
    if (form) form.addEventListener('submit', function () { dirty = false; if (source) textarea.value = cleanHTML(textarea.value); else sync(); });
    window.addEventListener('beforeunload', function (e) { if (dirty) { e.preventDefault(); e.returnValue = ''; } });
    sync();
    return ed;
  }

  function ready() { Array.prototype.forEach.call(document.querySelectorAll('textarea.rich'), init); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready); else ready();
  window.SOPEditor = { cleanHTML: cleanHTML };
})();
