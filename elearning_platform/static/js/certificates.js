/* Certificates: protect previews, copy links, draw a signature. */
(function () {
    "use strict";

    // Previews are images rendered on the server with a watermark; this only
    // stops casual right-click / drag saving.
    document.querySelectorAll("[data-protect]").forEach(function (el) {
        ["contextmenu", "dragstart", "selectstart"].forEach(function (type) {
            el.addEventListener(type, function (e) { e.preventDefault(); });
        });
    });

    document.querySelectorAll("[data-copy]").forEach(function (btn) {
        btn.addEventListener("click", function () {
            var input = document.querySelector(btn.getAttribute("data-copy"));
            if (!input) return;
            var done = function () {
                var html = btn.innerHTML;
                btn.innerHTML = '<i class="bi bi-check2"></i> Copied';
                setTimeout(function () { btn.innerHTML = html; }, 1800);
            };
            if (navigator.clipboard) {
                navigator.clipboard.writeText(input.value).then(done);
            } else {
                input.select();
                document.execCommand("copy");
                done();
            }
        });
    });

    var canvas = document.getElementById("sigCanvas");
    if (!canvas) return;
    var form = document.getElementById("signatureForm");
    var hidden = form.querySelector('input[name="drawn"]');
    var ctx = canvas.getContext("2d");
    var drawing = false, drawn = false, last = null;

    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.strokeStyle = "#14204a";
    ctx.lineWidth = 4.5;

    function point(e) {
        var r = canvas.getBoundingClientRect();
        return { x: (e.clientX - r.left) * canvas.width / r.width, y: (e.clientY - r.top) * canvas.height / r.height };
    }
    canvas.addEventListener("pointerdown", function (e) {
        drawing = true;
        last = point(e);
        canvas.setPointerCapture(e.pointerId);
        ctx.beginPath();
        ctx.arc(last.x, last.y, ctx.lineWidth / 2, 0, Math.PI * 2);
        ctx.fillStyle = ctx.strokeStyle;
        ctx.fill();
        drawn = true;
    });
    canvas.addEventListener("pointermove", function (e) {
        if (!drawing) return;
        var p = point(e);
        ctx.beginPath();
        ctx.moveTo(last.x, last.y);
        ctx.lineTo(p.x, p.y);
        ctx.stroke();
        last = p;
    });
    ["pointerup", "pointercancel", "pointerleave"].forEach(function (type) {
        canvas.addEventListener(type, function () { drawing = false; });
    });
    document.getElementById("sigClear").addEventListener("click", function () {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        drawn = false;
    });
    form.addEventListener("submit", function () {
        var drawTab = document.getElementById("sigDraw");
        if (drawn && drawTab.classList.contains("active")) {
            hidden.value = canvas.toDataURL("image/png");
            var file = form.querySelector('input[type="file"]');
            if (file) file.value = "";
        } else {
            hidden.value = "";
        }
    });
})();
