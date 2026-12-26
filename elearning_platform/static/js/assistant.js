/* LearningSpot AI assistant: website chatbot, study/teaching tools, lesson help. */
(function () {
    'use strict';
    if (window.__lsAssistant) return;
    window.__lsAssistant = true;

    var FAILED = 'Sorry, the assistant is not available right now. Please try again later.';

    function csrf(scope) {
        var input = (scope || document).querySelector('[name=csrfmiddlewaretoken]') ||
                    document.querySelector('[name=csrfmiddlewaretoken]');
        if (input) return input.value;
        var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : '';
    }

    function post(url, body, scope) {
        var json = !(body instanceof FormData);
        var headers = { 'X-CSRFToken': csrf(scope), 'X-Requested-With': 'XMLHttpRequest' };
        if (json) headers['Content-Type'] = 'application/json';
        return fetch(url, {
            method: 'POST', credentials: 'same-origin', headers: headers,
            body: json ? JSON.stringify(body) : body
        }).then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (data) {
                if (!r.ok || data.error) throw new Error(data.error || FAILED);
                return data;
            });
        });
    }

    function errorBox(message) {
        var div = document.createElement('div');
        div.className = 'ls-ai-error';
        div.innerHTML = '<i class="bi bi-exclamation-circle"></i> ';
        div.appendChild(document.createTextNode(message || FAILED));
        return div;
    }

    function loading(text) {
        return '<div class="ls-ai-loading"><span></span><span></span><span></span> ' + text + '</div>';
    }

    // ---- Website chatbot ----
    document.querySelectorAll('[data-ai-chat]').forEach(function (box) {
        var panel = box.querySelector('.ls-chat__panel');
        var fab = box.querySelector('.ls-chat__fab');
        var thread = box.querySelector('[data-ai-thread]');
        var form = box.querySelector('[data-ai-chat-form]');
        var field = form.querySelector('textarea');
        var send = form.querySelector('[type=submit]');
        var endpoint = box.getAttribute('data-endpoint');
        var history = [];
        var busy = false;

        function toggle(open) {
            if (open === undefined) open = panel.hidden;
            panel.hidden = !open;
            box.classList.toggle('is-open', open);
            fab.setAttribute('aria-expanded', open ? 'true' : 'false');
            if (open) setTimeout(function () { field.focus(); }, 50);
        }
        box.querySelectorAll('[data-ai-chat-toggle]').forEach(function (b) {
            b.addEventListener('click', function () { toggle(); });
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && !panel.hidden) toggle(false);
        });

        function add(kind, content, isText) {
            var msg = document.createElement('div');
            msg.className = 'ls-chat__msg ls-chat__msg--' + kind;
            if (isText) msg.textContent = content; else msg.innerHTML = content;
            thread.appendChild(msg);
            thread.scrollTop = thread.scrollHeight;
            return msg;
        }

        function ask(text) {
            text = (text || '').trim();
            if (!text || busy) return;
            busy = true; send.disabled = true;
            add('me', text, true);
            var pending = add('bot', loading('Thinking…'));
            post(endpoint, { message: text, history: history }, box).then(function (data) {
                pending.innerHTML = data.html || '';
                history.push({ role: 'user', content: text }, { role: 'assistant', content: data.reply || '' });
                history = history.slice(-10);
            }).catch(function (err) {
                pending.innerHTML = '';
                pending.appendChild(errorBox(err.message));
            }).finally(function () {
                busy = false; send.disabled = false;
                thread.scrollTop = thread.scrollHeight;
            });
        }

        box.querySelectorAll('[data-ai-suggest]').forEach(function (chip) {
            chip.addEventListener('click', function () { ask(chip.textContent); });
        });
        field.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
        });
        field.addEventListener('input', function () {
            field.style.height = 'auto';
            field.style.height = Math.min(field.scrollHeight, 120) + 'px';
        });
        form.addEventListener('submit', function (e) {
            e.preventDefault();
            var text = field.value;
            field.value = ''; field.style.height = 'auto';
            ask(text);
        });
    });

    // ---- Study and teaching tools ----
    document.querySelectorAll('[data-ai-tool]').forEach(function (form) {
        var out = form.parentNode.querySelector('[data-ai-result]');
        var button = form.querySelector('[type=submit]');
        form.addEventListener('submit', function (e) {
            e.preventDefault();
            if (button.disabled) return;
            button.disabled = true;
            out.innerHTML = loading('Working on it… this can take a few seconds.');
            post(form.action, new FormData(form), form).then(function (data) {
                out.innerHTML = data.html || '';
            }).catch(function (err) {
                out.innerHTML = '';
                out.appendChild(errorBox(err.message));
            }).finally(function () {
                button.disabled = false;
                if (window.innerWidth < 992) out.scrollIntoView({ behavior: 'smooth', block: 'start' });
            });
        });
    });

    // ---- Lesson help ----
    document.querySelectorAll('[data-ai-lesson]').forEach(function (box) {
        var out = box.querySelector('[data-ai-result]');
        var buttons = box.querySelectorAll('[data-mode]');
        buttons.forEach(function (b) {
            b.addEventListener('click', function () {
                buttons.forEach(function (x) { x.disabled = true; x.classList.toggle('is-active', x === b); });
                out.innerHTML = loading('Reading the lesson…');
                var body = new FormData();
                body.append('mode', b.getAttribute('data-mode'));
                post(box.getAttribute('data-endpoint'), body, box).then(function (data) {
                    out.innerHTML = data.html || '';
                }).catch(function (err) {
                    out.innerHTML = '';
                    out.appendChild(errorBox(err.message));
                }).finally(function () {
                    buttons.forEach(function (x) { x.disabled = false; });
                });
            });
        });
    });

    // ---- Practice questions: pick an answer ----
    document.addEventListener('click', function (e) {
        var choice = e.target.closest('[data-ai-q] [data-choice]');
        if (!choice) return;
        var q = choice.closest('[data-ai-q]');
        if (q.classList.contains('is-done')) return;
        var right = q.getAttribute('data-answer');
        q.classList.add('is-done');
        q.querySelectorAll('[data-choice]').forEach(function (b) {
            b.disabled = true;
            if (b.getAttribute('data-choice') === right) b.classList.add('is-right');
        });
        if (choice.getAttribute('data-choice') !== right) choice.classList.add('is-wrong');
        var why = q.querySelector('.ls-ai-q__why');
        if (why) why.hidden = false;
    });

    // ---- Copy questions as text ----
    document.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-ai-copy]');
        if (!btn) return;
        var source = btn.parentNode.querySelector('[data-ai-copy-source]');
        if (!source || !navigator.clipboard) return;
        navigator.clipboard.writeText(source.value).then(function () {
            var html = btn.innerHTML;
            btn.innerHTML = '<i class="bi bi-check2"></i> Copied';
            setTimeout(function () { btn.innerHTML = html; }, 1500);
        });
    });
})();
