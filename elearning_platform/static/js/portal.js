/* LearningSpot student portal: sidebar, assistant, schedule. */
(function () {
    'use strict';
    var body = document.body;

    // ---- Sidebar (mobile) ----
    document.querySelectorAll('[data-portal-open]').forEach(function (btn) {
        btn.addEventListener('click', function () { body.classList.add('side-open'); });
    });
    document.querySelectorAll('[data-portal-close]').forEach(function (el) {
        el.addEventListener('click', function () { body.classList.remove('side-open'); });
    });
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') body.classList.remove('side-open');
    });

    // ---- Assistant: open from the sidebar ----
    document.querySelectorAll('[data-assistant-open]').forEach(function (btn) {
        btn.addEventListener('click', function () {
            body.classList.remove('side-open');
            var inline = document.querySelector('.ls-dash__side [data-assistant]');
            if (inline) {
                inline.scrollIntoView({ behavior: 'smooth', block: 'start' });
                inline.classList.add('is-flash');
                setTimeout(function () { inline.classList.remove('is-flash'); }, 900);
                return;
            }
            var drawer = document.getElementById('lsAssistant');
            if (drawer && window.bootstrap) bootstrap.Offcanvas.getOrCreateInstance(drawer).show();
        });
    });

    // ---- Assistant: conversation ----
    function csrf() {
        var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        if (m) return decodeURIComponent(m[1]);
        var input = document.querySelector('[name=csrfmiddlewaretoken]');
        return input ? input.value : '';
    }

    document.querySelectorAll('[data-assistant]').forEach(function (box) {
        var thread = box.querySelector('[data-assistant-thread]');
        var form = box.querySelector('[data-assistant-form]');
        var endpoint = box.getAttribute('data-endpoint');
        var history = [];

        function add(kind, html, isText) {
            var msg = document.createElement('div');
            msg.className = 'ls-ai__msg ls-ai__msg--' + kind;
            if (isText) msg.textContent = html; else msg.innerHTML = html;
            thread.appendChild(msg);
            thread.scrollTop = thread.scrollHeight;
            return msg;
        }

        box.querySelectorAll('[data-assistant-ask]').forEach(function (chip) {
            chip.addEventListener('click', function () {
                var tpl = box.querySelector('template[data-answer="' + chip.getAttribute('data-assistant-ask') + '"]');
                add('me', chip.textContent, true);
                var typing = add('bot', '<span class="ls-ai__typing">Typing…</span>');
                setTimeout(function () { typing.innerHTML = tpl ? tpl.innerHTML : ''; thread.scrollTop = thread.scrollHeight; }, 450);
            });
        });

        // Free chat, once the Gemini key is set (assistant app).
        // The endpoint receives {message, history} and answers {reply, html} or {error}.
        if (form && endpoint) {
            var field = form.querySelector('textarea');
            field.addEventListener('keydown', function (e) {
                if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
            });
            form.addEventListener('submit', function (e) {
                e.preventDefault();
                var text = field.value.trim();
                if (!text) return;
                field.value = '';
                add('me', text, true);
                var pending = add('bot', '<span class="ls-ai__typing">AI is thinking…</span>');
                fetch(endpoint, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
                    credentials: 'same-origin',
                    body: JSON.stringify({ message: text, history: history })
                }).then(function (r) {
                      return r.json().catch(function () { return {}; }).then(function (data) {
                          if (!r.ok || data.error) throw new Error(data.error || '');
                          return data;
                      });
                  })
                  .then(function (data) {
                      // `html` is escaped and cleaned on the server.
                      if (data.html) pending.innerHTML = data.html; else pending.textContent = data.reply || '';
                      history.push({ role: 'user', content: text }, { role: 'assistant', content: data.reply || '' });
                      history = history.slice(-10);
                  })
                  .catch(function (err) { pending.textContent = (err && err.message) || 'Sorry, the assistant is not available right now. Please try again later.'; })
                  .finally(function () { thread.scrollTop = thread.scrollHeight; });
            });
        } else if (form) {
            form.addEventListener('submit', function (e) { e.preventDefault(); });
        }
    });

    // ---- Schedule: filter classes by day ----
    document.querySelectorAll('[data-week]').forEach(function (panel) {
        var items = panel.querySelectorAll('.ls-agenda li');
        var none = panel.querySelector('.ls-agenda__none');
        var all = panel.querySelector('.ls-chips-row [data-day="all"]');
        var days = panel.querySelectorAll('.ls-week__day');
        function show(day) {
            var shown = 0;
            items.forEach(function (li) {
                var ok = day === 'all' || li.getAttribute('data-day') === day;
                li.classList.toggle('d-none', !ok);
                if (ok) shown++;
            });
            if (none) none.classList.toggle('d-none', shown > 0 || !items.length);
            days.forEach(function (d) { d.classList.toggle('is-selected', d.getAttribute('data-day') === day); });
            if (all) all.classList.toggle('is-active', day === 'all');
        }
        days.forEach(function (d) {
            d.addEventListener('click', function () {
                var day = d.getAttribute('data-day');
                show(d.classList.contains('is-selected') ? 'all' : day);
            });
        });
        if (all) all.addEventListener('click', function () { show('all'); });
    });
})();

/* Admin dashboard: sidebar and overview links switch tabs in place. */
(function () {
    'use strict';
    var tabs = document.getElementById('adminTabs');
    if (!tabs || !window.bootstrap) return;
    var sideLinks = document.querySelectorAll('.ls-side [data-tab-link]');

    function markSide(id) {
        sideLinks.forEach(function (a) { a.classList.toggle('active', a.getAttribute('data-tab-link') === id); });
    }
    function show(id) {
        var btn = tabs.querySelector('[data-bs-target="#' + id + '"]');
        if (!btn) return false;
        bootstrap.Tab.getOrCreateInstance(btn).show();
        return true;
    }
    document.querySelectorAll('[data-tab-link]').forEach(function (link) {
        link.addEventListener('click', function (e) {
            var id = link.getAttribute('data-tab-link');
            if (show(id)) {
                e.preventDefault();
                history.replaceState(null, '', '#' + id);
                document.body.classList.remove('side-open');
                window.scrollTo({ top: 0, behavior: 'smooth' });
            }
        });
    });
    tabs.querySelectorAll('[data-bs-toggle="pill"]').forEach(function (btn) {
        btn.addEventListener('shown.bs.tab', function () {
            markSide(btn.getAttribute('data-bs-target').slice(1));
            btn.scrollIntoView({ block: 'nearest', inline: 'nearest' });
        });
    });
    var current = tabs.querySelector('.nav-link.active');
    if (current) markSide(current.getAttribute('data-bs-target').slice(1));
})();
