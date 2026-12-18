/* fx.js — micro-interaction behaviors (additive, defensive).
   Everything is feature-detected and no-ops under reduced motion. */
(function () {
  "use strict";
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var raf = requestAnimationFrame;
  // same-path reload (e.g. branch switch, filter change) → skip page entrance, swap in place
  var samePage = false;
  function ready(fn){ document.readyState !== "loading" ? fn() : document.addEventListener("DOMContentLoaded", fn); }

  /* ---------- 1. Odometer count-up ---------- */
  function odo(el) {
    var raw = el.textContent.trim();
    var m = raw.match(/^(-?)(\d[\d,]*)(\.\d+)?(\s*%?)$/);
    if (!m) return;
    var hasComma = m[2].indexOf(",") >= 0;
    var dec = m[3] ? m[3].length - 1 : 0;
    var target = parseFloat((m[2].replace(/,/g, "")) + (m[3] || ""));
    var suffix = m[4] || "", sign = m[1] || "";
    if (isNaN(target)) return;
    el.classList.add("fx-odo");
    var dur = 900, t0 = null;
    function fmt(v){ var s = dec ? v.toFixed(dec) : String(Math.round(v));
      if (hasComma) s = s.replace(/\B(?=(\d{3})+(?!\d))/g, ","); return sign + s + suffix; }
    function step(ts){ if (!t0) t0 = ts; var p = Math.min(1, (ts - t0) / dur);
      var e = 1 - Math.pow(1 - p, 3); el.textContent = fmt(target * e);
      if (p < 1) raf(step); else el.textContent = fmt(target); }
    el.textContent = fmt(0); raf(step);
  }

  /* ---------- 2. Ring gauge sweep + 3. score-bar wipe ---------- */
  function sweepRings(scope) {
    (scope || document).querySelectorAll(".ring").forEach(function (r) {
      var target = getComputedStyle(r).getPropertyValue("--pct").trim() || "0";
      r.classList.add("fx-arm"); r.style.setProperty("--pct", "0");
      raf(function(){ raf(function(){ r.classList.remove("fx-arm"); r.style.setProperty("--pct", target); }); });
    });
    (scope || document).querySelectorAll(".score .score-fill").forEach(function (f) {
      var w = f.style.width || getComputedStyle(f).width; f.style.width = "0";
      raf(function(){ raf(function(){ f.style.width = w; }); });
    });
  }

  /* ---------- 4. reveal odometers when they scroll into view ---------- */
  function initOdometers() {
    var sel =".stat .n, .ring-face b, .mh-card-pct b, .hcard-v, .stat .n-sm, .mh-stat .v, .bento-stat .bv";
    var els = [].slice.call(document.querySelectorAll(sel));
    if (!("IntersectionObserver" in window)) { els.forEach(odo); return; }
    var io = new IntersectionObserver(function (ents) {
      ents.forEach(function (e) { if (e.isIntersecting) { odo(e.target); io.unobserve(e.target); } });
    }, { threshold: .4 });
    els.forEach(function (el) { io.observe(el); });
  }

  /* ---------- 5. staggered rise ---------- */
  function initRise() {
    if (samePage) return;
    var groups = document.querySelectorAll(
      ".stat-row, .hcards, .mh-roll, .mh-cards, .ci-grid, .svc-grid, .tool-row, .pick-grid, .bento");
    groups.forEach(function (g) {
      [].slice.call(g.children).forEach(function (c, i) {
        c.classList.add("fx-rise"); c.style.setProperty("--i", i);
      });
    });
    document.querySelectorAll(".hero-card, .estate, .card, .activity, .page-head").forEach(function (c, i) {
      c.classList.add("fx-rise"); c.style.setProperty("--i", i);
    });
    var all = document.querySelectorAll(".fx-rise");
    if (!("IntersectionObserver" in window)) { all.forEach(function(c){ c.classList.add("fx-in"); }); return; }
    var io = new IntersectionObserver(function (ents) {
      ents.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("fx-in"); io.unobserve(e.target); } });
    }, { threshold: .08 });
    all.forEach(function (c) { io.observe(c); });
  }

  /* ---------- 6. pill-glide segmented controls ---------- */
  function initSeg() {
    document.querySelectorAll(".branch-seg").forEach(function (seg) {
      seg.classList.add("fx-seg");
      var slider = document.createElement("span"); slider.className = "fx-slider";
      slider.style.opacity = "0"; seg.insertBefore(slider, seg.firstChild);
      function place(active, anim) {
        if (!active) { slider.style.opacity = "0"; return; }
        if (!anim) slider.style.transition = "none";
        slider.style.opacity = "1";
        slider.style.width = active.offsetWidth + "px";
        slider.style.transform = "translateX(" + active.offsetLeft + "px)";
        if (!anim) raf(function(){ slider.style.transition = ""; });
      }
      place(seg.querySelector(".seg.active"), false);
      seg.addEventListener("click", function (e) {
        var s = e.target.closest(".seg"); if (s && seg.contains(s)) place(s, true);
      });
      window.addEventListener("resize", function(){ place(seg.querySelector(".seg.active"), false); });
    });
  }

  /* ---------- 7. magnetic buttons ---------- */
  function initMagnetic() {
    if (matchMedia("(pointer: coarse)").matches) return;
    document.querySelectorAll(".btn-primary, .run-btn, .tool-cta-btn, .btn-ghost").forEach(function (b) {
      b.classList.add("fx-mag");
      b.addEventListener("mousemove", function (e) {
        var r = b.getBoundingClientRect();
        var dx = (e.clientX - (r.left + r.width / 2)) / r.width;
        var dy = (e.clientY - (r.top + r.height / 2)) / r.height;
        b.style.transform = "translate(" + (dx * 10).toFixed(1) + "px," + (dy * 8).toFixed(1) + "px)";
      });
      b.addEventListener("mouseleave", function () { b.style.transform = ""; });
    });
    document.querySelectorAll(".mh-card, .pick-card, .tool-card, .hcard, .stat").forEach(function (c) {
      c.classList.add("fx-lift");
    });
  }

  /* ---------- 8. checkmark draw on passed verdicts ---------- */
  function initTicks() {
    document.querySelectorAll(".verdict.passed").forEach(function (v) {
      if (v.classList.contains("has-tick")) return;
      var svg = '<svg class="fx-tick" viewBox="0 0 24 24"><path d="M4 12.5l5 5L20 6"/></svg>';
      v.insertAdjacentHTML("afterbegin", svg); v.classList.add("has-tick");
    });
  }

  /* ---------- 9. text decode on hero ---------- */
  function initDecode() {
    if (reduce || samePage) return;
    var chars = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789/#";
    document.querySelectorAll("[data-fx-decode], .hero-h1").forEach(function (el) {
      var textNodes = [];
      (function walk(node) {
        [].slice.call(node.childNodes).forEach(function (n) {
          if (n.nodeType === 3) { if (n.nodeValue.trim()) textNodes.push(n); }
          else if (n.nodeType === 1 && n.className.indexOf("fx-ch") < 0) walk(n);
        });
      })(el);
      var idx = 0;
      textNodes.forEach(function (tn) {
        var text = tn.nodeValue, frag = document.createDocumentFragment(), spans = [];
        for (var i = 0; i < text.length; i++) {
          var s = document.createElement("span"); s.className = "fx-ch";
          s.textContent = text[i]; frag.appendChild(s); spans.push([s, text[i]]);
        }
        tn.parentNode.replaceChild(frag, tn);
        spans.forEach(function (pair) {
          var span = pair[0], fin = pair[1];
          if (fin === " " || fin === "\n" || fin === "\t") return;
          var k = idx++, frames = 7 + (k % 5), n = 0; span.classList.add("scrambling");
          var iv = setInterval(function () {
            n++;
            if (n >= frames) { clearInterval(iv); span.textContent = fin; span.classList.remove("scrambling"); }
            else span.textContent = chars[Math.floor(Math.random() * chars.length)];
          }, 34);
        });
      });
    });
  }

  /* ---------- 10. dark-mode ink wipe ---------- */
  function initInkWipe() {
    var btn = document.querySelector(".iconbtn-toggle");
    if (!btn || !document.startViewTransition || reduce) return;
    var orig = window.__toggleTheme;
    window.__toggleTheme = function () {
      var r = btn.getBoundingClientRect();
      var root = document.documentElement;
      root.style.setProperty("--fx-x", (r.left + r.width / 2) + "px");
      root.style.setProperty("--fx-y", (r.top + r.height / 2) + "px");
      root.classList.add("fx-inking");
      var vt = document.startViewTransition(function () { orig(); });
      vt.finished.finally(function () { root.classList.remove("fx-inking"); });
    };
  }

  ready(function () {
    try {
      var k = "__fxLastPath", p = location.pathname;
      samePage = sessionStorage.getItem(k) === p;
      sessionStorage.setItem(k, p);
    } catch (e) {}
    try { initRise(); } catch (e) {}
    try { initOdometers(); } catch (e) {}
    try { if (!reduce) sweepRings(document); } catch (e) {}
    try { initSeg(); } catch (e) {}
    try { initMagnetic(); } catch (e) {}
    try { initTicks(); } catch (e) {}
    try { initDecode(); } catch (e) {}
    try { initInkWipe(); } catch (e) {}
    // safety: never leave content hidden if an observer didn't fire
    setTimeout(function () {
      document.querySelectorAll(".fx-rise:not(.fx-in)").forEach(function (c) { c.classList.add("fx-in"); });
    }, 1600);
  });
})();
