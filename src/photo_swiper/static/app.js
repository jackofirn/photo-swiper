// Photo Swiper. Swipes are sent one at a time in the order they were made, so Undo always takes back the last one.
"use strict";
const $ = (id) => document.getElementById(id);
const trash = document.body.dataset.trash;
let line = Promise.resolve(), sayTimer;

function say(text, bad) {
  const el = $("say");
  el.textContent = text;
  el.classList.toggle("bad", !!bad);
  el.hidden = false;
  clearTimeout(sayTimer);
  sayTimer = setTimeout(() => { el.hidden = true; }, 6000);
}
async function call(path, body) {
  let r;
  try {
    r = await fetch(path, body && {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  } catch { throw new Error("Can't reach the app. Is it still running?"); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "That didn't work. Try again.");
  if (j.counts) for (const el of document.querySelectorAll("[data-count]")) el.textContent = j.counts[el.dataset.count] || "";
  return j;
}
const queue = (fn) => { line = line.then(fn).catch((e) => say(e.message, true)); return line; };
function make(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text) el.textContent = text;
  return el;
}
const count = (n) => n.toLocaleString() + (n === 1 ? " photo" : " photos");
const address = (p, size) => `/photo/${p.id}?v=${encodeURIComponent(p.v)}&size=${size}`;

function swipePage() {
  const box = $("deck");
  let deck = [], none = false, ended = false, loading = false;

  function card(p) {
    if (p.el) return p.el;
    const el = p.el = make("div", "card"), img = new Image(), about = make("div", "about", p.name);
    img.alt = `${p.name}, ${p.date}`;
    img.draggable = false;
    img.onerror = async () => {
      let why = "This picture can't be shown.";
      try { why = (await (await fetch(img.src)).json()).detail || why; } catch {}
      if (img.parentNode) img.replaceWith(make("p", "message", why));
    };
    img.src = address(p, "full");
    about.append(make("small", "", [p.folder, p.date, p.info].filter(Boolean).join(" · ")));
    p.yes = make("b", "stamp keep", "KEEP");
    p.no = make("b", "stamp remove", "REMOVE");
    p.yes.ariaHidden = p.no.ariaHidden = "true";
    el.append(img, about, p.yes, p.no);
    let x0 = null, dx = 0;
    el.onpointerdown = (e) => {
      if (deck[0] !== p || !e.isPrimary) return;
      x0 = e.clientX; dx = 0;
      el.classList.remove("settle");
      el.setPointerCapture(e.pointerId);
    };
    el.onpointermove = (e) => { if (x0 !== null && e.isPrimary) { dx = e.clientX - x0; place(p, dx); } };
    el.onpointerup = el.onpointercancel = (e) => {
      if (x0 === null) return;
      x0 = null;
      if (e.type === "pointerup" && Math.abs(dx) > Math.min(110, el.offsetWidth * 0.3)) decide(dx < 0 ? "remove" : "keep");
      else { el.classList.add("settle"); place(p, 0); }
    };
    return el;
  }
  function place(p, dx) {
    p.el.style.transform = dx ? `translateX(${dx}px) rotate(${dx / 20}deg)` : "";
    p.yes.style.opacity = Math.max(0, Math.min(1, dx / 90));
    p.no.style.opacity = Math.max(0, Math.min(1, -dx / 90));
  }
  function draw() {
    const shown = deck.slice(0, 2).map(card);
    for (const el of [...box.children]) if (!shown.includes(el) && !el.classList.contains("fly")) el.remove();
    if (!shown.length) box.append(make("p", "message", none ? "No photos were found in this folder. Stop the program and start it again with another folder." : ended ? "That's every photo. Review what you removed, or undo a swipe." : "Loading…"));
    if (shown[1]) box.prepend(shown[1]);
    if (shown[0] && shown[0].parentNode !== box) box.append(shown[0]);
    deck.slice(2, 4).forEach(card);                     // the next two are already loading
    $("keep").disabled = $("remove").disabled = !deck.length;
    if (deck.length < 6 && !ended) more();
  }
  function progress(j) {
    const c = j.counts, other = j.skipped ? Object.values(j.skipped).reduce((a, b) => a + b, 0) : 0;
    $("progress").textContent = j.error || `${count(c.open)} left, ${c.kept.toLocaleString()} kept` +
      (j.scanning ? ". Still reading the library…" : other ? `. ${count(other)} or other files not shown` : "");
  }
  function more() {
    if (loading) return;
    loading = true;
    queue(async () => {
      try {
        const j = await call("/api/deck?have=" + deck.map((p) => p.id).join());
        deck.push(...j.photos);
        ended = !j.photos.length && !j.scanning;
        none = ended && !Object.values(j.counts).some(Boolean);
        progress(j);
        loading = false;
        if (j.photos.length || ended) draw();
        else setTimeout(() => { if (!deck.length) draw(); }, 1000);       // still scanning
      } catch (e) {
        loading = false;
        if (!deck.length) { box.replaceChildren(make("p", "message", e.message)); } else throw e;
      }
    });
  }
  function decide(decision) {
    const p = deck.shift();
    if (!p) return;
    const el = card(p);
    el.classList.remove("settle");
    void el.offsetWidth;
    el.classList.add("fly");
    place(p, (decision === "remove" ? -1.4 : 1.4) * box.offsetWidth);
    setTimeout(() => el.remove(), 260);
    p.el = null;                                        // it gets a fresh card if it comes back
    draw();
    queue(async () => {
      try { progress(await call("/api/swipe", {id: p.id, v: p.v, decision})); } catch (e) {
        ended = false;                                  // ask for it again, as it is now
        draw();
        throw e;
      }
    });
  }
  function undo() {
    queue(async () => {
      const j = await call("/api/undo", {});
      progress(j);
      if (!j.photo) return say("Nothing to undo.");
      deck = deck.filter((p) => p.id !== j.photo.id);
      deck.unshift(j.photo);
      draw();
      if (j.photo.restored) say(`Moved back from ${trash}.`);
    });
  }
  $("keep").onclick = () => decide("keep");
  $("remove").onclick = () => decide("remove");
  $("undo").onclick = undo;
  $("scan").onclick = () => {
    queue(() => call("/api/scan", {}));
    ended = false;
    more();
  };
  document.addEventListener("keydown", (e) => {
    if (e.repeat || e.metaKey || e.altKey) return;
    if (e.key === "ArrowLeft") decide("remove");
    else if (e.key === "ArrowRight") decide("keep");
    else if (e.key.toLowerCase() === "z") undo();
  });
  draw();
}

function gridPage(path, empty, about, tap) {
  let photos = [];
  async function load() {
    photos = (await call(path)).photos;
    $("grid").replaceChildren(...photos.map((p) => {
      const b = make("button"), img = new Image();
      img.loading = "lazy";
      img.alt = "";
      img.onerror = () => img.remove();
      img.src = address(p, "small");
      b.append(img, make("span", "", about(p)));
      b.onclick = () => { b.disabled = true; queue(() => tap(p).finally(load)); };
      return b;
    }));
    if (!photos.length) $("grid").append(make("p", "", empty));
    for (const id of ["move", "restore-all"]) if ($(id)) $(id).disabled = !photos.length;
    if ($("move")) $("move").textContent = `Move ${count(photos.length)} to trash`;
  }
  queue(load);
  // in parts, so a long list shows progress and a problem stops only the rest
  async function inParts(list, send) {
    let done = 0;
    const skipped = [];
    try {
      for (let i = 0; i < list.length; i += 100) {
        const j = await send(list.slice(i, i + 100));
        done += j.moved ?? j.restored;
        skipped.push(...j.skipped);
        say(`${done} of ${list.length}…`);
      }
    } finally { await load(); }
    say(count(done) + (path === "/api/queue" ? " moved to " + trash : " moved back") + "." +
      (skipped.length ? ` ${skipped.length} left alone: ${skipped[0].reason}` : ""), skipped.length);
  }
  return {photos: () => photos, inParts};
}

function reviewPage() {
  const grid = gridPage("/api/queue", "Nothing to review. Photos you swipe left show up here.",
    (p) => p.uncertain ? "May already be in the trash. Tap to restore." : `Keep ${p.name}`,
    (p) => p.uncertain ? call("/api/restore", {ids: [p.id]}).then((j) => { if (j.skipped.length) throw new Error(j.skipped[0].reason); })
      : call("/api/swipe", {id: p.id, v: p.v, decision: "keep"}));
  let confirmed = [];
  $("move").onclick = () => {
    confirmed = grid.photos().map((p) => ({id: p.id, v: p.v}));       // exactly what is on the screen now
    $("confirm-text").textContent = `Move ${count(confirmed.length)} to ${trash}? You can move them back.`;
    $("confirm").showModal();
  };
  $("no").onclick = () => $("confirm").close();
  $("yes").onclick = () => {
    $("confirm").close();
    $("move").disabled = true;
    queue(() => grid.inParts(confirmed, (photos) => call("/api/move", {confirmed: true, photos})));
  };
}

function removedPage() {
  const back = async (ids) => {
    const j = await call("/api/restore", {ids});
    if (j.skipped.length && ids.length === 1) throw new Error(j.skipped[0].reason);
    return j;
  };
  const grid = gridPage("/api/removed", "Nothing has been removed.",
    (p) => p.there ? `Restore ${p.name}` : `${p.name}: no longer in the trash`, (p) => back([p.id]));
  $("restore-all").onclick = () => {
    $("restore-all").disabled = true;
    queue(() => grid.inParts(grid.photos().map((p) => p.id), (ids) => call("/api/restore", {ids})));
  };
}

function googlePage() {
  async function look() {
    try {
      const b = (await call("/api/status")).bridge;
      $("bridge").textContent = b.connected ? "Connected. Leave the Google Photos tab open and go to Swipe."
        : b.signed_out ? "The tab is there, but not signed in to Google Photos." : "Waiting for the Google Photos tab.";
    } catch (e) { $("bridge").textContent = e.message; }
    setTimeout(look, 3000);
  }
  look();
}

({swipe: swipePage, review: reviewPage, removed: removedPage, google: googlePage})[document.body.dataset.page]();
