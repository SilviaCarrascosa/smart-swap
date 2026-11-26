import { auth } from "./auth.js";
import { api, ApiError } from "./api.js";

const cfg = window.SMART_SWAP_CONFIG;
const $ = (sel, root = document) => root.querySelector(sel);
const main = $("#main");

const GOALS = {
  less_sugar: { label: "Less sugar", nutrient: "sugars", unit: "g" },
  less_calories: { label: "Fewer calories", nutrient: "energy_kcal", unit: "kcal" },
  more_protein: { label: "More protein", nutrient: "proteins", unit: "g" },
  less_fat: { label: "Less fat", nutrient: "fat", unit: "g" },
  less_saturated_fat: { label: "Less saturated fat", nutrient: "saturated_fat", unit: "g" },
  less_salt: { label: "Less salt", nutrient: "salt", unit: "g" },
  more_fiber: { label: "More fibre", nutrient: "fiber", unit: "g" },
};
const NUTRIENTS = [
  ["energy_kcal", "Energy", "kcal"], ["sugars", "Sugars", "g"], ["fat", "Fat", "g"], ["saturated_fat", "Saturated fat", "g"],
  ["salt", "Salt", "g"], ["proteins", "Protein", "g"], ["fiber", "Fibre", "g"],
];
const ALLERGENS = {
  "en:gluten": "Gluten", "en:milk": "Milk", "en:eggs": "Eggs", "en:nuts": "Tree nuts", "en:peanuts": "Peanuts",
  "en:soybeans": "Soy", "en:fish": "Fish", "en:crustaceans": "Shellfish", "en:sesame-seeds": "Sesame",
};

let profile = null;
let renderSeq = 0;

// ------------------------------------------------------------------ helpers
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const fmt = (v) => (v == null ? "–" : v >= 100 ? Math.round(v) : Math.round(v * 10) / 10);
const safeImg = (url) => (/^https:\/\/(images|static)\.openfoodfacts\.org\/|^https:\/\/www\.themealdb\.com\/|^https:\/\/(img\.)?spoonacular\.com\//.test(url || "") ? url : "");

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.remove("show"), 2600);
}

function thumb(p, cls = "thumb") {
  const url = safeImg(p.image_url);
  if (url) return `<img class="${cls}" src="${esc(url)}" alt="" loading="lazy" />`;
  return `<div class="${cls} ph" aria-hidden="true">${esc((p.name || "?").trim()[0] || "?")}</div>`;
}
const nsBadge = (g) => `<span class="ns ns-${g || "x"}" title="Nutri-Score ${g ? g.toUpperCase() : "unknown"}">${g ? g.toUpperCase() : "?"}</span>`;

function clone(id) {
  return document.getElementById(id).content.cloneNode(true);
}

// ------------------------------------------------------------------ routing
const routes = { swap: viewSwap, top: viewTop, history: viewHistory, profile: viewProfile, recipes: viewRecipes };

async function render() {
  const session = auth.current();
  $(".topbar").hidden = !session;
  $("#demo-banner").hidden = !cfg.demo;
  if (!session) return viewAuth();
  const route = (location.hash.replace(/^#\//, "") || "swap").split("?")[0];
  document.querySelectorAll(".nav a").forEach((a) => (a.dataset.route === route ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  const mine = ++renderSeq;
  try {
    if (!profile) profile = await api.profile();
    if (mine !== renderSeq) return; // a newer navigation started meanwhile
    main.innerHTML = "";
    await (routes[route] || viewSwap)();
  } catch (err) {
    handleError(err);
  }
}

function handleError(err) {
  if (err instanceof ApiError && err.status === 401) {
    auth.signOut();
    profile = null;
    toast("Your session has ended. Sign in again.");
    return render();
  }
  console.error(err);
  toast(err.message || "Something went wrong.");
}

// ------------------------------------------------------------------ auth
function viewAuth() {
  main.innerHTML = "";
  main.append(clone("tpl-auth"));
  const form = $("#auth-form");
  let mode = "signin";
  const setMode = (m) => {
    mode = m;
    form.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.mode === m));
    $(".code", form).hidden = m !== "confirm";
    $(".pw", form).hidden = m === "confirm";
    $(".tabs", form).hidden = m === "confirm";
    $("#auth-resend").hidden = m !== "confirm";
    $("#auth-submit").textContent = { signin: "Sign in", signup: "Create account", confirm: "Confirm email" }[m];
    form.password.autocomplete = m === "signup" ? "new-password" : "current-password";
    $("#auth-hint").textContent =
      m === "signup" ? "Use at least 8 characters with an uppercase letter, a lowercase letter and a number." :
      m === "confirm" ? `We sent a 6-digit code to ${form.email.value}. It can take a minute to arrive.` :
      cfg.demo ? "Demo mode: any email and password will sign you in." : "";
    $("#auth-error").textContent = "";
  };
  form.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  $("#pw-toggle").addEventListener("click", (e) => {
    const shown = form.password.type === "text";
    form.password.type = shown ? "password" : "text";
    e.target.textContent = shown ? "Show" : "Hide";
    e.target.setAttribute("aria-pressed", String(!shown));
    e.target.setAttribute("aria-label", shown ? "Show password" : "Hide password");
  });
  $("#auth-resend").addEventListener("click", async () => {
    try { await auth.resend(form.email.value); toast("New code sent"); } catch (e) { $("#auth-error").textContent = e.message; }
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = form.email.value.trim(), password = form.password.value;
    const btn = $("#auth-submit");
    btn.disabled = true;
    $("#auth-error").textContent = "";
    try {
      if (!email.includes("@")) throw new Error("Enter the email you signed up with.");
      if (mode === "signup") {
        await auth.signUp(email, password);
        if (!cfg.demo) return setMode("confirm");
        await auth.signIn(email, password);
      } else if (mode === "confirm") {
        await auth.confirm(email, form.code.value);
        await auth.signIn(email, password);
        toast("Email confirmed. Welcome to Smart Swap!");
      } else {
        await auth.signIn(email, password);
      }
      if (location.hash === "#/swap") render();
      else location.hash = "#/swap"; // hashchange renders
    } catch (err) {
      if (err.code === "UserNotConfirmedException") { await auth.resend(email).catch(() => {}); setMode("confirm"); }
      $("#auth-error").textContent = err.message;
    } finally {
      btn.disabled = false;
    }
  });
  setMode("signin");
}

$("#signout").addEventListener("click", () => {
  auth.signOut();
  profile = null;
  location.hash = "";
  render();
});

// ------------------------------------------------------------------ swap
function goalChips(container, selected, name = "goal") {
  container.insertAdjacentHTML(
    "beforeend",
    Object.entries(GOALS)
      .map(([k, g]) => `<label class="chip"><input type="checkbox" name="${name}" value="${k}" ${selected.includes(k) ? "checked" : ""} /><span>${g.label}</span></label>`)
      .join("")
  );
}

async function viewSwap() {
  main.append(clone("tpl-swap"));
  const form = $("#search-form");
  goalChips($("#goals"), profile.goals || ["less_sugar"]);
  $("#diet").innerHTML = `
    <label><input type="checkbox" name="vegetarian" ${profile.diet?.vegetarian ? "checked" : ""}/> Vegetarian only</label>
    <label><input type="checkbox" name="vegan" ${profile.diet?.vegan ? "checked" : ""}/> Vegan only</label>
    <label><input type="checkbox" name="show_recipes" ${profile.show_recipes !== false ? "checked" : ""}/> Show homemade recipes</label>
    ${profile.allergens?.length ? `<span>Avoiding: ${profile.allergens.map((a) => esc(ALLERGENS[a] || a)).join(", ")}</span>` : ""}`;

  const overrides = () => ({
    goals: [...form.querySelectorAll('input[name="goal"]:checked')].map((i) => i.value),
    diet: { vegan: form.vegan.checked, vegetarian: form.vegetarian.checked },
    show_recipes: form.show_recipes.checked,
  });
  const run = (body) => search({ ...body, overrides: overrides() });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = form.q.value.trim();
    if (!q) { form.q.focus(); return toast("Type a product, for example “chocolate cereal”."); }
    if (!overrides().goals.length) return toast("Choose at least one thing to improve.");
    run(/^\d{8,14}$/.test(q) ? { barcode: q } : { query: q });
  });
  const handleImage = async (file) => {
    loading("Reading the photo…");
    try {
      const barcode = await readBarcode(file);
      if (barcode) { form.q.value = barcode; return run({ barcode }); }
      const { imageKey } = await api.upload(await shrink(file));
      run({ imageKey });
    } catch (err) {
      $("#results").innerHTML = "";
      handleError(err);
    }
  };
  $("#photo").addEventListener("change", (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (file) handleImage(file);
  });
  $("#camera-btn").addEventListener("click", () =>
    openCamera({
      onBarcode: (barcode) => { form.q.value = barcode; run({ barcode }); },
      onPhoto: handleImage,
    })
  );

  const q = new URLSearchParams(location.hash.split("?")[1] || "").get("q");
  if (q) { form.q.value = q; run(/^\d{8,14}$/.test(q) ? { barcode: q } : { query: q }); }
  else form.q.focus({ preventScroll: true });
}

// ------------------------------------------------------------------ camera
// Live camera with getUserMedia (needs HTTPS). While the preview runs we try to
// read a barcode every 400 ms; "Take photo" sends the frame for recognition.
async function openCamera({ onBarcode, onPhoto }) {
  if (!navigator.mediaDevices?.getUserMedia || !window.isSecureContext) {
    // No camera API (HTTP page or old browser): the phone's camera app via file input
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "image/*";
    input.capture = "environment";
    input.onchange = () => input.files[0] && onPhoto(input.files[0]);
    input.click();
    return;
  }
  const dialog = $("#camera"), video = $("#camera-video"), hint = $("#camera-hint");
  let stream, timer, done = false;
  const close = () => {
    done = true;
    clearInterval(timer);
    stream?.getTracks().forEach((t) => t.stop());
    video.srcObject = null;
    if (dialog.open) dialog.close();
  };
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } }, audio: false });
  } catch (err) {
    toast(err.name === "NotAllowedError" ? "Camera access was blocked. Allow it in the browser settings, or upload a photo." : "No camera found. Upload a photo instead.");
    return;
  }
  video.srcObject = stream;
  hint.textContent = "Point at the barcode or the front of the package.";
  dialog.showModal();
  dialog.addEventListener("close", close, { once: true });
  $("#camera-cancel").onclick = close;

  if ("BarcodeDetector" in window) {
    const detector = new window.BarcodeDetector({ formats: ["ean_13", "ean_8", "upc_a", "upc_e"] });
    timer = setInterval(async () => {
      if (done || video.readyState < 2) return;
      try {
        const [code] = await detector.detect(video);
        if (code && !done) { close(); toast(`Barcode ${code.rawValue} found`); onBarcode(code.rawValue); }
      } catch { /* keep trying */ }
    }, 400);
  }

  $("#camera-shoot").onclick = () => {
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    close();
    canvas.toBlob((b) => b && onPhoto(new File([b], "camera.jpg", { type: "image/jpeg" })), "image/jpeg", 0.9);
  };
}

async function readBarcode(file) {
  // Chrome/Android: decode the barcode on the device, no upload needed
  if (!("BarcodeDetector" in window)) return "";
  try {
    const bmp = await createImageBitmap(file);
    const codes = await new window.BarcodeDetector({ formats: ["ean_13", "ean_8", "upc_a", "upc_e"] }).detect(bmp);
    return codes[0]?.rawValue || "";
  } catch { return ""; }
}

async function shrink(file, max = 1280) {
  // Resize before upload: faster on mobile data and cheaper to store/analyse
  try {
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, max / Math.max(bmp.width, bmp.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bmp.width * scale);
    canvas.height = Math.round(bmp.height * scale);
    canvas.getContext("2d").drawImage(bmp, 0, 0, canvas.width, canvas.height);
    return await new Promise((res) => canvas.toBlob((b) => res(new File([b], "photo.jpg", { type: "image/jpeg" })), "image/jpeg", 0.85));
  } catch { return file; }
}

function loading(msg) {
  $("#results").innerHTML = `<div class="loading"><div class="spinner" aria-hidden="true"></div><p>${esc(msg)}</p></div>`;
}

async function search(body) {
  loading("Comparing similar products and their nutrition…");
  $("#go").disabled = true;
  try {
    const res = await api.swap(body);
    renderResults(res);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      $("#results").innerHTML = `<div class="empty"><h2>No match for that product</h2><p>${esc(err.message)}</p></div>`;
    } else {
      $("#results").innerHTML = "";
      handleError(err);
    }
  } finally {
    $("#go").disabled = false;
  }
}

function scaleRows(original, alt) {
  const o = original.nutriments || {}, a = alt.product.nutriments || {};
  return Object.keys(alt.changes)
    .map((goal) => {
      const g = GOALS[goal];
      const ov = o[g.nutrient], av = a[g.nutrient];
      if (ov == null || av == null) return `<div class="scale-row"><span class="scale-name">${g.label}</span><span class="hint">No data for this product</span><span></span></div>`;
      const top = Math.max(ov, av, 0.0001);
      const pct = ov ? Math.round(((av - ov) / ov) * 100) : 0;
      const good = goal.startsWith("less") ? av <= ov : av >= ov;
      const label = `${pct > 0 ? "+" : pct < 0 ? "−" : ""}${Math.abs(pct)}%`;
      return `<div class="scale-row" role="img" aria-label="${g.label}: ${fmt(av)} ${g.unit} instead of ${fmt(ov)} ${g.unit} per 100 grams">
        <span class="scale-name">${{ energy_kcal: "Calories", sugars: "Sugar", proteins: "Protein", fat: "Fat", saturated_fat: "Saturated fat", salt: "Salt", fiber: "Fibre" }[g.nutrient]}</span>
        <div class="bars">
          <div class="bar before" style="width:${(ov / top) * 100}%"></div>
          <div class="bar after ${good ? "" : "worse"}" style="width:${Math.max((av / top) * 100, 1.5)}%"></div>
        </div>
        <span class="delta ${good ? "" : "worse"}">${label}</span>
        <div class="scale-vals"><span>${fmt(ov)} → ${fmt(av)} ${g.unit} per 100 g</span></div>
      </div>`;
    })
    .join("");
}

function stars(original, alt) {
  const mine = alt.my_rating || 0;
  return `<div class="stars" role="radiogroup" aria-label="Rate this swap">${[1, 2, 3, 4, 5]
    .map((n) => `<button type="button" role="radio" aria-checked="${n === mine}" aria-label="${n} star${n > 1 ? "s" : ""}" data-stars="${n}" data-orig="${esc(original.barcode)}" data-alt="${esc(alt.product.barcode)}" class="${n <= mine ? "on" : ""}">★</button>`)
    .join("")}</div>`;
}

function recipeSource(r) {
  const label = { spoonacular: "Spoonacular", themealdb: "TheMealDB" }[r.source] || "";
  if (!label) return "";
  const link = /^https:\/\//.test(r.source_url || "") ? ` <a href="${esc(r.source_url)}" target="_blank" rel="noopener noreferrer">Open original recipe</a>` : "";
  return `<p class="hint">Recipe from ${label}.${link}</p>`;
}

function recipeNutrition(r, goals, original) {
  const n = r.nutrition_per_100g, serving = r.nutrition_per_serving;
  const label = Object.fromEntries(NUTRIENTS.map(([k, l, u]) => [k, [l, u]]));
  const keys = [...new Set([...goals.map((g) => GOALS[g]?.nutrient), "energy_kcal", "sugars", "proteins"])];
  if (n && Object.keys(n).length) {
    const o = original.nutriments || {};
    const cells = keys.filter((k) => n[k] != null).slice(0, 5).map((k) => {
      let delta = "";
      if (o[k] != null && o[k] > 0) {
        const pct = Math.round(((n[k] - o[k]) / o[k]) * 100);
        const goal = goals.find((g) => GOALS[g]?.nutrient === k);
        const good = goal ? (goal.startsWith("less") ? pct <= 0 : pct >= 0) : null;
        delta = `<small class="${good === false ? "worse" : good ? "better" : ""}">${pct > 0 ? "+" : pct < 0 ? "−" : ""}${Math.abs(pct)}% vs product</small>`;
      }
      return `<div><dt>${label[k][0]}</dt><dd>${fmt(n[k])} ${label[k][1]}</dd>${delta}</div>`;
    });
    const note = r.source === "ai" ? "Per 100 g, estimated by AI." : `Per 100 g${r.serving_grams ? ` (one serving is ${r.serving_grams} g)` : ""}, compared with ${esc(original.name)}.`;
    return `<dl class="serving">${cells.join("")}</dl><p class="hint">${note}</p>`;
  }
  if (serving) {
    const cells = keys.filter((k) => serving[k] != null).slice(0, 5).map((k) => `<div><dt>${label[k][0]}</dt><dd>${fmt(serving[k])} ${label[k][1]}</dd></div>`);
    return `<dl class="serving">${cells.join("")}</dl><p class="hint">Per serving (serving weight unknown, so no per 100 g comparison).</p>`;
  }
  return "";
}

function renderResults(res) {
  const { original, alternatives, recipes, meta } = res;
  const o = original.nutriments || {};
  const facts = NUTRIENTS.filter(([k]) => o[k] != null).map(([k, label, unit]) => `<dt>${label}</dt><dd>${fmt(o[k])} ${unit}</dd>`).join("");
  const recog = res.recognized
    ? `<p class="recognized">From your photo we read “${esc(res.recognized.query || res.recognized.barcode)}”${res.recognized.labels?.length ? ` (${esc(res.recognized.labels.slice(0, 3).join(", "))})` : ""}.</p>`
    : "";
  const dym = res.did_you_mean?.length
    ? `<p class="recognized">Not this one? Try ${res.did_you_mean.map((d) => `<a href="#/swap?q=${encodeURIComponent(d.b)}">${esc(d.n)}</a>`).join(", ")}.</p>`
    : "";

  const altsHtml = alternatives.length
    ? alternatives
        .map(
          (a, i) => `<article class="alt ${i === 0 ? "first" : ""}">
        ${thumb(a.product)}
        <div>
          <div class="alt-title">
            <div><h3>${esc(a.product.name)}</h3><p class="brandline">${esc(a.product.brand)}${a.product.quantity ? `, ${esc(a.product.quantity)}` : ""}</p></div>
            <div class="badges"><span class="match" title="How similar it is to your product">${a.match_percent}% similar</span>${nsBadge(a.product.nutriscore)}</div>
          </div>
          ${a.unmet_goals?.length ? `<p class="goal-warning" role="note">Doesn't meet your goal: ${a.unmet_goals.map((g) => esc(GOALS[g]?.label.toLowerCase() || g)).join(", ")}. Shown because it improves your main goal.</p>` : ""}
          <div class="scale">${scaleRows(original, a)}</div>
          <p class="why">${esc(a.explanation)}</p>
          <div class="alt-foot">
            <div>${stars(original, a)}<div class="community">${a.rating?.count ? `${a.rating.average} average from ${a.rating.count} ratings` : "No ratings yet. Tried it? Rate it."}</div></div>
            <details class="score-detail"><summary>Why this rank</summary><dl>
              <dt>Nutrition for your goals</dt><dd>${Math.round(a.breakdown.nutrition * 100)}</dd>
              <dt>Similarity</dt><dd>${Math.round(a.breakdown.similarity * 100)}</dd>
              <dt>Nutri-Score change</dt><dd>${Math.round(a.breakdown.nutriscore * 100)}</dd>
              <dt>Community</dt><dd>${Math.round(a.breakdown.community * 100)}</dd>
              ${a.breakdown.personal ? `<dt>Your rating</dt><dd>${a.breakdown.personal > 0 ? "+" : ""}${Math.round(a.breakdown.personal * 100)}</dd>` : ""}
              <dt><b>Total</b></dt><dd><b>${Math.round(a.score * 100)}</b></dd></dl></details>
          </div>
        </div>
      </article>`
        )
        .join("")
    : `<div class="empty"><h2>Nothing better in this category for those goals</h2><p>This product is already one of the best options we know for ${res.preferences.goals.map((g) => GOALS[g]?.label.toLowerCase()).join(" and ")}. Try another goal, or look at the homemade version below.</p></div>`;

  const recipesOff = res.preferences?.show_recipes === false;
  const shareBtn = `<a class="ghost small file-btn" style="text-decoration:none" href="#/recipes">Share your own recipe</a>`;
  const recipesHtml = recipes?.length
    ? `<section class="recipes"><div class="recipes-head"><h2>Make it at home</h2>${shareBtn}</div><p>Recipes close to ${esc(original.name)}, with ingredient swaps chosen for your goals.</p>${recipes
        .map(
          (r) => `<article class="recipe"><div class="recipe-head">${safeImg(r.image_url) ? `<img src="${esc(r.image_url)}" alt="" loading="lazy"/>` : ""}<div><h3>${esc(r.name)}${r.community ? `<span class="community-badge">Shared by ${esc(r.author_name || "a user")}</span>` : ""}</h3><p class="hint">${esc([r.category, r.area].filter(Boolean).join(", "))}</p>${recipeSource(r)}</div></div>
          ${r.source === "ai" ? `<p class="ai-note" role="note">Created by AI (Claude on Amazon Bedrock) because no real recipe matched. Check the quantities; nutrition is an estimate.${r.why ? ` ${esc(r.why)}` : ""}</p>` : ""}
          ${recipeNutrition(r, res.preferences.goals, original)}
          ${r.swaps.length ? `<ul class="swaplist">${r.swaps.map((s) => `<li><span class="from"><small>Instead of</small>${esc(s.measure)} ${esc(s.ingredient)}</span><span><small>Try</small><b>${esc(s.swap)}</b><small>${esc(s.why)}</small></span></li>`).join("")}</ul>` : `<p class="hint">This recipe already fits your goals.</p>`}
          <details><summary>Ingredients and method</summary><p>${r.ingredients.map((i) => esc(`${i.measure} ${i.name}`.trim())).join(", ")}</p><p style="margin-top:.6rem">${esc(r.instructions)}</p></details></article>`
        )
        .join("")}</section>`
    : `<section class="recipes"><div class="recipes-head"><h2>Make it at home</h2>${shareBtn}</div><p>No homemade recipe for ${esc(original.name)} yet. Do you make a healthier version? Share it and it will show up here for everyone.</p></section>`;

  $("#results").innerHTML = `<div class="results">
    <aside class="original" aria-label="Your product">
      ${thumb(original)}
      <div><h2>${esc(original.name)}</h2><p class="brandline">${esc(original.brand)} ${nsBadge(original.nutriscore)}</p></div>
      <dl class="facts">${facts}</dl>
      ${recog}${dym}
      <p class="meta-line">Per 100 g. Compared with ${meta.candidates} products in the same category. Explanations by ${meta.explanation_source === "bedrock" ? "Amazon Bedrock" : "nutrition rules"}.</p>
    </aside>
    <div>
      <div class="alts-head"><h2>${alternatives.length ? `${alternatives.length} better swap${alternatives.length > 1 ? "s" : ""}` : "No better swap found"}</h2></div>
      <div class="alts">${altsHtml}</div>
      ${recipesOff ? "" : recipesHtml}
    </div>
  </div>`;
  $("#results").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });

  $("#results").querySelectorAll(".stars button").forEach((b) =>
    b.addEventListener("click", async () => {
      const n = +b.dataset.stars;
      try {
        const out = await api.rate(b.dataset.orig, b.dataset.alt, n);
        b.parentElement.querySelectorAll("button").forEach((x) => {
          x.classList.toggle("on", +x.dataset.stars <= n);
          x.setAttribute("aria-checked", +x.dataset.stars === n);
        });
        const c = out.community;
        b.closest(".alt-foot").querySelector(".community").textContent = c ? `${c.average} average from ${c.count} rating${c.count > 1 ? "s" : ""}` : "";
        toast(`Rated ${n} star${n > 1 ? "s" : ""}. Thanks, this improves the ranking for everyone.`);
      } catch (err) { handleError(err); }
    })
  );
}

// ------------------------------------------------------------------ top swaps
async function viewTop() {
  main.innerHTML = `<div class="page-head"><h1 class="ask" style="font-size:clamp(2rem,5vw,3.4rem)">Top swaps</h1><p>The swaps people rated best. Ranked by a Bayesian average, so a swap needs several good ratings to climb.</p></div><div class="podium" id="podium"><div class="loading"><div class="spinner"></div></div></div>`;
  const { swaps } = await api.top();
  $("#podium").innerHTML = swaps.length
    ? swaps
        .map(
          (s, i) => `<a class="podium-row" style="text-decoration:none;color:inherit" href="#/swap?q=${encodeURIComponent(s.original.barcode)}">
        <span class="rank">${i + 1}</span>
        <span><span class="from">Instead of ${esc(s.original.name)}</span><br/><span class="to">${esc(s.alternative.name)}</span></span>
        <span class="rate">★ ${s.average}<small>${s.count} ratings</small></span></a>`
        )
        .join("")
    : `<div class="empty"><h2>No ratings yet</h2><p>Search for a product and rate the swaps you try. The best ones show up here.</p></div>`;
}

// ------------------------------------------------------------------ history
async function viewHistory() {
  main.innerHTML = `<div class="page-head"><h1 class="ask" style="font-size:clamp(2rem,5vw,3.4rem)">Your searches</h1><p>Kept for 30 days, then deleted automatically.</p></div><ul class="hist" id="hist"></ul>`;
  const { items } = await api.history();
  $("#hist").innerHTML = items.length
    ? items
        .map(
          (h) => `<li><span><b>${esc(h.original_name)}</b><br/><span class="hint">${h.results} swaps${h.top_alternative ? `, best: ${esc(h.top_alternative)}` : ""}</span></span>
        <span><time datetime="${new Date(h.created_at).toISOString()}">${new Date(h.created_at).toLocaleString()}</time>
        <a class="ghost small file-btn" style="margin-left:.75rem;text-decoration:none" href="#/swap?q=${encodeURIComponent(h.original_barcode)}">Search again</a></span></li>`
        )
        .join("")
    : `<li class="empty" style="display:block"><h2>No searches yet</h2><p>Your searches will appear here. <a href="#/swap">Find your first swap</a>.</p></li>`;
}

// ------------------------------------------------------------------ profile
async function viewProfile() {
  main.innerHTML = `<div class="page-head"><h1 class="ask" style="font-size:clamp(2rem,5vw,3.4rem)">My goals</h1><p>Your defaults for every search. You can still change them for a single search on the Swap page.</p></div>
  <form class="profile-form" id="pf">
    <div><h3>Improve</h3><p class="hint" style="margin-bottom:.6rem">Pick up to 4. The first one you pick counts double.</p><div class="checks" id="pf-goals"></div></div>
    <div><h3>Diet</h3><div class="diet" style="margin:0">
      <label><input type="checkbox" name="vegetarian" ${profile.diet?.vegetarian ? "checked" : ""}/> Vegetarian</label>
      <label><input type="checkbox" name="vegan" ${profile.diet?.vegan ? "checked" : ""}/> Vegan</label></div></div>
    <div><h3>Homemade recipes</h3><div class="diet" style="margin:0">
      <label><input type="checkbox" name="show_recipes" ${profile.show_recipes !== false ? "checked" : ""}/> Show "Make it at home" recipes with my results</label></div></div>
    <div><h3>Never suggest products with</h3><div class="checks">${Object.entries(ALLERGENS)
      .map(([k, l]) => `<label class="chip"><input type="checkbox" name="allergen" value="${k}" ${(profile.allergens || []).includes(k) ? "checked" : ""}/><span>${l}</span></label>`)
      .join("")}</div></div>
    <div><button class="primary" type="submit">Save my goals</button> <span class="hint" style="margin-left:1rem">Signed in as ${esc(profile.email || auth.current()?.email)}</span></div>
  </form>`;
  goalChips($("#pf-goals"), profile.goals || []);
  const order = [...(profile.goals || [])];
  $("#pf-goals").addEventListener("change", (e) => {
    const v = e.target.value;
    if (e.target.checked) order.push(v); else order.splice(order.indexOf(v), 1);
    if (order.length > 4) { e.target.checked = false; order.pop(); toast("Pick up to 4 goals."); }
  });
  $("#pf").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    if (!order.length) return toast("Choose at least one goal.");
    try {
      profile = {
        ...(await api.saveProfile({
          goals: order,
          diet: { vegan: f.vegan.checked, vegetarian: f.vegetarian.checked },
          allergens: [...f.querySelectorAll('input[name="allergen"]:checked')].map((i) => i.value),
          display_name: profile.display_name || "",
          show_recipes: f.show_recipes.checked,
        })),
        email: profile.email,
      };
      toast("Goals saved");
    } catch (err) { handleError(err); }
  });
}

// ------------------------------------------------------------------ my recipes
function parseIngredient(line) {
  // "200 g oats" -> {measure: "200 g", name: "oats"}; "2 eggs" -> {measure: "2", name: "eggs"}
  const m = line.match(/^\s*([\d.,/½¼¾]+\s*(?:g|kg|ml|l|cl|tbsp|tsp|cups?|cucharadas?|cucharaditas?|pinch|pizca|units?|uds?)?\.?)\s+(.+)$/i);
  return m ? { measure: m[1].trim(), name: m[2].trim() } : { measure: "", name: line.trim() };
}

async function viewRecipes() {
  main.innerHTML = `<div class="page-head"><h1 class="ask" style="font-size:clamp(2rem,5vw,3.4rem)">Share a recipe</h1>
    <p>Add your own healthier homemade version of a product. It will be suggested in "Make it at home" to people searching for similar food, with ingredient swaps for their goals.</p></div>
    <form class="recipe-form" id="rf" novalidate>
      <label>Recipe name <input name="name" maxlength="80" placeholder="Oat and banana cookies" required /></label>
      <label>Type
        <select name="category">${["Breakfast", "Dessert", "Snack", "Main", "Side", "Drink", "Other"].map((c) => `<option>${c}</option>`).join("")}</select>
      </label>
      <label>Ingredients <span class="hint">One per line, quantity first: “200 g oats”, “2 ripe bananas”.</span>
        <textarea name="ingredients" rows="7" placeholder="200 g oats&#10;2 ripe bananas&#10;30 g dark chocolate 85%&#10;1 tsp cinnamon"></textarea>
      </label>
      <label>How to make it <textarea name="instructions" rows="6" maxlength="4000" placeholder="Mash the bananas, mix with the oats…"></textarea></label>
      <p class="error" id="rf-error" role="alert"></p>
      <div><button class="primary" type="submit">Share recipe</button></div>
    </form>
    <div class="recipes" id="mine"></div>`;
  const loadMine = async () => {
    const { recipes } = await api.myRecipes();
    $("#mine").innerHTML = recipes.length
      ? `<h2>Your shared recipes</h2><div style="margin-top:1rem">${recipes
          .map((r) => `<article class="recipe"><h3>${esc(r.name)}</h3><p class="hint">${esc(r.category)}, ${r.ingredients.length} ingredients</p></article>`)
          .join("")}</div>`
      : "";
  };
  $("#rf").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    const ingredients = f.ingredients.value.split("\n").map((l) => l.trim()).filter(Boolean).map(parseIngredient);
    const err = $("#rf-error");
    if (f.name.value.trim().length < 3) return (err.textContent = "Give the recipe a name (at least 3 characters).");
    if (!ingredients.length) return (err.textContent = "Add at least one ingredient, one per line.");
    if (f.instructions.value.trim().length < 10) return (err.textContent = "Explain how to make it (at least a sentence).");
    err.textContent = "";
    try {
      await api.addRecipe({ name: f.name.value, category: f.category.value, ingredients, instructions: f.instructions.value });
      f.reset();
      toast("Recipe shared. It will appear in searches for similar products.");
      loadMine();
    } catch (e2) {
      err.textContent = e2.message;
    }
  });
  loadMine().catch(handleError);
}

// ------------------------------------------------------------------ boot
window.addEventListener("hashchange", render);
if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
render();
