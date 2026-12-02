/**
 * WanderInsight — Interactive Landing Page Controller
 * Handles scroll-reveal entrances, tabular KPI count-up animations,
 * instant district landmark filtering, interactive landmark photo cycling,
 * and accessible WAI-ARIA role-experience tabs.
 */
(function () {
  const motionMq = window.matchMedia("(prefers-reduced-motion: reduce)");

  function initScrollReveals() {
    const items = document.querySelectorAll(".wi-reveal");
    if (!items.length) return;

    if (motionMq.matches || typeof IntersectionObserver === "undefined") {
      items.forEach(function (el) {
        el.classList.add("is-visible");
      });
      return;
    }

    document.documentElement.classList.add("wi-js-ready");

    const observer = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          const el = entry.target;
          const delay = parseInt(el.getAttribute("data-reveal-delay") || "0", 10);
          if (delay > 0) {
            el.style.transitionDelay = delay + "ms";
          }
          el.classList.add("is-visible");
          observer.unobserve(el);
        });
      },
      { threshold: 0.12, rootMargin: "0px 0px -32px 0px" }
    );

    items.forEach(function (el) {
      observer.observe(el);
    });
  }

  function animateCounter(el) {
    const target = parseInt(el.getAttribute("data-countup") || "0", 10);
    const suffix = el.getAttribute("data-countup-suffix") || "";
    if (Number.isNaN(target) || target <= 0 || motionMq.matches) {
      el.textContent = (Number.isNaN(target) ? 0 : target).toLocaleString() + suffix;
      return;
    }

    const duration = 900;
    const startTime = performance.now();

    function step(now) {
      const progress = Math.min((now - startTime) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = Math.round(eased * target);
      el.textContent = current.toLocaleString() + suffix;
      if (progress < 1) {
        requestAnimationFrame(step);
      } else {
        el.textContent = target.toLocaleString() + suffix;
      }
    }

    requestAnimationFrame(step);
  }

  function initCountUps() {
    const counters = document.querySelectorAll("[data-countup]");
    if (!counters.length) return;

    if (motionMq.matches || typeof IntersectionObserver === "undefined") {
      counters.forEach(animateCounter);
      return;
    }

    const observer = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          animateCounter(entry.target);
          observer.unobserve(entry.target);
        });
      },
      { threshold: 0.35 }
    );

    counters.forEach(function (el) {
      observer.observe(el);
    });
  }

  function initDistrictFilters() {
    const pills = document.querySelectorAll("[data-district-filter]");
    const cards = document.querySelectorAll("[data-landmark-district]");
    const countLabel = document.getElementById("wi-landing-landmark-count");
    if (!pills.length || !cards.length) return;

    pills.forEach(function (pill) {
      pill.addEventListener("click", function () {
        const chosen = pill.getAttribute("data-district-filter") || "all";
        pills.forEach(function (p) {
          const isActive = p === pill;
          p.classList.toggle("active", isActive);
          p.setAttribute("aria-pressed", isActive ? "true" : "false");
        });

        let visibleCount = 0;
        cards.forEach(function (card) {
          const match = chosen === "all" || card.getAttribute("data-landmark-district") === chosen;
          card.classList.toggle("d-none", !match);
          if (match) visibleCount++;
        });

        if (countLabel) {
          countLabel.textContent =
            "Showing " + visibleCount + " landmark" + (visibleCount === 1 ? "" : "s");
        }
      });
    });
  }

  function initPhotoCyclers() {
    const buttons = document.querySelectorAll(".wi-photo-cycle-btn");
    if (!buttons.length) return;

    buttons.forEach(function (btn) {
      btn.addEventListener("click", function (event) {
        event.preventDefault();
        event.stopPropagation();

        const card = btn.closest(".wi-landmark-card");
        if (!card) return;
        const img = card.querySelector("img[data-gallery]");
        if (!img) return;

        let urls = [];
        try {
          urls = JSON.parse(img.getAttribute("data-gallery") || "[]");
        } catch (_err) {
          return;
        }
        if (!Array.isArray(urls) || urls.length < 2) return;

        const currentSrc = img.getAttribute("src") || "";
        const currentIdx = urls.findIndex(function (u) {
          return currentSrc.endsWith(u) || u === currentSrc;
        });
        const nextIdx = currentIdx >= 0 ? (currentIdx + 1) % urls.length : 1;

        img.style.opacity = "0.65";
        img.src = urls[nextIdx];
        img.onload = function () {
          img.style.opacity = "1";
        };
        setTimeout(function () {
          img.style.opacity = "1";
        }, 220);

        const badge = btn.querySelector("[data-photo-idx]");
        if (badge) {
          badge.textContent = nextIdx + 1 + "/" + urls.length;
        }
      });
    });
  }

  function initRoleSwitcher() {
    const tabs = Array.from(document.querySelectorAll("[data-role-tab]"));
    const panels = document.querySelectorAll("[data-role-panel]");
    if (!tabs.length || !panels.length) return;

    function activate(tab) {
      const targetRole = tab.getAttribute("data-role-tab");
      tabs.forEach(function (t) {
        const selected = t === tab;
        t.setAttribute("aria-selected", selected ? "true" : "false");
        t.setAttribute("tabindex", selected ? "0" : "-1");
      });
      panels.forEach(function (panel) {
        const isMatch = panel.getAttribute("data-role-panel") === targetRole;
        panel.classList.toggle("d-none", !isMatch);
      });
    }

    tabs.forEach(function (tab, idx) {
      tab.addEventListener("click", function () {
        activate(tab);
      });
      tab.addEventListener("keydown", function (e) {
        if (e.key === "ArrowRight") {
          e.preventDefault();
          const next = tabs[(idx + 1) % tabs.length];
          activate(next);
          next.focus();
        } else if (e.key === "ArrowLeft") {
          e.preventDefault();
          const prev = tabs[(idx - 1 + tabs.length) % tabs.length];
          activate(prev);
          prev.focus();
        }
      });
    });
  }

  function boot() {
    initScrollReveals();
    initCountUps();
    initDistrictFilters();
    initPhotoCyclers();
    initRoleSwitcher();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
