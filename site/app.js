// ============================================================
// Combined site logic: copy buttons, search, scroll-spy,
// back-to-top, hamburger menu.
// ============================================================

(function(){
  'use strict';

  // ---- copy buttons (handles both .code and .cmd blocks) ----
  document.querySelectorAll('.copy').forEach(function(btn){
    btn.addEventListener('click', function(){
      var block = btn.parentElement.cloneNode(true);
      var b = block.querySelector('.copy');
      if (b) b.remove();
      var text = block.textContent.replace(/^\s+|\s+$/g,'');
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function(){
          var old = btn.textContent;
          btn.textContent = 'скопировано ✓';
          btn.classList.add('done');
          setTimeout(function(){
            btn.textContent = old;
            btn.classList.remove('done');
          }, 1600);
        }).catch(function(){
          btn.textContent = 'выдели вручную';
        });
      } else {
        btn.textContent = 'выдели вручную';
      }
    });
  });

  // ---- live search (both desktop and mobile inputs stay in sync) ----
  var inputs   = Array.prototype.slice.call(document.querySelectorAll('.js-search'));
  var clears   = Array.prototype.slice.call(document.querySelectorAll('.js-clear-search'));
  var hint     = document.getElementById('searchHint');
  var noResults= document.getElementById('noResults');
  var nrQuery  = document.getElementById('nrQuery');
  var hits     = Array.prototype.slice.call(document.querySelectorAll('.card, .loop-step'));
  var sections = Array.prototype.slice.call(document.querySelectorAll('main > section'));
  var totalHintTxt = hint ? hint.textContent : '';

  function runSearch(q){
    q = (q || '').trim().toLowerCase();
    clears.forEach(function(c){ c.classList.toggle('show', q.length > 0); });

    if (!q) {
      hits.forEach(function(c){ c.classList.remove('search-hidden'); });
      sections.forEach(function(s){ s.classList.remove('filtered-out'); });
      if (noResults) noResults.classList.remove('show');
      if (hint) hint.textContent = totalHintTxt;
      return;
    }

    var found = 0;
    hits.forEach(function(c){
      var match = c.textContent.toLowerCase().indexOf(q) !== -1;
      c.classList.toggle('search-hidden', !match);
      if (match) found++;
    });

    sections.forEach(function(s){
      var inSection = s.querySelectorAll('.card, .loop-step');
      if (inSection.length === 0) return;
      var anyVisible = Array.prototype.some.call(inSection, function(c){
        return !c.classList.contains('search-hidden');
      });
      s.classList.toggle('filtered-out', !anyVisible);
    });

    if (hint) hint.textContent = found + ' найдено';
    if (nrQuery) nrQuery.textContent = q;
    if (noResults) noResults.classList.toggle('show', found === 0);
  }

  inputs.forEach(function(inp){
    inp.addEventListener('input', function(){
      // keep the other input in sync
      inputs.forEach(function(other){
        if (other !== inp) other.value = inp.value;
      });
      runSearch(inp.value);
    });
  });
  clears.forEach(function(btn){
    btn.addEventListener('click', function(){
      inputs.forEach(function(inp){ inp.value = ''; });
      runSearch('');
      if (inputs[0]) inputs[0].focus();
    });
  });

  // ---- scroll-spy ----
  var navAnchors = Array.prototype.slice.call(
    document.querySelectorAll('.nav-links a[href^="#"], .mobile-panel a[href^="#"]')
  );
  var spyTargets = navAnchors
    .map(function(a){
      var id = a.getAttribute('href').slice(1);
      var el = id ? document.getElementById(id) : null;
      return el ? { link: a, el: el } : null;
    })
    .filter(Boolean);

  function spy(){
    var pos = window.scrollY + 140;
    var current = null;
    spyTargets.forEach(function(t){
      if (t.el.offsetTop <= pos) current = t;
    });
    navAnchors.forEach(function(a){ a.classList.remove('active'); });
    if (current) {
      // highlight every nav anchor whose href matches current id
      var href = current.link.getAttribute('href');
      navAnchors.forEach(function(a){
        if (a.getAttribute('href') === href) a.classList.add('active');
      });
    }
  }

  // ---- back-to-top button ----
  var toTop = document.getElementById('toTop');
  function onScroll(){
    if (toTop) toTop.classList.toggle('show', window.scrollY > 600);
    spy();
  }
  window.addEventListener('scroll', onScroll, { passive: true });
  if (toTop) {
    toTop.addEventListener('click', function(){
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }
  onScroll();

  // ---- hamburger / mobile panel ----
  var hamburger = document.getElementById('hamburger');
  var panel = document.getElementById('mobilePanel');
  function closePanel(){
    if (panel) panel.classList.remove('open');
    if (hamburger) hamburger.setAttribute('aria-expanded', 'false');
  }
  if (hamburger && panel) {
    hamburger.addEventListener('click', function(){
      var open = panel.classList.toggle('open');
      hamburger.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    panel.querySelectorAll('a').forEach(function(a){
      a.addEventListener('click', closePanel);
    });
    document.addEventListener('click', function(e){
      if (!panel.contains(e.target) && !hamburger.contains(e.target)) closePanel();
    });
    window.addEventListener('resize', function(){
      if (window.innerWidth > 880) closePanel();
    });
  }
})();
