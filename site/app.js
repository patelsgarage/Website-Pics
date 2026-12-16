(function () {
  "use strict";

  var data = JSON.parse(document.getElementById("photo-data").textContent);
  var root = document.documentElement;
  var nav = document.getElementById("tabs");
  var gallery = document.getElementById("gallery");
  var masthead = document.querySelector(".masthead");
  var hero = document.querySelector(".masthead.is-hero");
  var byKey = new Map(data.sections.map(function (sec) { return [sec.key, sec]; }));

  // The "motion" class is set in <head>; it's missing when the visitor's
  // device asks for reduced motion, and then nothing below animates.
  var motion = root.classList.contains("motion");
  var EASE_OUT = "cubic-bezier(0.16, 1, 0.3, 1)";
  var EASE_IN_OUT = "cubic-bezier(0.65, 0, 0.35, 1)";

  var view = null;      // "all", or a folder key like "cars"
  var visible = [];     // photos on screen, in display order (for prev/next)
  var lenis = null;     // smooth scrolling, once loaded

  var lb = {
    el: document.getElementById("lightbox"),
    backdrop: document.getElementById("lb-backdrop"),
    top: document.getElementById("lb-top"),
    meta: document.getElementById("lb-meta"),
    stage: document.getElementById("lb-stage"),
    img: document.getElementById("lb-img"),
    counter: document.getElementById("lb-counter"),
    title: document.getElementById("lb-title"),
    camera: document.getElementById("lb-camera"),
    close: document.getElementById("lb-close"),
    prev: document.getElementById("lb-prev"),
    next: document.getElementById("lb-next"),
    open: false,
    closing: false,
    index: 0,
    token: 0,
    cameFromGrid: false,
    lastFocus: null
  };
  lb.chrome = [lb.top, lb.meta, lb.prev, lb.next];

  // ----- Small helpers ------------------------------------------------------ //
  var dateFmt = new Intl.DateTimeFormat(undefined, { year: "numeric", month: "long", day: "numeric" });

  function formatDate(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    return isNaN(d) ? "" : dateFmt.format(d);
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function plural(n) { return n + (n === 1 ? " photo" : " photos"); }

  // Camera-style names (IMG_1234, DSC01234 ...) make poor descriptions.
  var CAMERA_NAME = /^(img|dsc|dscf|dscn|pxl|mvimg|_mg|_dsc|gopr|dji|p\d{3}|photo|image)[\W_]*\d/i;
  function altText(p) {
    var parts = [];
    if (!CAMERA_NAME.test(p.name)) parts.push(p.name.replace(/[-_]+/g, " "));
    if (p.album) parts.push(p.album);
    var date = formatDate(p.date);
    if (date) parts.push(date);
    return parts.length ? parts.join(", ") : "Photo";
  }

  // ----- Scrolling ---------------------------------------------------------- //
  function galleryTop() { return masthead.offsetTop + masthead.offsetHeight; }

  function scrollToY(y, immediate) {
    y = Math.max(0, Math.round(y));
    if (lenis) lenis.scrollTo(y, immediate ? { immediate: true, force: true } : { duration: 1.2, force: true });
    else window.scrollTo({ top: y, behavior: immediate || !motion ? "auto" : "smooth" });
  }

  // Weighted mouse-wheel scrolling. Phones and tablets keep their native scrolling.
  function loadSmoothScroll() {
    if (!motion || !data.smoothScroll) return;
    if (!matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    var s = document.createElement("script");
    s.src = "vendor/lenis.min.js";
    s.onload = function () {
      if (typeof window.Lenis !== "function") return;
      lenis = new window.Lenis({ autoRaf: true, lerp: 0.1 });
      if (lb.open) lenis.stop();
    };
    document.head.appendChild(s);
  }

  // ----- URL hash: "#cars" shows a folder, "#cars/photo-id" opens a photo ----- //
  function parseHash() {
    var raw = "";
    try { raw = decodeURIComponent(location.hash.slice(1)); } catch (e) { raw = ""; }
    var i = raw.indexOf("/");
    var v = (i < 0 ? raw : raw.slice(0, i)) || "all";
    return { view: v === "all" || byKey.has(v) ? v : "all", photo: i < 0 ? "" : raw.slice(i + 1) };
  }

  function viewHref(v) { return "#" + v; }
  function viewUrl(v) { return v === "all" ? location.pathname + location.search : "#" + v; }
  function photoHref(id) { return "#" + view + "/" + encodeURIComponent(id); }

  // ----- Hero: opening sequence and parallax --------------------------------- //
  function splitText(node) {
    var text = node.textContent;
    node.setAttribute("aria-label", text);
    node.textContent = "";
    var i = 0;
    text.split(/(\s+)/).forEach(function (part) {
      if (!part) return;
      if (/^\s+$/.test(part)) { node.appendChild(document.createTextNode(" ")); return; }
      var word = el("span", "split-word");
      word.setAttribute("aria-hidden", "true");
      Array.from(part).forEach(function (ch) {
        var c = el("span", "split-char", ch);
        c.style.setProperty("--i", i++);
        word.appendChild(c);
      });
      node.appendChild(word);
    });
  }

  function setupHero() {
    if (!hero) return;
    var title = hero.querySelector(".site-title");
    if (motion) splitText(title.querySelector("a"));
    title.classList.add("is-split");

    // Start the opening sequence once the photo has arrived.
    var img = hero.querySelector(".hero-media img");
    var started = false;
    function start() {
      if (started) return;
      started = true;
      hero.classList.add("is-loaded");
    }
    if (img.complete && img.naturalWidth) start();
    else {
      img.addEventListener("load", start);
      img.addEventListener("error", start);
      setTimeout(start, 3000);
    }

    hero.querySelector(".hero-cta").addEventListener("click", function () {
      scrollToY(galleryTop(), false);
    });

    if (!motion) return;
    // Photo drifts slower than the page; the title lifts and fades.
    var media = hero.querySelector(".hero-media");
    var text = hero.querySelector(".masthead-text");
    var h = hero.offsetHeight;
    function parallax() {
      var y = window.scrollY;
      if (y > h) return;
      media.style.transform = "translate3d(0," + (y * 0.4).toFixed(1) + "px,0)";
      text.style.transform = "translate3d(0," + (y * 0.15).toFixed(1) + "px,0)";
      text.style.opacity = Math.max(0, 1 - y / (h * 0.55)).toFixed(3);
    }
    window.addEventListener("scroll", parallax, { passive: true });
    window.addEventListener("resize", function () { h = hero.offsetHeight; parallax(); });
    parallax();
  }

  // ----- Scroll reveal ------------------------------------------------------ //
  var io = motion && "IntersectionObserver" in window
    ? new IntersectionObserver(function (entries) {
        var n = 0;
        entries.forEach(function (e) {
          if (!e.isIntersecting) return;
          io.unobserve(e.target);
          e.target.style.setProperty("--d", Math.min(n++, 12) * 60 + "ms");
          e.target.classList.add("is-in");
        });
      }, { rootMargin: "0px 0px -8% 0px" })
    : null;

  function reveal(node) {
    if (!io) return;
    node.classList.add("reveal");
    io.observe(node);
  }

  // Skip straight to the revealed state (used before measuring a tile).
  function revealNow(node) {
    if (!io || !node.classList.contains("reveal") || node.classList.contains("is-in")) return;
    io.unobserve(node);
    node.style.transition = "none";
    node.classList.add("is-in");
    void node.offsetWidth;
    node.style.transition = "";
  }

  // ----- Folder tabs ---------------------------------------------------------- //
  function renderNav() {
    if (data.sections.length < 2) return;
    var list = el("ul");
    [{ key: "all", label: "All", count: data.total }].concat(data.sections).forEach(function (sec) {
      var li = el("li");
      var a = el("a");
      a.href = viewHref(sec.key);
      a.dataset.key = sec.key;
      a.appendChild(el("span", null, sec.label));
      a.appendChild(el("small", null, String(sec.count)));
      li.appendChild(a);
      list.appendChild(li);
    });
    nav.appendChild(list);
    nav.hidden = false;
  }

  function updateNav() {
    nav.querySelectorAll("a").forEach(function (a) {
      if (a.dataset.key === view) {
        a.setAttribute("aria-current", "page");
        var list = a.closest("ul");
        var left = a.offsetLeft - list.offsetLeft;
        if (left < list.scrollLeft || left + a.offsetWidth > list.scrollLeft + list.clientWidth) {
          list.scrollLeft = left - 24;
        }
      } else {
        a.removeAttribute("aria-current");
      }
    });
  }

  // ----- Gallery ------------------------------------------------------------ //
  function tile(p) {
    var a = el("a", "tile");
    a.href = photoHref(p.id);
    a.dataset.id = p.id;
    a.style.setProperty("--ar", (p.w / p.h).toFixed(4));
    a.style.backgroundColor = p.color;

    var img = new Image();
    img.loading = "lazy";
    img.decoding = "async";
    img.width = p.w;
    img.height = p.h;
    img.alt = altText(p);
    img.onload = function () { img.classList.add("is-loaded"); };
    img.src = p.thumb;
    a.appendChild(img);
    reveal(a);
    return a;
  }

  function tileFor(p) {
    return p ? gallery.querySelector('.tile[data-id="' + CSS.escape(p.id) + '"]') : null;
  }

  function renderGallery() {
    if (io) io.disconnect();
    gallery.textContent = "";
    visible = [];

    if (!data.total) {
      var empty = el("div", "empty");
      empty.appendChild(el("strong", null, "No photos yet"));
      empty.appendChild(document.createTextNode("Add pictures to a folder inside "));
      empty.appendChild(el("code", null, "photos/"));
      empty.appendChild(document.createTextNode(" in your GitHub repository (like photos/cars). They show up here a minute or two after you commit."));
      gallery.appendChild(empty);
      return;
    }

    var sections = view === "all" ? data.sections : [byKey.get(view)];
    var frag = document.createDocumentFragment();

    sections.forEach(function (sec) {
      var section = el("section", "section");
      section.setAttribute("aria-label", sec.label);

      var head = el("div", "section-head");
      var h2 = el("h2", "section-title");
      if (view === "all" && data.sections.length > 1) {
        var link = el("a", null, sec.label);
        link.href = viewHref(sec.key);
        h2.appendChild(link);
      } else {
        h2.textContent = sec.label;
      }
      head.appendChild(h2);
      head.appendChild(el("span", "count", plural(sec.count)));
      section.appendChild(head);
      reveal(head);

      sec.albums.forEach(function (g) {
        if (g.name) {
          var ah = el("div", "album-head");
          ah.appendChild(el("h3", "album-title", g.name));
          ah.appendChild(el("span", "count", String(g.photos.length)));
          section.appendChild(ah);
          reveal(ah);
        }
        var grid = el("div", "grid");
        g.photos.forEach(function (p) {
          p.album = g.name;
          p.sectionLabel = sec.label;
          grid.appendChild(tile(p));
          visible.push(p);
        });
        section.appendChild(grid);
      });
      frag.appendChild(section);
    });
    gallery.appendChild(frag);
  }

  // Switching folders: the old grid sinks away, the new one rises in.
  var switchToken = 0;
  function setView(v, initial, done) {
    view = v;
    updateNav();
    gallery.getAnimations().forEach(function (a) { a.cancel(); });
    if (initial || !motion || !gallery.firstChild) {
      renderGallery();
      done();
      return;
    }
    var token = ++switchToken;
    var out = gallery.animate(
      [{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(14px)" }],
      { duration: 220, easing: "ease-in", fill: "forwards" }
    );
    out.onfinish = function () {
      if (token !== switchToken) return;
      renderGallery();
      done();
      out.cancel();
    };
  }

  // ----- Lightbox ----------------------------------------------------------- //
  function lbNodes() { return [lb.img, lb.backdrop].concat(lb.chrome); }

  function cancelAnims(nodes, keepCurrentState) {
    nodes.forEach(function (n) {
      n.getAnimations().forEach(function (a) {
        if (keepCurrentState && a.commitStyles) { try { a.commitStyles(); } catch (e) { /* not rendered */ } }
        a.cancel();
      });
    });
  }

  function resetLbStyles() {
    lbNodes().forEach(function (n) { n.style.opacity = ""; });
    lb.img.style.transform = "";
  }

  function setChromeOpacity(v) { lb.chrome.forEach(function (n) { n.style.opacity = v; }); }

  // Where an element sits without any transform applied.
  function layoutRect(node) {
    var t = node.style.transform;
    node.style.transform = "none";
    var r = node.getBoundingClientRect();
    node.style.transform = t;
    return r;
  }

  // Transform that makes a box at `base` cover `target` (transform-origin 0 0).
  function flip(base, target) {
    return "translate(" + (target.left - base.left) + "px," + (target.top - base.top) + "px) " +
      "scale(" + (target.width / base.width) + "," + (target.height / base.height) + ")";
  }

  function fitImage() {
    var p = visible[lb.index];
    if (!p) return;
    var cs = getComputedStyle(lb.stage);
    var w = lb.stage.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    var h = lb.stage.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
    var scale = Math.min(w / p.w, h / p.h, 1.25);
    lb.img.style.width = Math.max(1, Math.round(p.w * scale)) + "px";
    lb.img.style.height = Math.max(1, Math.round(p.h * scale)) + "px";
  }

  function showCurrent() {
    var p = visible[lb.index];
    var token = ++lb.token;

    // Caption first: its height decides how much room the photo gets.
    var title = [p.album || (view === "all" ? p.sectionLabel : ""), formatDate(p.date)].filter(Boolean).join("  ·  ");
    lb.title.textContent = title || p.sectionLabel;
    lb.camera.textContent = p.camera || "";
    lb.counter.textContent = (lb.index + 1) + " / " + visible.length;
    var single = visible.length < 2;
    lb.prev.hidden = single;
    lb.next.hidden = single;

    // Show the (already loaded) thumbnail at once, then swap in the sharp version.
    lb.img.src = p.thumb;
    lb.img.alt = altText(p);
    lb.img.style.backgroundColor = p.color;
    fitImage();
    var big = new Image();
    big.onload = function () { if (token === lb.token) lb.img.src = p.src; };
    big.src = p.src;

    // Warm up the neighbours so moving between photos feels instant.
    [lb.index - 1, lb.index + 1].forEach(function (i) {
      var n = visible[(i + visible.length) % visible.length];
      if (n && n !== p) new Image().src = n.src;
    });
  }

  function animateOpen() {
    var tileEl = tileFor(visible[lb.index]);
    if (tileEl) revealNow(tileEl);
    var r = tileEl && tileEl.getBoundingClientRect();
    var onScreen = r && r.width > 0 && r.bottom > 0 && r.top < window.innerHeight;

    lb.backdrop.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 420, easing: "ease-out" });
    lb.chrome.forEach(function (n) {
      n.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 360, delay: 260, easing: "ease-out", fill: "backwards" });
    });

    if (onScreen) {
      // The photo grows out of its spot in the grid.
      var base = layoutRect(lb.img);
      tileEl.classList.add("is-lifted");
      var a = lb.img.animate([{ transform: flip(base, r) }, { transform: "none" }], { duration: 640, easing: EASE_OUT });
      var land = function () { tileEl.classList.remove("is-lifted"); };
      a.onfinish = land;
      a.oncancel = land;
    } else {
      lb.img.animate([{ opacity: 0, transform: "translateY(24px)" }, { opacity: 1, transform: "none" }], { duration: 520, easing: EASE_OUT });
    }
  }

  function openPhoto(id) {
    var index = -1;
    for (var i = 0; i < visible.length; i++) if (visible[i].id === id) { index = i; break; }
    if (index < 0) {  // stale or mistyped link: just show the gallery
      history.replaceState(null, "", viewUrl(view));
      if (lb.open) hideLightbox();
      return;
    }
    if (lb.closing) finishClose();
    var wasOpen = lb.open;
    lb.index = index;
    if (!wasOpen) {
      lb.open = true;
      lb.lastFocus = document.activeElement;
      lb.el.hidden = false;
      root.classList.add("lb-lock");
      if (lenis) lenis.stop();
    }
    showCurrent();
    if (!wasOpen) {
      if (motion) animateOpen();
      lb.close.focus({ preventScroll: true });
    }
  }

  function hideLightbox() {
    if (!lb.open || lb.closing) return;
    if (!motion) { finishClose(); return; }
    lb.closing = true;

    // Bring the photo's tile on screen so the photo can shrink back into it.
    var tileEl = tileFor(visible[lb.index]);
    if (tileEl) {
      revealNow(tileEl);
      var tr = tileEl.getBoundingClientRect();
      var navH = nav.hidden ? 0 : nav.offsetHeight;
      if (tr.top < navH || tr.bottom > window.innerHeight) {
        scrollToY(window.scrollY + tr.top - Math.max(navH + 16, (window.innerHeight - tr.height) / 2), true);
      }
    }

    cancelAnims(lbNodes(), true);  // continue from wherever things are (e.g. mid-swipe)
    var base = layoutRect(lb.img);
    var from = lb.img.style.transform || "none";
    var r = tileEl && tileEl.getBoundingClientRect();
    var anims = [];

    anims.push(lb.backdrop.animate(
      [{ opacity: getComputedStyle(lb.backdrop).opacity }, { opacity: 0 }],
      { duration: 520, easing: EASE_IN_OUT, fill: "forwards" }
    ));
    lb.chrome.forEach(function (n) {
      anims.push(n.animate([{ opacity: getComputedStyle(n).opacity }, { opacity: 0 }], { duration: 180, easing: "ease-out", fill: "forwards" }));
    });
    if (r && r.width > 0) {
      tileEl.classList.add("is-lifted");
      anims.push(lb.img.animate(
        [{ transform: from, opacity: getComputedStyle(lb.img).opacity }, { transform: flip(base, r), opacity: 1 }],
        { duration: 560, easing: EASE_OUT, fill: "forwards" }
      ));
    } else {
      anims.push(lb.img.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 260, fill: "forwards" }));
    }
    Promise.all(anims.map(function (a) { return a.finished; })).then(finishClose, function () { /* interrupted */ });
  }

  function finishClose() {
    if (!lb.open) return;
    var tileEl = tileFor(visible[lb.index]);
    lb.open = false;
    lb.closing = false;
    cancelAnims(lbNodes(), false);
    resetLbStyles();
    lb.el.hidden = true;
    lb.img.removeAttribute("src");
    root.classList.remove("lb-lock");
    if (lenis) lenis.start();
    if (tileEl) {
      tileEl.classList.remove("is-lifted");
      var r = tileEl.getBoundingClientRect();
      if (r.bottom < 0 || r.top > window.innerHeight) scrollToY(window.scrollY + r.top - window.innerHeight / 3, true);
      tileEl.focus({ preventScroll: true });
    } else if (lb.lastFocus && lb.lastFocus.focus) {
      lb.lastFocus.focus({ preventScroll: true });
    }
  }

  function step(delta, fromSwipe) {
    if (visible.length < 2 || !lb.open || lb.closing) return;
    lb.index = (lb.index + delta + visible.length) % visible.length;
    history.replaceState(null, "", photoHref(visible[lb.index].id));
    if (!motion) { showCurrent(); return; }

    // Current photo slides off, the next one slides in from the other side.
    cancelAnims([lb.img], true);
    var from = lb.img.style.transform || "none";
    var fromOpacity = lb.img.style.opacity || "1";
    var dist = Math.min(window.innerWidth * 0.18, 140);
    var out = lb.img.animate(
      [{ transform: from, opacity: fromOpacity }, { transform: "translateX(" + (-delta * dist) + "px)", opacity: 0 }],
      { duration: fromSwipe ? 180 : 150, easing: "ease-in", fill: "forwards" }
    );
    out.onfinish = function () {
      lb.img.style.transform = "";
      lb.img.style.opacity = "";
      showCurrent();
      out.cancel();
      lb.img.animate(
        [{ transform: "translateX(" + (delta * dist) + "px)", opacity: 0 }, { transform: "none", opacity: 1 }],
        { duration: 420, easing: EASE_OUT }
      );
    };
  }

  function closeLightbox() {
    if (!lb.open || lb.closing) return;
    if (lb.cameFromGrid) {
      history.back(); // returns to the gallery URL; the hashchange closes the viewer
    } else {
      history.replaceState(null, "", viewUrl(view));
      hideLightbox();
    }
    lb.cameFromGrid = false;
  }

  lb.close.addEventListener("click", closeLightbox);
  lb.prev.addEventListener("click", function () { step(-1); });
  lb.next.addEventListener("click", function () { step(1); });
  lb.stage.addEventListener("click", function (e) { if (e.target === lb.stage) closeLightbox(); });
  window.addEventListener("resize", function () { if (lb.open) fitImage(); });

  document.addEventListener("keydown", function (e) {
    if (!lb.open || lb.closing) return;
    if (e.key === "Escape") { e.preventDefault(); closeLightbox(); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); step(-1); }
    else if (e.key === "ArrowRight") { e.preventDefault(); step(1); }
    else if (e.key === "Tab") {  // keep focus inside the viewer
      var focusable = [lb.close, lb.prev, lb.next].filter(function (b) { return !b.hidden; });
      var i = focusable.indexOf(document.activeElement);
      var next = e.shiftKey ? (i <= 0 ? focusable.length - 1 : i - 1) : (i + 1) % focusable.length;
      e.preventDefault();
      focusable[next].focus();
    }
  });

  // Touch: the photo follows your finger. Swipe sideways to move, pull down to close.
  var drag = null;

  function settle() {
    var from = lb.img.style.transform;
    lb.img.style.transform = "";
    if (from) lb.img.animate([{ transform: from }, { transform: "none" }], { duration: 380, easing: EASE_OUT });
    [lb.backdrop].concat(lb.chrome).forEach(function (n) {
      var o = n.style.opacity;
      n.style.opacity = "";
      if (o !== "") n.animate([{ opacity: o }, { opacity: 1 }], { duration: 300, easing: "ease-out" });
    });
  }

  lb.el.addEventListener("touchstart", function (e) {
    if (e.touches.length !== 1 || !lb.open || lb.closing) {
      if (drag && drag.axis && motion) settle();  // second finger: let pinch-zoom take over
      drag = null;
      return;
    }
    drag = { x: e.touches[0].clientX, y: e.touches[0].clientY, dx: 0, dy: 0, axis: null };
  }, { passive: true });

  lb.el.addEventListener("touchmove", function (e) {
    if (!drag || e.touches.length !== 1) return;
    drag.dx = e.touches[0].clientX - drag.x;
    drag.dy = e.touches[0].clientY - drag.y;
    if (!drag.axis) {
      if (Math.abs(drag.dx) < 8 && Math.abs(drag.dy) < 8) return;
      drag.axis = Math.abs(drag.dx) > Math.abs(drag.dy) ? "x" : "y";
      if (motion) cancelAnims([lb.img], false);
    }
    if (!motion) return;
    if (drag.axis === "x") {
      var dx = visible.length < 2 ? drag.dx * 0.3 : drag.dx;
      lb.img.style.transform = "translateX(" + dx + "px)";
    } else {
      var dy = Math.max(0, drag.dy);
      var s = 1 - Math.min(dy / 1400, 0.2);
      var w = lb.img.offsetWidth;
      var h = lb.img.offsetHeight;
      lb.img.style.transform = "translate(" + ((1 - s) * w / 2) + "px," + (dy + (1 - s) * h / 2) + "px) scale(" + s + ")";
      lb.backdrop.style.opacity = String(1 - Math.min(dy / 450, 0.9));
      setChromeOpacity(String(1 - Math.min(dy / 120, 1)));
    }
  }, { passive: true });

  lb.el.addEventListener("touchend", function () {
    if (!drag) return;
    var d = drag;
    drag = null;
    if (d.axis === "x" && Math.abs(d.dx) > 60 && visible.length > 1) step(d.dx < 0 ? 1 : -1, true);
    else if (d.axis === "y" && d.dy > 110) closeLightbox();
    else if (d.axis && motion) settle();
  }, { passive: true });

  lb.el.addEventListener("touchcancel", function () {
    if (drag && drag.axis && motion) settle();
    drag = null;
  }, { passive: true });

  // ----- Routing ------------------------------------------------------------ //
  function route(initial) {
    var target = parseHash();
    function after() {
      if (target.photo) {
        if (!lb.open) lb.cameFromGrid = !initial;
        openPhoto(target.photo);
      } else if (lb.open) {
        hideLightbox();
      }
    }
    if (target.view === view) { after(); return; }

    setView(target.view, initial, function () {
      var top = galleryTop();
      var home = location.hash === "" || location.hash === "#";
      if (initial) {
        // A link straight to a folder skips past the opening photo.
        if (hero && target.view !== "all") scrollToY(top, true);
      } else if (!target.photo && !home) {
        if (window.scrollY > top) scrollToY(top, true);  // content above was replaced: jump
        else scrollToY(top, false);                       // still on the hero: glide down
      }
      after();
    });
  }

  renderNav();
  setupHero();
  route(true);
  window.addEventListener("hashchange", function () { route(false); });
  loadSmoothScroll();
})();
