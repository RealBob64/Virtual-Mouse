(function () {
  const cfg = window.VM_CONFIG || {};
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

  // nav: scrolled state, mobile menu, active link
  const nav = $(".nav");
  $(".burger")?.addEventListener("click", () => nav.classList.toggle("open"));
  $$(".nav-links a").forEach((a) => a.addEventListener("click", () => nav.classList.remove("open")));
  // active nav link: on the home page it follows the section being read (scroll-spy);
  // on other pages it marks the page you are on
  const links = $$(".nav-links a[data-nav], .nav-links a[data-page]");
  const setActive = (key) => links.forEach((a) => a.classList.toggle("active", (a.dataset.nav || a.dataset.page) === key));
  const spySections = $$("main section[data-nav]");
  if (spySections.length) {
    const spy = () => {
      const line = window.innerHeight * 0.35;       // the section crossing this line is "current"
      let key = spySections[0].dataset.nav;
      spySections.forEach((sec) => { if (sec.getBoundingClientRect().top <= line) key = sec.dataset.nav; });
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) {
        key = spySections[spySections.length - 1].dataset.nav;      // bottom of the page
      }
      setActive(key);
    };
    addEventListener("scroll", spy, { passive: true });
    addEventListener("resize", spy);
    addEventListener("hashchange", () => setTimeout(spy, 50));
    spy();
  } else {
    const here = location.pathname.replace(/\/$/, "").split("/").pop().replace(".html", "") || "index";
    setActive(here);
  }

  // scroll reveal
  const io = new IntersectionObserver(
    (es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }),
    { threshold: 0.12 }
  );
  $$(".reveal").forEach((el) => (location.search.includes("static") ? el.classList.add("in") : io.observe(el)));

  // spotlight on bento tiles
  $$(".tile").forEach((t) =>
    t.addEventListener("pointermove", (e) => {
      const r = t.getBoundingClientRect();
      t.style.setProperty("--mx", e.clientX - r.left + "px");
      t.style.setProperty("--my", e.clientY - r.top + "px");
    })
  );

  // download buttons: one config for every button on the site
  const toast = $(".toast");
  function showToast(msg) {
    if (!toast) return;
    toast.textContent = msg;
    toast.classList.add("show");
    clearTimeout(showToast.t);
    showToast.t = setTimeout(() => toast.classList.remove("show"), 5200);
  }
  $$("[data-download]").forEach((a) => {
    a.setAttribute("href", cfg.DOWNLOAD_URL || "downloads/VirtualMouse-Windows.zip");
    a.setAttribute("download", "");
    a.addEventListener("click", () => {
      showToast("Your download is starting. Unzip it and run VirtualMouse.exe");
    });
  });
  $$("[data-version]").forEach((el) => (el.textContent = cfg.VERSION || ""));
  $$("[data-size]").forEach((el) => (el.textContent = cfg.SIZE_LABEL || ""));
  $$("[data-year]").forEach((el) => (el.textContent = new Date().getFullYear()));

  // FAQ: search + category filter
  const list = $(".faq-list");
  if (list) {
    const items = $$("details", list);
    const input = $(".search input");
    const chips = $$(".chip");
    const none = $(".no-results");
    let cat = "all";
    const apply = () => {
      const q = (input?.value || "").trim().toLowerCase();
      let shown = 0;
      items.forEach((d) => {
        const ok = (cat === "all" || d.dataset.cat === cat) && (!q || d.textContent.toLowerCase().includes(q));
        d.style.display = ok ? "" : "none";
        if (ok) shown++;
      });
      if (none) none.style.display = shown ? "none" : "block";
    };
    input?.addEventListener("input", apply);
    chips.forEach((c) =>
      c.addEventListener("click", () => {
        chips.forEach((x) => x.classList.remove("on"));
        c.classList.add("on");
        cat = c.dataset.cat;
        apply();
      })
    );
    // one open at a time
    items.forEach((d) => d.addEventListener("toggle", () => {
      if (d.open) items.forEach((o) => { if (o !== d) o.open = false; });
    }));
    if (location.hash) $(location.hash)?.setAttribute("open", "");
  }
})();
