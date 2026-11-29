(function () {
  "use strict";
  var KEY = "matchmind-landing-theme";
  var reduced = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  function systemTheme() {
    return window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }

  function storedTheme() {
    try {
      var t = localStorage.getItem(KEY);
      return t === "light" || t === "dark" ? t : null;
    } catch (e) {
      return null;
    }
  }

  function applyTheme(t, persist) {
    document.documentElement.setAttribute("data-theme", t);
    document.documentElement.style.colorScheme = t;
    var meta = document.querySelector('meta[name="color-scheme"]');
    if (meta) meta.setAttribute("content", t);
    var btn = document.querySelector("[data-theme-toggle]");
    if (btn) {
      var next = t === "dark" ? "light" : "dark";
      btn.setAttribute("aria-label", "Switch to " + next + " theme");
      btn.setAttribute("title", "Switch to " + next + " theme");
    }
    if (persist) {
      try { localStorage.setItem(KEY, t); } catch (e) { /* ignore */ }
    }
  }

  document.documentElement.classList.add("js");

  var btn = document.querySelector("[data-theme-toggle]");
  if (btn) {
    btn.addEventListener("click", function () {
      var cur = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
      applyTheme(cur === "dark" ? "light" : "dark", true);
    });
  }

  if (window.matchMedia) {
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () {
      if (!storedTheme()) applyTheme(systemTheme(), false);
    });
  }

  var topbar = document.querySelector(".topbar");
  if (topbar) {
    var onScroll = function () {
      topbar.classList.toggle("is-stuck", window.scrollY > 4);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  if (!reduced && "IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries, obs) {
      entries.forEach(function (e) {
        if (!e.isIntersecting) return;
        e.target.classList.add("is-in");
        obs.unobserve(e.target);
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -8% 0px" });
    document.querySelectorAll(".fade-up").forEach(function (el) { io.observe(el); });
  } else {
    document.querySelectorAll(".fade-up").forEach(function (el) { el.classList.add("is-in"); });
  }

  var stage = document.querySelector("[data-hero-stage]");
  if (stage && !reduced && window.matchMedia && matchMedia("(min-width: 75rem)").matches) {
    var frames = stage.querySelectorAll("[data-drift]");
    window.addEventListener("scroll", function () {
      var y = Math.max(-6, Math.min(6, (stage.getBoundingClientRect().top * -0.05)));
      frames.forEach(function (el, i) {
        el.style.transform = "translateY(" + (i ? -y : y) + "px)";
      });
    }, { passive: true });
  }

  var stamp = document.querySelector("[data-lock-stamp]");
  if (stamp) {
    if (reduced) stamp.classList.add("is-drawn");
    else if ("IntersectionObserver" in window) {
      var so = new IntersectionObserver(function (entries, obs) {
        entries.forEach(function (e) {
          if (!e.isIntersecting) return;
          stamp.classList.add("is-drawn");
          obs.disconnect();
        });
      }, { threshold: 0.6 });
      so.observe(stamp);
    } else stamp.classList.add("is-drawn");
  }

  var tabs = Array.prototype.slice.call(document.querySelectorAll("[data-showcase] [role='tab']"));
  var panels = Array.prototype.slice.call(document.querySelectorAll("[data-showcase] [role='tabpanel']"));
  function selectTab(id, focus) {
    tabs.forEach(function (t) {
      var on = t.getAttribute("aria-controls") === id;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
      if (on && focus) t.focus();
    });
    panels.forEach(function (p) {
      var on = p.id === id;
      p.hidden = !on;
      if (!reduced && on) {
        p.style.opacity = "0";
        requestAnimationFrame(function () {
          p.style.transition = "opacity 200ms ease";
          p.style.opacity = "1";
        });
      }
    });
  }
  tabs.forEach(function (t, i) {
    t.addEventListener("click", function () { selectTab(t.getAttribute("aria-controls"), false); });
    t.addEventListener("keydown", function (e) {
      var next = i;
      if (e.key === "ArrowRight") next = (i + 1) % tabs.length;
      else if (e.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
      else if (e.key === "Home") next = 0;
      else if (e.key === "End") next = tabs.length - 1;
      else return;
      e.preventDefault();
      selectTab(tabs[next].getAttribute("aria-controls"), true);
    });
  });

  var strip = document.querySelector("[data-phone-strip]");
  var dots = Array.prototype.slice.call(document.querySelectorAll("[data-phone-dots] button"));
  if (strip && dots.length) {
    var slides = Array.prototype.slice.call(strip.querySelectorAll(".phone-slide"));
    function setDot() {
      var mid = strip.scrollLeft + strip.clientWidth / 2;
      var idx = 0, best = Infinity;
      slides.forEach(function (s, i) {
        var c = Math.abs(s.offsetLeft + s.offsetWidth / 2 - mid);
        if (c < best) { best = c; idx = i; }
      });
      dots.forEach(function (d, i) { d.setAttribute("aria-current", i === idx ? "true" : "false"); });
    }
    strip.addEventListener("scroll", setDot, { passive: true });
    dots.forEach(function (d, i) {
      d.addEventListener("click", function () {
        slides[i].scrollIntoView({ behavior: reduced ? "auto" : "smooth", inline: "center", block: "nearest" });
      });
    });
    setDot();
  }

  document.querySelectorAll("[data-acc] button[aria-controls]").forEach(function (b) {
    b.addEventListener("click", function () {
      var open = b.getAttribute("aria-expanded") === "true";
      var panel = document.getElementById(b.getAttribute("aria-controls"));
      document.querySelectorAll("[data-acc] button[aria-controls]").forEach(function (other) {
        other.setAttribute("aria-expanded", "false");
        var p = document.getElementById(other.getAttribute("aria-controls"));
        if (p) p.hidden = true;
      });
      if (!open && panel) {
        b.setAttribute("aria-expanded", "true");
        panel.hidden = false;
      }
    });
  });
})();
