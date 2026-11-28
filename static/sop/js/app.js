/* Small helpers for the SOG module. No outside libraries. */
(function () {
  // Text size buttons (A- and A+). Remembered in this browser only.
  var steps = ['0', '1', '2'];
  function setSize(v) {
    document.documentElement.setAttribute('data-size', v);
    try { localStorage.setItem('sop-size', v); } catch (e) {}
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-size-step]');
    if (b) {
      var cur = steps.indexOf(document.documentElement.getAttribute('data-size') || '0');
      var next = Math.max(0, Math.min(steps.length - 1, cur + parseInt(b.getAttribute('data-size-step'), 10)));
      setSize(steps[next]);
    }
    if (e.target.closest('[data-print]')) { window.print(); }
  });
  // Sign-off button stays off until the box is checked.
  Array.prototype.forEach.call(document.querySelectorAll('form[data-needs-check]'), function (form) {
    var box = form.querySelector('input[type=checkbox][name=understood]');
    var btn = form.querySelector('button[type=submit]');
    function sync() { if (btn && box) btn.disabled = !box.checked; }
    if (box) { box.addEventListener('change', sync); sync(); }
  });
  // Filters on the search page apply as soon as they change.
  Array.prototype.forEach.call(document.querySelectorAll('[data-autosubmit] select, [data-autosubmit] input[type=checkbox]'), function (el) {
    el.addEventListener('change', function () { el.form.submit(); });
  });
  // New SOG page: show the next number for the chosen section.
  var sel = document.getElementById('section-select');
  if (sel) {
    var out = document.getElementById('next-number');
    function show() { var o = sel.options[sel.selectedIndex]; if (out && o) out.textContent = o.getAttribute('data-next') || ''; }
    sel.addEventListener('change', show); show();
  }
})();
