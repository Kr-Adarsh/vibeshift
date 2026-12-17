"use strict";
const $ = (id) => document.getElementById(id);
const show = (id, on) => {
  $(id).hidden = !on;
};
const txt = (id, s) => {
  $(id).textContent = s;
};
const node = (tag, content = "", cls = "") => {
  const el = document.createElement(tag);
  el.textContent = content;
  el.className = cls;
  return el;
};

// The setup guide is independent of the account and transfer session.
const guide = $("guide");
const guideSteps = [...guide.querySelectorAll(".guide-step")];
let guideIndex = 0;
function loadGuideImages(container) {
  for (const img of container.querySelectorAll("img[data-src]")) {
    // Images inside collapsed help sections load only when expanded.
    if (img.closest("details") && !img.closest("details").open) continue;
    img.src = img.dataset.src;
    img.removeAttribute("data-src");
  }
}
function showGuideStep(index, focus = false) {
  guideIndex = index;
  guideSteps.forEach((step, i) => { step.hidden = i !== index; });
  txt("guide-position", `Step ${index + 1} of ${guideSteps.length}`);
  $("guide-prev").disabled = index === 0;
  txt("guide-next", index === guideSteps.length - 1 ? "Got it" : "Next →");
  loadGuideImages(guideSteps[index]);
  guide.scrollTop = 0;
  if (focus) guideSteps[index].querySelector("h3").focus({ preventScroll: true });
}
$("guide-open").onclick = () => {
  showGuideStep(0);
  guide.showModal();
};
$("guide-close").onclick = () => guide.close();
$("guide-prev").onclick = () => showGuideStep(guideIndex - 1, true);
$("guide-next").onclick = () => {
  if (guideIndex === guideSteps.length - 1) guide.close();
  else showGuideStep(guideIndex + 1, true);
};
for (const help of guide.querySelectorAll("details")) {
  help.addEventListener("toggle", () => {
    if (help.open) loadGuideImages(help);
  });
}

if (location.hash) {
  sessionStorage.setItem("access", location.hash.slice(1));
  history.replaceState(null, "", location.pathname);
}
const demoPage = /^\/demo\/?$/.test(location.pathname);
const labels = {
  mix: "Current vibe playlists",
  owned: "Your playlists",
  likes: "Liked Songs",
  artists: "Followed artists",
  albums: "Saved albums",
  follows: "Followed playlists",
  top: "Other top artists",
};
let state,
  plan,
  timer,
  pendingRole,
  actionPending = false,
  selected = new Set(),
  groups = {},
  serial = 0;
function error(msg) {
  txt("error", msg || "");
  show("error", !!msg);
  if (msg) $("error").scrollIntoView({ block: "nearest" });
}
async function api(path, data = {}) {
  const res = await fetch((demoPage ? "/demo/" : "/") + path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Session": sessionStorage.getItem("access") || "",
    },
    body: JSON.stringify(data),
  }).catch(() => {
    const err = Error("Connection lost. Keep the Python process running while VibeShift checks the current session.");
    err.status = 0;
    throw err;
  });
  let obj;
  try {
    obj = await res.json();
  } catch {
    const err = Error("The app response was interrupted. Keep the Python process running while VibeShift checks the current session.");
    err.status = res.ok ? 0 : res.status;
    throw err;
  }
  if (!res.ok) {
    const err = Error(obj.error || "Request failed. Please try again.");
    err.status = res.status;
    throw err;
  }
  return obj;
}
const bind = (id, fn) => {
  $(id).onclick = async () => {
    if (actionPending) return;
    actionPending = true;
    try {
      error("");
      await fn();
    } catch (e) {
      error(e.message);
      // Check the outcome of an interrupted command; never replay its writes.
      if (e.status === 0 || e.status >= 500) poll(true);
    } finally {
      actionPending = false;
    }
  };
};
async function copy(id, value) {
  await navigator.clipboard.writeText(value);
  const old = $(id).textContent;
  txt(id, "Copied");
  setTimeout(() => txt(id, old), 1600);
}
bind("copy", () => copy("copy", $("uri").value));
bind("copylogin", () => copy("copylogin", $("login").href));
for (const role of ["source", "destination"]) {
  bind(role, async () => {
    clearTimeout(timer);
    serial++;
    const { url } = await api("login", { client: $("client").value, role });
    pendingRole = role;
    $("login").href = url;
    show("loginLink", true);
    if (role === "source") window.open(url, "_blank", "noopener,noreferrer");
    else $("loginLink").scrollIntoView({ block: "nearest" });
    poll();
  });
}
bind("reset", async () => {
  pendingRole = null;
  plan = null;
  selected.clear();
  groups = {};
  $("groups").replaceChildren();
  $("report").replaceChildren();
  $("notes").replaceChildren();
  $("breakdown").replaceChildren();
  txt("confirmTitle", "");
  txt("summary", "");
  $("login").removeAttribute("href");
  $("client").value = "";
  await update("reset");
  if (demoPage) location.replace("/");
});
bind("demo", () => {
  location.assign("/demo");
});
bind("scan", () => update("scan"));
bind("vibe", () => choose((a) => a.group === "mix"));
bind("full", () => choose((a) => !["mix", "top"].includes(a.group)));
bind("none", () => choose(() => false));
bind("back", () => $("confirm").close());
bind("review", () => {
  const to = state.accounts.destination;
  txt(
    "confirmTitle",
    state.demo
      ? "Run this simulation?"
      : "Copy to " + to.name + " (" + to.id + ")?",
  );
  $("breakdown").replaceChildren();
  for (const [id, g] of Object.entries(groups)) {
    const n = g.items.filter((a) => selected.has(a.key)).length;
    if (n)
      $("breakdown").append(node("div", labels[id] + " · " + n, "reportItem"));
  }
  $("confirm").querySelector("p").textContent = state.demo
    ? "Sample accounts only. No Spotify data will change."
    : "New playlists are private. Selected saves and follows take effect immediately. No automatic undo.";
  txt("submit", state.demo ? "Simulate copy" : "Confirm transfer");
  $("confirm").showModal();
});
bind("submit", async () => {
  $("confirm").close();
  await update("apply", {
    plan: plan.key,
    keys: [...selected],
    to: state.accounts.destination.id,
  });
});

function choose(predicate) {
  selected = new Set(plan.actions.filter(predicate).map((a) => a.key));
  refresh();
}
function refresh() {
  let lists = 0,
    items = 0;
  for (const [id, g] of Object.entries(groups)) {
    const n = g.items.reduce((v, a) => v + Number(selected.has(a.key)), 0);
    if (id === "mix" || id === "owned") lists += n;
    else items += n;
    g.toggle.indeterminate = n > 0 && n < g.items.length;
    g.toggle.checked = n === g.items.length;
    g.count.textContent = n + " / " + g.items.length;
    for (const [key, box] of g.boxes) box.checked = selected.has(key);
  }
  txt(
    "selection",
    lists +
      " playlist" +
      (lists === 1 ? "" : "s") +
      " · " +
      items +
      " saves & follows",
  );
  $("review").disabled = !selected.size;
}
function build() {
  groups = {};
  $("groups").replaceChildren();
  txt(
    "summary",
    plan.skipped +
      " already matched. " +
      (plan.actions.length
        ? "Only checked items will be copied. New playlists are private."
        : "No new items available."),
  );
  $("notes").replaceChildren(...plan.notes.map((s) => node("p", s)));
  for (const [id, name] of Object.entries(labels)) {
    const items = plan.actions.filter((a) => a.group === id);
    if (id === "likes" || id === "albums") items.reverse();
    if (!items.length) continue;
    const block = node("details"),
      head = node("summary"),
      toggle = node("input"),
      count = node("small");
    toggle.type = "checkbox";
    toggle.setAttribute("aria-label", "All " + name);
    head.append(toggle, node("span", name), count);
    block.append(head);
    const g = (groups[id] = { items, toggle, count, boxes: new Map() });
    toggle.onchange = () => {
      for (const a of items)
        toggle.checked ? selected.add(a.key) : selected.delete(a.key);
      refresh();
    };
    let shown = 0;
    function more() {
      const end = Math.min(items.length, shown + 100);
      for (; shown < end; shown++) {
        const a = items[shown],
          row = node("label", "", "row"),
          box = node("input"),
          title = node("span", a.name);
        box.type = "checkbox";
        box.checked = selected.has(a.key);
        if (a.detail) title.append(node("small", a.detail));
        g.boxes.set(a.key, box);
        box.onchange = () => {
          box.checked ? selected.add(a.key) : selected.delete(a.key);
          refresh();
        };
        row.append(box, title);
        if (["owned", "mix"].includes(id))
          row.append(node("b", a.count + " tracks"));
        block.append(row);
        if (a.songs.length) {
          const songs = node("div", "", "songs"),
            button = node("button", "View tracks"),
            list = node("ol");
          list.hidden = true;
          button.onclick = () => {
            if (!list.children.length)
              list.append(...a.songs.map((t) => node("li", t)));
            list.hidden = !list.hidden;
            button.textContent = list.hidden ? "View tracks" : "Hide tracks";
          };
          songs.append(button, list);
          block.append(songs);
        }
      }
      if (shown < items.length) {
        const next = node("button", "Show more");
        next.onclick = () => {
          next.remove();
          more();
        };
        block.append(next);
      }
    }
    block.ontoggle = () => {
      if (block.open && !shown) more();
    };
    block.open = id === "mix" || id === "owned";
    $("groups").append(block);
  }
  choose((a) => a.group === "mix");
}
function results(s) {
  const list = $("report");
  list.replaceChildren();
  const totals = {};
  let tracks = 0;
  for (const entry of s.report) {
    if (entry.id) {
      const line = node("div", "", "reportItem");
      const link = node(s.demo ? "span" : "a", entry.name);
      if (!s.demo) {
        link.href =
          "https://open.spotify.com/playlist/" + encodeURIComponent(entry.id);
        link.target = "_blank";
        link.rel = "noreferrer";
      }
      line.append(link, " · " + entry.count + " tracks");
      list.append(line);
      tracks += entry.count;
    } else totals[entry.group] = (totals[entry.group] || 0) + entry.count;
  }
  for (const [id, n] of Object.entries(totals))
    list.append(node("div", labels[id] + " · " + n, "reportItem"));
  txt(
    "outcome",
    s.phase === "failed"
      ? "STOPPED · VERIFIED CHANGES ONLY"
      : s.demo
        ? "DEMO COMPLETE"
        : "TRANSFER COMPLETE",
  );
  txt(
    "result",
    tracks +
      " playlist tracks · " +
      Object.values(totals).reduce((a, b) => a + b, 0) +
      " saves & follows",
  );
  txt(
    "after",
    s.demo
      ? "Nothing was written to Spotify. Rescan to check duplicates or exit the demo to connect real accounts."
      : "Open a playlist above to listen. Spotify will learn from your activity over time.",
  );
}

function poll(recovering = false) {
  clearTimeout(timer);
  timer = setTimeout(
    () => update("status").catch((e) => {
      error(e.message);
      if ((!e.status || e.status >= 500) &&
          (recovering || pendingRole || ["scanning", "copying"].includes(state?.phase))) poll(recovering);
    }),
    850,
  );
}
async function update(path, data) {
  clearTimeout(timer);
  const ticket = ++serial;
  const s = await api(path, data);
  if (ticket !== serial) return null;
  state = s;
  pendingRole = s.pending_role || null;
  const busy = ["scanning", "copying"].includes(s.phase);
  const both = s.accounts.source && s.accounts.destination;
  error(s.error);
  if (s.error || s.accounts[pendingRole]) {
    pendingRole = null;
    $("login").removeAttribute("href");
  }
  txt("mode", s.demo ? "Offline demo" : "Local session");
  txt("reset", s.demo ? "Exit demo" : "Disconnect");
  show("reset", !!s.client || s.demo);
  $("reset").disabled = busy;
  show("intro", !both);
  show("demo", !Object.keys(s.accounts).length);
  $("client").disabled = !!s.client;
  if (s.client) $("client").value = s.client;
  for (const [role, id] of [
    ["source", "from"],
    ["destination", "to"],
  ]) {
    const account = s.accounts[role];
    const src = role === "source";
    txt(
      id,
      account
        ? account.name
        : src
          ? "Your current account"
          : "Your other account",
    );
    txt(
      id + "Id",
      account
        ? account.id + (src ? " · Read only" : " · Receives music")
        : src
          ? "Read only · Nothing changes here."
          : "Receives your selected music.",
    );
    show(role, !account);
  }
  show("loginfo", !both);
  show("loginLink", pendingRole && !both && $("login").hasAttribute("href"));
  show("scan", both && !busy);
  txt("scan", s.phase === "connect" ? "Preview transfer →" : "Scan again");
  show("busy", busy);
  txt("step", s.phase === "copying" ? "TRANSFERRING" : "SCANNING");
  if ($("progress").textContent !== s.progress) txt("progress", s.progress);
  show("done", s.phase === "done" || s.phase === "failed");
  if (s.phase !== "preview") $("confirm").close();
  if (!$("done").hidden) results(s);
  show("preview", s.phase === "preview");
  if (s.phase === "preview") {
    const nextPlan = await api("plan");
    if (ticket !== serial) return null;
    if (plan?.key !== nextPlan.key) {
      $("confirm").close();
      plan = nextPlan;
      build();
    }
  } else plan = null;
  if (busy || pendingRole) poll();
  if (path !== "status" && (busy || both)) window.scrollTo(0, 0);
  return s;
}
async function start() {
  const s = await update("status");
  if (s && demoPage && !s.demo) {
    await update("demo");
  }
}
window.addEventListener("pagehide", () => {
  clearTimeout(timer);
  serial++;
  actionPending = false;
  $("confirm").close();
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) start().catch((e) => error(e.message));
});
start().catch((e) => error(e.message));
