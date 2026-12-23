/* LearningSpot public site interactions (no dependencies). */
(function () {
    'use strict';
    var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // Header: solid background once the page scrolls (transparent header over the hero).
    var header = document.getElementById('lsHeader');
    function onScroll() {
        if (header) header.classList.toggle('is-scrolled', window.scrollY > 24);
    }
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();

    // Close the mobile menu after choosing a link.
    document.querySelectorAll('#lsNav .nav-link').forEach(function (link) {
        link.addEventListener('click', function () {
            var nav = document.getElementById('lsNav');
            if (nav && nav.classList.contains('show') && window.bootstrap) {
                window.bootstrap.Collapse.getOrCreateInstance(nav).hide();
            }
        });
    });

    // Home page: highlight the menu item of the section in view.
    var sectionLinks = document.querySelectorAll('.ls-nav .nav-link[data-section]');
    var homeLink = document.querySelector('.ls-nav .nav-link[data-section="top"]');
    var watched = [];
    sectionLinks.forEach(function (link) {
        var id = link.getAttribute('data-section');
        var el = id !== 'top' && document.getElementById(id);
        if (el && link.pathname === window.location.pathname) watched.push({ el: el, link: link });
    });
    if (watched.length) {
        var updateActive = function () {
            var y = window.scrollY + 140, current = null;
            watched.forEach(function (w) {
                var top = w.el.getBoundingClientRect().top + window.scrollY;
                if (y >= top && y < top + w.el.offsetHeight) current = w;
            });
            watched.forEach(function (w) { w.link.classList.toggle('section-active', w === current); });
            if (homeLink) homeLink.classList.toggle('active', !current);
        };
        window.addEventListener('scroll', updateActive, { passive: true });
        updateActive();
    }

    // Rotating highlight in the list of course titles.
    document.querySelectorAll('[data-ls-rotate]').forEach(function (list) {
        var items = list.querySelectorAll('li');
        if (items.length < 2) { if (items[0]) items[0].classList.add('is-active'); return; }
        var i = Math.min(2, items.length - 1);
        function show() {
            items.forEach(function (li, k) {
                li.classList.toggle('is-active', k === i);
                li.classList.toggle('is-near', Math.abs(k - i) === 1);
            });
        }
        show();
        if (reduceMotion) return;
        var timer = setInterval(function () { i = (i + 1) % items.length; show(); }, 2200);
        list.addEventListener('mouseover', function (e) {
            var li = e.target.closest('li');
            if (!li) return;
            clearInterval(timer);
            i = Array.prototype.indexOf.call(items, li);
            show();
        });
    });

    // Testimonial arrows.
    document.querySelectorAll('[data-ls-scroller]').forEach(function (wrap) {
        var track = wrap.querySelector('.ls-quotes');
        wrap.querySelectorAll('[data-dir]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                var card = track.querySelector('.ls-quote');
                var step = card ? card.getBoundingClientRect().width + 24 : track.clientWidth;
                track.scrollBy({ left: step * Number(btn.getAttribute('data-dir')), behavior: reduceMotion ? 'auto' : 'smooth' });
            });
        });
    });

    // Course filter chips + search (cards carry data-kind / data-title).
    document.querySelectorAll('[data-ls-filter]').forEach(function (box) {
        var grid = document.querySelector(box.getAttribute('data-ls-filter'));
        if (!grid) return;
        var chips = box.querySelectorAll('[data-filter]');
        var search = box.querySelector('input[type="search"]');
        var empty = document.querySelector(box.getAttribute('data-empty'));
        var kind = 'all';
        function apply() {
            var q = search ? search.value.trim().toLowerCase() : '';
            var shown = 0;
            grid.querySelectorAll('[data-kind]').forEach(function (card) {
                var ok = (kind === 'all' || (' ' + card.getAttribute('data-kind') + ' ').indexOf(' ' + kind + ' ') !== -1)
                    && (!q || card.getAttribute('data-title').indexOf(q) !== -1);
                card.hidden = !ok;
                if (ok) shown++;
            });
            if (empty) empty.hidden = shown !== 0;
        }
        chips.forEach(function (chip) {
            chip.addEventListener('click', function () {
                kind = chip.getAttribute('data-filter');
                chips.forEach(function (c) { c.classList.toggle('is-active', c === chip); c.setAttribute('aria-pressed', c === chip); });
                apply();
            });
        });
        if (search) search.addEventListener('input', apply);
    });

    // Gentle reveal on scroll.
    var reveals = document.querySelectorAll('.ls-reveal');
    if (reveals.length && 'IntersectionObserver' in window && !reduceMotion) {
        var io = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
                if (entry.isIntersecting) { entry.target.classList.add('is-visible'); io.unobserve(entry.target); }
            });
        }, { rootMargin: '0px 0px -60px 0px' });
        reveals.forEach(function (el) { io.observe(el); });
    } else {
        reveals.forEach(function (el) { el.classList.add('is-visible'); });
    }
})();
