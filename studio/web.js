history.replaceState(null, "", "/studio");
const $ = (s) => document.querySelector(s),
    $$ = (s) => Array.from(document.querySelectorAll(s));
const esc = (s) =>
    String(s ?? "").replace(
        /[<>"'&]/g,
        (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
    );
const paths = {
    home: "M3 10 12 3 21 10V21H15V14H9V21H3Z",
    explore: "M3 5H21M3 10H9M16 10H21M3 15H6M13 15H21M3 20H21",
    evidence: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15 21 21M7 8H13M7 12H11",
    compare: "M3 4H10V20H3ZM14 4H21V20H14Z",
    studio: "M3 4H10V11H3ZM14 4H21V11H14ZM3 15H10V21H3ZM14 15H21V21H14Z",
    export: "M12 3V16M6 10L12 16 18 10M3 16V21H21V16",
    open: "M3 19V5H10L12 8H20V11M3 19L6 11H22L19 19Z",
    plus: "M12 5V19M5 12H19",
    minus: "M5 12H19",
    close: "M6 6L18 18M6 18L18 6",
    arrow: "M4 12H20M14 6L20 12 14 18",
    down: "M12 4V20M6 14L12 20 18 14",
    up: "M12 20V4M6 10L12 4 18 10",
    edit: "M4 16L16 4 20 8 8 20H4ZM13 7L17 11",
    lang: "M2 5H14M8 2V5M12 5Q10 13 3 16M5 8L11 14M12 21L17 9 22 21M14 17H20",
    exit: "M11 4H3V20H11M8 12H22M16 6L22 12 16 18",
    reset: "M4 4V10H10M4 10A8 8 0 1 1 5 17",
    check: "M4 12L9 17 20 6",
    book: "M12 6Q7 3 2 5V19Q7 17 12 20 17 17 22 19V5Q17 3 12 6V20",
};
const icon = (k) =>
    k
        ? `<svg class="glyph" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`
        : "";
const btn = (a, label, cls = "", ic = "", extra = "") =>
    `<button type="button" class="${cls}" data-do="${a}" ${extra}>${icon(ic)}${label ? `<span>${esc(label)}</span>` : ""}</button>`;
const square = (a, title, ic) =>
    btn(a, "", "square", ic, `title="${esc(title)}" aria-label="${esc(title)}"`);
const chip = (label, cls = "") => `<span class="chip ${cls}">${esc(label)}</span>`;
const table = (heads, rows) =>
    `<div class="scroll"><table><thead><tr>${heads.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
const tr = (fields, active = false) =>
    `<tr class="${active ? "active" : ""}">${fields.map((v) => `<td>${v}</td>`).join("")}</tr>`;
const sum = (d) => Object.values(d || {}).reduce((a, b) => a + b, 0);
const copy = structuredClone.bind(window);
const letter = (i) => String.fromCharCode(i + 65);
const pages = ["home", "explore", "evidence", "compare", "studio", "export"];
const demos = ["del64", "del4", "clips", "unphased", "whatshap"];
// Close just before the host does, so that it still accepts the request. Warn before that.
const idle = config.idle * 1000 - Math.min(5000, config.idle * 50),
    notice = Math.min(5 * 60 * 1000, idle / 3),
    expiry = $("#expiry");
let idleTimer,
    noticeTimer,
    renewed = 0;
function renew() {
    renewed = Date.now();
    clearTimeout(idleTimer);
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(warnExpiry, idle - notice);
    idleTimer = setTimeout(() => {
        if (!ended) {
            rpc("close").catch(() => {});
            terminate();
        }
    }, idle);
    expiry.close();
    document.title = "ReadPlate Studio";
}
renew();
let activeRequestId = 0,
    lang = "en",
    page = "home",
    seq = 0,
    pending = false,
    ended = false,
    generation = 0;
let panel = null,
    comparison = null,
    plate = null,
    inspection = null,
    zoom = 1,
    selected = 0;
let jobs = [],
    options = {},
    draft = null,
    mode = "",
    editIndex = -1,
    output = "panel",
    scrollPos = [0, 0],
    lastJob = null, // The settings of a withdrawn panel.
    trackB = null,
    touched = false, // The open editor holds changes.
    savedPlan = "",
    formats = ["pdf", "svg", "png"];
let filters = {},
    urls = [],
    lastSaved = null;
const t = (en, fr) => (lang === "en" ? en : fr);
const phaseLabel = (method) => {
    if (method === "CRAM HP tags only") return t(method, "Tags HP du CRAM uniquement");
    if (method === "BAM HP tags only") return t(method, "Tags HP du BAM uniquement");
    return method;
};
function warnExpiry() {
    const time = new Date(renewed + idle).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
    expiry.innerHTML = `<div class="stack"><h2 id="expiryTitle">${t("Session closing soon", "Fermeture imminente")}</h2>
 <p id="expiryText">${t(`No activity in this tab. The session closes at ${time} and discards unsaved work.`, `Aucune activité dans cet onglet. La session se fermera à ${time} et le travail non enregistré sera perdu.`)}</p>${btn("keep", t("Keep working", "Continuer"), "primary")}</div>`;
    document.title = t("Session closing soon", "Fermeture imminente") + " · ReadPlate Studio";
    expiry.showModal();
}
/* Editing and browsing evidence send no other request. */
function keepAlive(force = false) {
    if (ended || pending || (!force && Date.now() - renewed < Math.min(60 * 1000, idle / 10))) return;
    renewed = Date.now();
    rpc("status").catch(showError);
}
// Pointer moves do not count. Chrome also reports them when the layout changes under a still mouse.
for (const kind of ["pointerdown", "keydown", "input", "wheel"])
    document.addEventListener(kind, (e) => e.isTrusted && keepAlive(), { capture: true, passive: true });
const demosText = () => [
    t("64 bp deletion", "Délétion de 64 pb"),
    t("4 bp deletion", "Délétion de 4 pb"),
    t("Soft clips and SNP", "Soft clips et SNP"),
    t("Unphased + VCF", "Sans phase + VCF"),
    "WhatsHap",
];
const targetClass = (key) =>
    ({
        exact: t("Exact match", "Correspondance exacte"),
        near: t("Near match", "Correspondance proche"),
        other: t("Other boundaries", "Autres bornes"),
        continuous: t("Continuous", "Continue"),
        skip: t("Reference skip (N)", "Saut N"),
        split: t("Split read", "Lecture scindée"),
        partial: t("Partial", "Partielle"),
        complex: t("Complex", "Complexe"),
        unanchored: t("Insufficient flank", "Ancrage insuffisant"),
        outside: t("Outside target", "Hors cible"),
    })[key] || key;
const events = () => ({
    deletion: t("Deletion", "Délétion"),
    inversion: t("Inversion", "Inversion"),
    duplication: t("Tandem duplication", "Duplication en tandem"),
    insertion: t("Insertion", "Insertion"),
    translocation: t("Translocation", "Translocation"),
});
const isInterval = (target) => (target.kind || "deletion") === "deletion" && !target.partner;
const targetPlace = (target) =>
    target.kind === "insertion"
        ? t("after ", "après ") + target.start + " · " + target.length + " " + t("bp", "pb")
        : target.kind === "translocation"
          ? target.start + " → " + target.partner.contig + ":" + target.partner.start
          : target.start + "–" + target.end;
const names = () => [
    t("Home", "Accueil"),
    t("Explore", "Explorer"),
    t("Evidence", "Lectures"),
    t("Compare", "Comparer"),
    "Studio",
    "Export",
];
const labels = () => [
    t("Local workspace", "Espace local"),
    t("Explore a locus", "Explorer une région"),
    t("Inspect alignments", "Examiner les alignements"),
    t("Compare tracks", "Comparer les pistes"),
    t("Assemble a plate", "Composer une planche"),
    t("Export figures", "Exporter les figures"),
];
const dialog = $("#editor");
const utility = (action, label, glyph, short = "") =>
    btn(action, short || label, short ? "language" : "", glyph, `title="${esc(label)}" aria-label="${esc(label)}"`);

// Decorative graduations flank the interval, outside the plotted coordinate axis.
const graduation = `<svg class="ticks" aria-hidden="true" viewBox="0 0 240 16" preserveAspectRatio="none">
    <path vector-effect="non-scaling-stroke" stroke="currentColor" d="${Array.from(
        { length: 31 },
        (_, i) => `M${8 * i} 16V${i % 5 ? 11 : 2}`,
    ).join("")}"/></svg>`;
const readout = (region) =>
    `<div class="readout">${graduation}<strong>${esc(region)}</strong>${graduation}</div>`;
function message(text, error = false) {
    const el = $("#message");
    el.hidden = !text;
    el.className = error ? "error" : "";
    el.innerHTML = `<span>${esc(text)}</span>${square("dismiss", t("Dismiss", "Fermer"), "close")}`;
    if (text) el.scrollIntoView({ block: "nearest" });
}
async function rpc(op, data = {}, keepalive = false) {
    const id = ++seq;
    const res = await fetch("/api", {
        method: "POST",
        headers: { "X-ReadPlate": config.token, "Content-Type": "application/json" },
        cache: "no-store",
        credentials: "omit",
        keepalive,
        body: JSON.stringify({ id, v: config.protocol, op, data }),
    }).catch(() => null);
    if (!res?.ok)
        throw Object.assign(
            Error(
                t(
                    "Session closed. Restart ReadPlate Studio.cmd.",
                    "Session terminée. Relancez ReadPlate Studio.cmd.",
                ),
            ),
            { code: "closed" },
        );
    const out = await res.json();
    if (!ended && op !== "close") renew();
    if (out.id !== id || !out.ok)
        throw Object.assign(Error(t(out.error, out.fr) || "Request failed"), { code: out.code });
    return out.result;
}
// Compare settings, ignoring the difference between an empty and an absent field.
const plain = (value) => JSON.stringify(value, (_, v) => (v === "" || v === null ? undefined : v));
const plateCurrent = () =>
    !!plate && plain([jobs, options]) === plain([plate.jobs, plate.options]);
/* Results that a click can rebuild, such as an example, do not count. */
const unsaved = () =>
    (dialog.open && touched) ||
    !!lastJob ||
    (jobs.length > 0 && plain([jobs, options]) !== savedPlan) ||
    [panel, comparison].some((r) => r && (
        (r.styled && !r.styled.kept) || styleChanged(r) ||
        (!r.kept && !jobs.some((job) => plain(job) === plain(r.job)))
    ));
const clearPanel = () => {
    matches = [];
    panel = inspection = comparison = null;
    filters = {};
    selected = 0;
    zoom = 1;
    scrollPos = [0, 0];
    lastSaved = null;
};
function reset() {
    resetDesigner();
    clearPanel();
    plate = draft = lastJob = trackB = null;
    jobs = [];
    options = {};
    savedPlan = "";
    formats = ["pdf", "svg", "png"];
    output = "panel";
    editIndex = -1;
    dialog.replaceChildren();
    $("#step").textContent = "";
    for (const url of urls) URL.revokeObjectURL(url);
    urls = [];
}
function terminate() {
    if (ended) return;
    ended = true;
    clearTimeout(idleTimer);
    clearTimeout(noticeTimer);
    reset();
    dialog.close();
    expiry.close();
    document.title = "ReadPlate Studio";
    $("#busy").close();
    document.querySelector("header").remove();
    document.body.style.display = "block";
    $("main").innerHTML =
        `<h1>${t("Session closed", "Session terminée")}</h1><p>${t("Open ReadPlate Studio.cmd to start again.", "Relancez ReadPlate Studio.cmd pour recommencer.")}</p>`;
}
window.addEventListener("beforeunload", (e) => {
    if (!ended && unsaved()) e.preventDefault();
});
window.addEventListener("pagehide", () => {
    if (!ended) {
        rpc("close", {}, true).catch(() => {});
        terminate();
    }
});
const withdrawn = (e) => ["stale", "integrity"].includes(e.code);
/* Check a result before showing it. If it is rejected, still open the requested space. */
async function verify(result, next) {
    try {
        if (result) await rpc("check", { id: result.id });
    } catch (e) {
        page = next;
        throw e;
    }
}
/* Drop only the results that the host no longer accepts. Keep their settings. */
async function reconcile() {
    const rejected = async (result) => {
        try {
            if (result) await rpc("check", { id: result.id });
            return false;
        } catch (e) {
            if (withdrawn(e)) return true;
            throw e;
        }
    };
    if (await rejected(panel)) {
        lastJob = panel.job;
        clearPanel();
    }
    if (await rejected(comparison)) comparison = null;
    for (const base of [panel, comparison]) {
        if (base?.styled && await rejected(base.styled)) {
            delete base.styled;
            lastSaved = null;
        }
    }
    if (await rejected(plate)) plate = null;
    draw();
}
async function showError(e) {
    if (withdrawn(e)) await reconcile().catch((failure) => (e = failure));
    if (e.code === "closed") {
        terminate();
        return;
    }
    const el = $("#editorError");
    if (dialog.open && el) {
        el.textContent = e.message;
        el.hidden = false;
        el.scrollIntoView({ block: "nearest" });
    } else message(e.message, true);
}
async function run(op, data, label) {
    const id = ++generation;
    const d = $("#busy");
    pending = true;
    $("#step").textContent = t("Working locally…", "Calcul local…");
    $("#statusTitle").textContent = label || t("Working…", "Calcul…");
    $("#cancel").disabled = false;
    $("#cancel").textContent = t("Cancel", "Annuler");
    d.showModal();
    const start = Date.now();
    const timer = setInterval(async () => {
        try {
            const x = await rpc("status");
            if (generation === id)
                $("#step").textContent =
                    `${x.progress || t("Working locally", "Calcul local")} · ${Math.floor((Date.now() - start) / 1000)} s`;
        } catch {}
    }, 600);
    try {
        const request = rpc(op, data);
        activeRequestId = seq;
        const result = await request;
        // A completed result is kept. A late click still stops before the next step.
        if ($("#cancel").disabled && ["demo", "demo_plate", "open"].includes(op))
            throw Object.assign(Error(t("Cancelled.", "Annulé.")), { code: "cancelled" });
        return result;
    } finally {
        clearInterval(timer);
        pending = false;
        d.close();
    }
}
function cancel() {
    if (!pending || $("#cancel").disabled) return;
    $("#cancel").disabled = true;
    $("#cancel").textContent = t("Cancelling…", "Annulation…");
    rpc("cancel", { target: activeRequestId }).catch(showError);
}
$("#busy").oncancel = (e) => {
    e.preventDefault();
    cancel();
};
/* Redraw without losing the keyboard position. A control that is gone hands over to its neighbour. */
function keepFocus(update) {
    const old = document.activeElement,
        name = ["id", "data-do", "data-layout", "data-print"].find((attribute) => old?.hasAttribute(attribute));
    if (!name) return update();
    const same = (key) => $$(`[${name}="${CSS.escape(key)}"]`),
        key = old.getAttribute(name),
        index = same(key).indexOf(old),
        [kind, n] = key.split(":");
    update();
    if (old.isConnected) return;
    const near = { next: "prev", prev: "next", unpick: "pick:" + n, remove: "remove:" + (n - 1) }[kind];
    const left = [same(key)[index], ...same(key), ...(near ? same(near) : [])];
    const next = left.find((el) => el && !el.disabled && !el.hidden) || (!dialog.open && $("#top h1"));
    if (next) next.focus({ preventScroll: true });
}
function draw() {
    if (!ended) keepFocus(redraw);
}
function redraw() {
    for (const url of urls) URL.revokeObjectURL(url);
    urls = [];
    document.documentElement.lang = lang;
    $("nav").ariaLabel = t("Workspaces", "Espaces de travail");
    $("nav").innerHTML = pages
        .map((p, i) => btn("nav:" + p, names()[i], "", p, p === page ? 'aria-current="page"' : ""))
        .join("");
    if (jobs.length)
        $('[data-do="nav:studio"]').insertAdjacentHTML("beforeend", `<b class="badge">${jobs.length}</b>`);
    $("#utility").innerHTML =
        `<div class="status"><i class="dot"></i>Local <span>v${esc(config.version)}</span></div>` +
        utility("lang", t("Français", "English"), "lang", t("FR", "EN")) +
        utility("help", t("Quick guide", "Guide rapide"), "book") +
        utility("end", t("End session", "Quitter"), "exit");
    let actions =
        page === "home"
            ? btn("open", t("Open revision", "Ouvrir une révision"), "", "open") +
              btn("blank", t("New panel", "Nouveau panneau"), "", "plus")
            : page === "studio"
              ? btn("open", t("Open", "Ouvrir"), "", "open") +
                btn("demoPlate", t("A–F example", "Exemple A–F"), "", "studio")
              : page === "explore" && panel
                ? btn("edit", t("Edit panel", "Modifier"), "", "edit") +
                  btn("add", t("Add to plate", "Ajouter à la planche"), "primary", "plus")
                : panel
                  ? btn("nav:explore", t("Back to locus", "Retour à la région"), "", "explore")
                  : "";
    $("#top").innerHTML =
        `<h1 tabindex="-1">${labels()[pages.indexOf(page)]}</h1><div class="actions">${actions}</div>`;
    $("#panel").innerHTML = {
        home,
        explore,
        evidence,
        compare,
        studio,
        export: exportsPage,
    }[page]();
    if (page === "evidence" && inspection) drawMatches();
    if (page === "export" && $("#printControls")) refreshPrintControls();
    if (page === "compare" && comparison) {
        const pair = $$(".viewport");
        for (const [i, view] of pair.entries())
            view.onscroll = () => {
                pair[1 - i].scrollLeft = view.scrollLeft;
            };
    }
    if (page === "explore" && panel) {
        const v = $(".viewport");
        v.scrollLeft = scrollPos[0];
        v.scrollTop = scrollPos[1];
        v.onscroll = () => {
            scrollPos = [v.scrollLeft, v.scrollTop];
        };
        hookPlot();
    }
}
function go(next, focus = true) {
    if (next !== "studio") { designTab=""; clearTimeout(proofTimer); }
    message("");
    page = next;
    draw();
    if (focus) {
        window.scrollTo(0, 0);
        $("#top h1").focus({ preventScroll: true });
    }
}
const needPanel = () =>
    `<section class="card stack"><h2>${t("Render a panel first", "Générez d’abord un panneau")}</h2><p>${t("Choose your BAM or CRAM and an interval, or open the synthetic example.", "Choisissez un BAM ou un CRAM et une région ou ouvrez l’exemple synthétique.")}</p><div class="line">${lastJob ? btn("again", t("Reopen the last settings", "Rouvrir les derniers réglages"), "primary major", "edit") + start("major") : start()}</div></section>`;
const start = (style = "primary major") =>
    btn("new", t("Open BAM or CRAM", "Ouvrir un BAM ou CRAM"), style, "open") +
    btn("demo:0", t("Run example", "Lancer l’exemple"), "major", "explore");
function home() {
    const examples = demosText(),
        regions = ["1001–1360", "3001–3096", "5001–5420", "5001–5420", "1001–1360"];
    return `<div class="stack">${panel ? `<div class="between notice"><strong>${esc(panel.report.region)}</strong>${btn("nav:explore", t("Resume panel", "Reprendre"), "", "arrow")}</div>` : ""}
 <section class="hero"><div class="stack">
 <h2>${t("Start with an alignment file and a region", "Choisissez un fichier d’alignement et une région")}</h2>
 <p>${t("Open a BAM or CRAM with or without an index. A CRAM also needs its reference FASTA. Inspect individual reads and export an editable figure. All processing stays on this computer.", "Ouvrez un BAM ou un CRAM avec ou sans index. Un CRAM nécessite aussi son FASTA de référence. Examinez les lectures et exportez une figure modifiable. Tous les calculs restent sur cet ordinateur.")}</p>
 <div class="line">${start()}</div></div>
 <figure class="sample">${readout("syn1:1001–1360")}${$("#sample").innerHTML}<figcaption class="between sub">${t("Synthetic · 64 bp deletion", "Synthétique · délétion de 64 pb")} <b>90 / 240 ${t("shown", "affichées")}</b></figcaption></figure></section>
 <div class="between"><h2>${t("Synthetic examples", "Exemples synthétiques")}</h2>${btn("demoPlate", t("Compose all six panels", "Composer les six panneaux"), "bare", "studio")}</div>
 <div class="work">${examples.map((name, i) => `<button data-do="demo:${i}" class="example"><div class="between"><div class="swatch">${letter(i)}</div>${icon("arrow")}</div><span>${esc(name)}</span><small class="mono">syn1:${regions[i]}</small></button>`).join("")}</div>
 <p class="sub">${t("Session only. Save a private revision before closing or reloading this tab.", "Session temporaire. Enregistrez une révision privée avant de fermer ou de recharger cet onglet.")}</p></div>`;
}

function display(result, interactive = false) {
    const url = URL.createObjectURL(new Blob([result.svg], { type: "image/svg+xml" }));
    urls.push(url);
    const zoomStyle = interactive ? `id="drawing" style="width:${zoom * 100}%"` : "";
    return `<div class="viewport" tabindex="0" aria-label="${t("Figure viewport", "Zone de la figure")}"><img ${zoomStyle} alt="${esc(result.report.region || t("Composed plate", "Planche composée"))}" src="${url}"></div>`;
}
const hpName = (h) => (+h ? "HP" + h : t("Unphased", "Sans phase"));
const ratio = (r) => (r?.eligible ? `${r.exact} / ${r.eligible}` : "—");
const color = (h, p = panel) => p.job.settings[["grey", "hp1", "hp2"][+h]];
const groupName = (h, p = panel) =>
    `<i class="hp" style="background:${/^#[a-f0-9]{6}$/i.test(color(h, p)) ? color(h, p) : "#888"}"></i>${hpName(h)}`;
function totals(p = panel) {
    const r = p.report,
        n = sum(r.available),
        m = sum(r.shown);
    return `<div class="counts">${[
        [n, t("Eligible", "Éligibles")],
        [m, t("Displayed", "Affichées")],
        [n - m, t("Omitted", "Omises")],
    ]
        .map(([v, n]) => `<div><span class="sub">${n}</span><b class="num">${v}</b></div>`)
        .join("")}</div>`;
}
function groups(p = panel) {
    const r = p.report,
        target = r.analysis.target;
    return `<div class="summary rule"><div class="between"><strong>${target ? t("Exact boundaries", "Bornes exactes") : t("Display sample", "Échantillon")}</strong>${target ? chip((isInterval(target) ? "" : events()[target.kind] + " · ") + targetPlace(target)) : ""}</div>
 ${r.analysis.phase_sets
     .map((s) =>
         ["1", "2", "0"]
             .map((h) => {
                 if (!s.available[h]) return "";
                 const full = target?.by_ps[s.ps]?.[h],
                     drawn = target?.shown_by_ps?.[s.ps]?.[h] ?? target?.shown_by_hp[h];
                 const fraction = target
                     ? full?.eligible
                         ? full.exact / full.eligible
                         : 0
                     : s.shown[h] / s.available[h];
                 return `<div class="compact"><div class="between"><b>${groupName(h, p)} ${r.multiple_ps || r.missing_ps ? esc(s.ps) : ""}</b><strong>${target ? ratio(full) : s.shown[h] + " / " + s.available[h]}</strong></div>
 <div class="bar"><i style="width:${100 * fraction}%;background:${esc(color(h, p))}"></i></div>
 ${target ? `<span class="sub">${isInterval(target) ? t("Displayed overlaps", "Chevauchements affichés") : t("Displayed reads", "Lectures affichées")} · ${ratio(drawn)}</span>` : ""}</div>`;
             })
             .join(""),
     )
     .join("")}
 <p class="sub">${target ? (isInterval(target) ? t("Exact deletions / target overlaps. An em dash means no overlaps.", "Délétions exactes / chevauchements de la cible. Un tiret indique une absence de chevauchement.") : t("Exact matches / reads that reach a boundary. An em dash means no such read.", "Correspondances exactes / lectures qui atteignent une borne. Un tiret indique l’absence de telles lectures.")) : t("Displayed / eligible alignments", "Alignements affichés / éligibles")}</p></div>`;
}
function notices(report, translations = {}) {
    return [
        ...new Set([
            ...(report.warnings || []),
            ...(report.preflight?.warnings || []),
            report.preflight?.phase_note,
            report.analysis?.sampling?.incomplete
                ? t("Sampling audit incomplete.", "Audit d’échantillonnage incomplet.")
                : "",
        ]),
    ]
        .filter(Boolean)
        .map((s) => `<div class="notice warn">${esc(t(s, Object.hasOwn(translations, s) ? translations[s] : s))}</div>`)
        .join("");
}
function explore() {
    if (!panel) return needPanel();
    const p = panel,
        r = p.report,
        s = p.job.settings,
        audit = r.analysis.sampling;
    const toggle = s.all_reads
        ? btn("toggleRows", t("Restore row limits", "Rétablir les limites"))
        : audit.subsampled && audit.can_show_all
          ? btn("toggleRows", t("Show all reads", "Afficher toutes les lectures"))
          : "";
    return `<div class="stack"><div class="grid"><div class="stack"><section class="figure card">
 <div class="toolbar">${readout(r.preflight.region + (r.partner ? " + " + r.partner.region : ""))}
 <div class="between"><small>${esc(p.job.names.bam)} · MAPQ ≥ ${s.mapq} · ${t("Seed", "Graine")} ${s.seed}</small>
 <div class="actions zoom">${square("less", t("Zoom out", "Réduire"), "minus")}${btn("fit", Math.round(zoom * 100) + "%", "small", "", `title="${t("Fit to width", "Ajuster à la largeur")}"`)}${square("more", t("Zoom in", "Agrandir"), "plus")}</div></div></div>
 ${display(panel, true)}<div class="between caption"><span id="position">${t("Hover for depth · Click a row to inspect", "Survolez pour la profondeur · Cliquez sur une ligne")}</span><b>${t("Peak", "Pic")} ${r.preflight.max_depth}×</b></div></section>
 <div class="between"><span class="sub">${s.width_mm} × ${s.height_mm} mm · ${s.dpi} dpi · ${esc(phaseLabel(r.phase.method))}</span>${btn("detail", t("Linked detail", "Zoom lié"), "", "plus")}</div>
 ${notices(r, p.warnings_fr)}</div>
 <aside class="card summary"><h2>${r.preflight.linked_zoom ? t("Parent alignments", "Alignements du parent") : t("Alignments", "Alignements")}</h2>${totals()}${groups()}${toggle}${btn("nav:evidence", t("Inspect all reads", "Examiner les lectures"), "primary", "evidence")}${btn("export:panel", t("Export panel", "Exporter le panneau"), "", "export")}</aside></div>
 ${flags()}</div>`;
}
function hookPlot() {
    const el = $("#drawing"),
        p = panel.report.preflight;
    const [start, end] = p.region.split(":").pop().split("-").map(Number);
    const offset =
        panel.depth.length === end - start + 1 ? start : Number(p.parent.split(":").pop().split("-")[0]);
    const at = (e) => {
        const b = el.getBoundingClientRect(),
            x = ((e.clientX - b.left) / b.width - p.x0) / (p.x1 - p.x0),
            y = ((e.clientY - b.top) / b.height - p.y0) / (p.y1 - p.y0);
        const base = start + Math.floor(x * (end - start + 1));
        const line = Math.floor(y * p.nlines);
        if (x < 0 || x >= 1) return null;
        $("#position").textContent =
            `${base} · ${panel.depth[base - offset] ?? "—"}×${line >= 0 && line < panel.rows.length ? " · " + t("Row", "Ligne") + " " + (line + 1) : ""}`;
        return panel.rows[line];
    };
    el.onmousemove = at;
    el.onclick = (e) => {
        const row = at(e);
        if (row) dispatch("plotRow:" + row.index);
    };
}
// Junctions between two segments of one read. They are not CIGAR operations to search for.
const joined = { J: "split", INV: "inversion", DUP: "duplication", BND: "translocation" };
const joinedName = (kind) =>
    kind === "J" ? t("Split read", "Lecture scindée") : events()[joined[kind]];
// Same signature as in the engine, from the coordinates of an alert.
const joinedEnds = (f) =>
    f.kind === "J"
        ? [f.start - 1, f.length]
        : [f.start - (f.kind === "BND" ? 0 : 1), f.end];
function flags() {
    const s = panel.report.analysis.sampling;
    return `<section class="card stack"><div class="between"><h2>${t("Sampling alerts", "Alertes de sélection")} ${chip(s.flag_count, s.flag_count || s.incomplete ? "warn" : "ok")}</h2></div>
 <p class="sub">${t("Checks count patterns missing from the sample or shifted by at least 10 percentage points within a group.", "Le contrôle signale les motifs absents du tirage ou dont la proportion a varié d’au moins 10 points dans un groupe.")}</p>
 ${
     s.omitted_count
         ? '<p class="sub">' + t("Omissions", "Omissions") + " · " + s.omitted_count + " / " + s.flag_count + " · " + s.singleton_count + " " + t("supported by one row", "sur une seule ligne") + "</p>"
         : ""
 }
 ${
     s.flags.length
         ? table(
               [
                   t("Event", "Événement"),
                   t("Position", "Position"),
                   t("Group", "Groupe"),
                   t("Eligible", "Éligibles"),
                   t("Displayed", "Affichées"),
                   t("Reason", "Motif"),
                   "",
               ],
               s.flags.map((f, i) =>
                   tr([
                       joined[f.kind]
                           ? esc(joinedName(f.kind)) + (f.length ? ` · ${f.length} ${t("bp", "pb")}` : "")
                           : `<code>${f.kind === "target" ? t("Target", "Cible") : f.length + f.kind}</code>`,
                       f.start
                           ? `${f.start}–${f.end}`
                           : t("after ", "après ") +
                             f.after +
                             (f.side ? " · " + f.side : "") +
                             (f.window ? " · " + t("linked window", "fenêtre liée") : ""),
                       groupName(f.hp) + " " + esc(f.ps),
                       f.full + " / " + f.eligible,
                       f.selected + " / " + f.shown,
                       chip(f.reason === "omitted" ? t("Omitted", "Omises") : t("Shift", "Écart"), "warn"),
                       btn("flag:" + i, t("Inspect", "Examiner"), "small", "evidence"),
                   ]),
               ),
           )
         : ""
 }
 ${s.truncated ? `<p>${t("Showing 25 alerts. The panel bundle lists all alerts in sampling.tsv.", "25 alertes affichées. Le fichier sampling.tsv de l’archive du panneau les contient toutes.")}</p>` : ""}</section>`;
}
async function inspect(f = {}) {
    if (!panel) return go("evidence");
    if (!inspection)
        inspection = await run(
            "inspect",
            { id: panel.id },
            t("Rescanning the full interval", "Relecture de la région complète"),
        );
    else await rpc("check", { id: panel.id });
    filters = f;
    selected = 0;
    go("evidence");
}
function evidence() {
    if (!panel) return needPanel();
    if (!inspection)
        return `<div class="card">${btn("inspect", t("Inspect reads", "Examiner les lectures"), "primary")}</div>`;
    const choices = (key, values) =>
        `<select id="${key}">${values.map(([id, n]) => `<option value="${id}" ${String(filters[key]) === String(id) ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>`;
    return `<div class="stack"><div class="between"><strong>${esc(panel.job.names.bam)} · ${esc(panel.report.region)}</strong>${chip(t("Parent interval · all eligible rows", "Région parente · toutes les lignes éligibles"))}</div>
 <section class="card stack"><div class="filters">
 <label class="grow">${t("CIGAR operation", "Opération CIGAR")}<input id="query" placeholder="57D, 4D, N, 30S" value="${esc(filters.query)}" autocomplete="off"></label>
 <label>${t("First base or after I/S", "Première base ou borne I/S")}<input id="base" type="number" min="0" value="${esc(filters.base)}"></label>
 <label>${t("Group", "Groupe")}${choices("hp", [["", t("All", "Tous")], ...[1, 2, 0].map((h) => [h, hpName(h)])])}</label>
 <label>${t("Selection", "Sélection")}${choices("subset", [
     ["", t("All reads", "Toutes")],
     ["shown", t("Displayed", "Affichées")],
     ["omitted", t("Omitted", "Omises")],
 ])}</label>
 ${btn("resetSearch", t("Reset", "Réinitialiser"), "", "reset")}</div>
 ${filters.index != null || filters.flag ? `<div>${chip(filters.flag ? t("Alert filter active", "Filtre d’alerte actif") : t("Selected figure row", "Ligne de la figure"))}</div>` : ""}
 <div id="matches"></div></section><div id="observations" class="stack"></div></div>`;
}
let matches = [];
// The evidence strip is an inspection aid, never part of a saved figure.
// Row geometry is in zero-based half-open reference coordinates.
function strip(r) {
    const [first, end] = panel.report.region.split(":").pop().split("-").map(Number);
    const left = first - 1,
        span = end - left;
    const x = (pos) => (1000 * (pos - left)) / span;
    const target = panel.report.analysis.target;
    const marks = (parts, fn) => (parts || []).map(fn).join("");
    const shade = /^#[0-9a-f]{6}$/i.test(color(r.hp)) ? color(r.hp) : "#888";
    const area = (a, b, y, h, fill) =>
        `<rect x="${x(a)}" y="${y}" width="${x(b) - x(a)}" height="${h}" fill="${fill}"/>`;
    const layer = (r) => {
        const h = 12 / (r.lanes || 1),
            y = 10 + h * (r.lane || 0),
            middle = y + h / 2;
        const fill = r.inverted ? `${shade}" fill-opacity="0.5` : shade;
        return `${marks(r.blocks, ([a, b]) => area(a, b, y, h, fill))}
 ${marks(r.skips, ([a, b]) => area(a, b, middle - 1, 2, "#43566c"))}
 ${marks(r.splits, ([a, b]) => `<path class="split" d="M${x(a)} ${middle}H${x(b)}" stroke="#66727f" stroke-dasharray="7 4" stroke-width="2"/>`)}
 ${marks(r.clips, ([a, b]) => `<path d="M${x(a)} ${middle}H${x(b)}" stroke="#b3253a" stroke-dasharray="2 3" stroke-width="2.5"/>`)}
 ${marks(r.ins, ([a]) => `<path d="M${x(a)} ${y - 4}V${y + h + 4}" stroke="#633590" stroke-width="2.4"/>`)}
 ${marks(r.joins, ([a, side]) => `<path d="M${x(a) + (side === "L" ? -2 : 2)} ${y - 1}V${y + h + 1}" stroke="#16202b" stroke-width="4"/>`)}`;
    };
    // An insertion or a translocation has one boundary in this window, not an interval.
    const point = target && ["insertion", "translocation"].includes(target.kind);
    return `<div class="readstrip">
 <div class="between sub"><span>${first}</span>${t("Parent interval · CIGAR only", "Région parente · CIGAR seul")}<span>${end}</span></div>
 <svg role="img" aria-label="${esc(r.cigar)}" viewBox="0 0 1000 32" width="100%" height="32" preserveAspectRatio="none">
 <rect width="1000" height="32" fill="#f3f6fa"/>
 ${target ? (point ? `<path d="M${x(target.start)} 0V32" stroke="#9db4cf" stroke-width="3"/>` : area(target.start - 1, Math.min(end, target.end), 0, 32, "#dfe8f3")) : ""}
 ${(r.layers || [r]).map(layer).join("")}
 </svg></div>`;
}
/* A query that can never match must not read as an absent event. */
function searchProblem(q, base) {
    if (q && !/^(?:[1-9]\d*)?[MIDNSHP=X]$/.test(q))
        return [
            "query",
            t(
                "Enter one operation, with its length first if needed. For example 30S, 2D or N.",
                "Saisissez une seule opération, précédée au besoin de sa longueur. Par exemple 30S, 2D ou N.",
            ),
        ];
    if ($("#base").validity.badInput || !/^\d*$/.test(base))
        return [
            "base",
            t("Enter the position as a whole number.", "Saisissez la position sous forme de nombre entier."),
        ];
    if (base !== "" && q && !/[DNIS]$/.test(q))
        return [
            "query",
            t(
                "A position applies to D, N, I and S only. Clear it to search for another operation.",
                "La position s’applique uniquement à D, N, I et S. Effacez-la pour chercher une autre opération.",
            ),
        ];
    return [];
}
const updateMatches = (reuse = false) => keepFocus(() => drawMatches(reuse));
function drawMatches(reuse = false) {
    const q = String(filters.query || "")
            .trim()
            .toUpperCase(),
        base = filters.base ?? "",
        f = filters.flag;
    const [invalid, problem] = searchProblem(q, base);
    for (const id of ["query", "base"]) {
        const field = $("#" + id);
        field.ariaInvalid = id === invalid ? "true" : null;
        if (id === invalid) field.setAttribute("aria-describedby", "searchProblem");
        else field.removeAttribute("aria-describedby");
    }
    if (problem) {
        matches = [];
        $("#matches").innerHTML =
            `<div class="notice warn" role="alert" id="searchProblem">${esc(problem)}</div>`;
        $("#observations").replaceChildren();
        return;
    }
    if (!reuse)
        matches = inspection.rows.filter((r) => {
            if (filters.index != null && filters.index !== r.index) return false;
            if (filters.subset && r.shown !== (filters.subset === "shown")) return false;
            if (filters.hp !== "" && filters.hp != null && Number(filters.hp) !== r.hp) return false;
            if (f?.ps != null && r.ps !== f.ps) return false;
            if (f?.kind === "target") return r.target_class === "exact";
            if (joined[f?.kind]) {
                const [first, last] = joinedEnds(f);
                return r.audit_events.some(
                    ([kind, left, n, side]) =>
                        kind === f.kind && left === first && n === last && (!f.side || side === f.side),
                );
            }
            if (!q && base === "") return true;
            if (!f && base === "")
                return [...r.cigar.matchAll(/(\d+)([MIDNSHP=X])/g)].some(
                    ([, n, k]) => q === k || q === n + k,
                );
            return r.audit_events.some(
                ([kind, left, n, side, window = 1]) =>
                    window === (f?.window || 1) &&
                    (!q || q === kind || q === n + kind) &&
                    (base === "" || Number(base) === left + (kind === "D" || kind === "N" ? 1 : 0)) &&
                    (!f?.side || side === f.side),
            );
        });
    selected = Math.min(selected, Math.max(0, matches.length - 1));
    const n = matches.length,
        r = matches[selected],
        shown = matches.filter((r) => r.shown).length;
    $("#matches").innerHTML =
        `<div class="between rule"><strong>${n} ${t("matches", "résultats")} · ${shown} ${t("displayed", "affichées")} · ${n - shown} ${t("omitted", "omises")}</strong>
 <div class="line">${btn("prev", t("Previous", "Précédente"), "small", "", selected ? "" : "disabled")} ${n ? selected + 1 : 0} / ${n} ${btn("next", t("Next", "Suivante"), "small", "", selected + 1 < n ? "" : "disabled")}</div></div>`;
    const low = Math.max(0, selected - 5);
    $("#observations").innerHTML = r
        ? `<section class="card stack"><div class="between"><h2>${groupName(r.hp)} · ${esc(r.ps)} · MAPQ ${r.mapq} · ${r.reverse ? "−" : "+"}</h2>${chip(r.shown ? t("Displayed", "Affichée") + " #" + r.display_index : t("Omitted", "Omise"), r.shown ? "ok" : "warn")}</div>
 <div class="line"><strong>${r.start}–${r.end}</strong> ${r.target_class ? chip(targetClass(r.target_class)) : ""} ${r.ps_tag != null ? chip("PS " + r.ps_tag) : ""}</div>
 ${strip(r)}<code>${esc(r.cigar)}</code><p class="sub">${t("D is a deletion. N is a reference skip. Position filters use observed D/N starts and I/S boundaries in the parent window.", "D désigne une délétion, N un saut. La position filtre les débuts de D/N et les bornes de I/S de la fenêtre parente.")}</p></section>
 <div class="card">${table(
     [
         "#",
         t("Group", "Groupe"),
         t("Start", "Début"),
         t("End", "Fin"),
         "MAPQ",
         t("Target", "Cible"),
         t("Displayed", "Affichée"),
     ],
     matches
         .slice(low, low + 12)
         .map((a, i) =>
             tr(
                 [
                     btn("row:" + (i + low), String(i + low + 1), "small"),
                     groupName(a.hp) + " " + esc(a.ps),
                     a.start,
                     a.end,
                     a.mapq,
                     esc(targetClass(a.target_class)) || "—",
                     a.shown ? "#" + a.display_index : "—",
                 ],
                 i + low === selected,
             ),
         ),
 )}</div>`
        : `<div class="notice">${t("No matching alignments. Try clearing one filter.", "Aucune lecture correspondante. Essayez de retirer un filtre.")}</div>`;
}

function compare() {
    if (!panel) return needPanel();
    const track = (p, l) => `<div class="grid">
 <section class="stack"><div class="between"><div><h2>${l} · ${esc(p.job.names.bam)}</h2><p class="sub">${esc(phaseLabel(p.report.phase.method))} · MAPQ ≥ ${p.job.settings.mapq} · ${t("Peak", "Pic")} ${p.report.preflight.max_depth}× · ${t("Scale", "Échelle")} 0–${p.report.preflight.depth_limit}×</p></div>${btn("export:" + (l === "A" ? "panel" : "comparison"), t("Export", "Exporter") + " " + l, "small", "export")}</div>
 <div class="card figure">${display(p)}</div>${notices(p.report, p.warnings_fr)}</section>
 <aside class="card summary"><h3>${l} · ${esc(p.job.names.bam)}</h3>${totals(p)}${groups(p)}</aside>
 </div>`;
    return `<div class="stack"><div class="between"><div><strong class="mono">${esc(panel.report.preflight.region)}</strong><p class="sub">${t("Evidence shows the reads in track A.", "L’onglet Lectures concerne la piste A.")}</p></div><div class="actions">
 ${btn("trackB", t("Configure track B", "Configurer la piste B"), "primary", "plus")}${panel.job.settings.region === "syn1:1001-1360" && panel.job.settings.phase === "hp" ? btn("demoB", t("Synthetic B · WhatsHap", "B synthétique · WhatsHap")) : ""}</div></div>
 <div class="notice">${comparison ? t("Matched reference and interval. Independent depth scales. Rows and HP labels are not paired across tracks.", "Référence et région communes. Échelles de profondeur indépendantes. Les lignes et les HP ne sont pas appariés.") : t("Choose a second BAM or CRAM with the same FASTA and interval or reassign a working copy with WhatsHap.", "Choisissez un second BAM ou CRAM avec les mêmes FASTA et région ou réassignez une copie de travail avec WhatsHap.")}</div>
 ${track(panel, "A")}${comparison ? track(comparison, "B") : ""}</div>`;
}
function control(key, label, type = "text", data = draft.settings, attr = "setting") {
    const val = data[key];
    return type === "check"
        ? `<label class="check"><input data-${attr}="${key}" type="checkbox" ${val ? "checked" : ""}>${esc(label)}</label>`
        : `<label>${esc(label)}<input type="${type}" data-${attr}="${key}" value="${esc(val)}" ${type === "number" ? 'step="any"' : ""} autocomplete="off"></label>`;
}
/* PLATE EDITOR */
function studio() {
    if (designTab && jobs.length) return designer();
    if (!jobs.length)
        return `<div class="card stack"><h2>${t("Start a plate", "Créer une planche")}</h2><p>${t("Add a rendered panel or build the six-panel synthetic example.", "Ajoutez un panneau ou composez l’exemple synthétique de six panneaux.")}</p><div class="line">${panel ? btn("add", t("Add active panel", "Ajouter le panneau actif"), "primary", "plus") : start()}</div></div>`;
    const opt = (key, label, type = "number") => control(key, label, type, options, "layout");
    const when = (current) => `data-plate="${current}" ${plateCurrent() === current ? "" : "hidden"}`;
    return `<div class="stack"><div class="twins">
 <section class="card compact"><div class="between"><h2>${jobs.length} / 26 ${t("panels", "panneaux")}</h2>${panel ? btn("add", t("Add active panel", "Ajouter le panneau actif"), "bare", "plus") : ""}</div>
 <div>${jobs
     .map(
         (
             j,
             i,
         ) => `<div class="line list-item" draggable="true" data-index="${i}"><strong class="swatch">${letter(i)}</strong><div class="grow"><b>${esc(j.settings.title || j.names.bam)}</b><div class="sub">${esc(j.zoom || j.settings.region)} ${j.zoom ? " · " + t("Linked detail", "Zoom lié") : ""}</div></div>
 <div class="actions">${square("activate:" + i, t("Open in Explore", "Ouvrir dans Explorer"), "explore")}${square("job:" + i, t("Edit", "Modifier"), "edit")}${i ? square("up:" + i, t("Move up", "Monter"), "up") : ""}${i + 1 < jobs.length ? square("down:" + i, t("Move down", "Descendre"), "down") : ""}${square("remove:" + i, t("Remove", "Retirer"), "close")}</div></div>`,
     )
     .join("")}</div>
 </section><div class="stack"><section class="card stack"><div class="between"><h2>${t("Plate layout", "Mise en page")}</h2>${options.frames ? chip(t("Free layout","Placement libre")) : ""}</div>
 <div class="line">${btn("design:style",t("Style all panels","Style de tous les panneaux"),"", "edit")}${btn("design:layout",t("Arrange panels","Disposition des panneaux"),"","studio")}</div>${opt("title", t("Title", "Titre"), "text")}<div class="editor-grid">${options.frames ? "" : opt("columns", t("Columns", "Colonnes"))}${opt("width_mm", t("Width (mm)", "Largeur (mm)"))}${options.frames ? "" : opt("panel_height_mm", t("Panel height (mm)", "Hauteur par panneau (mm)"))}${opt("dpi", "PNG · dpi")}${opt("shared_depth", t("Shared depth", "Profondeur commune"), "check")}${opt("legend", t("Legend", "Légende"), "check")}</div>${btn("compose", t("Compose plate", "Composer la planche"), "primary", "studio")}</section>
 <div class="card compact">
 ${panel ? `<label class="check"><input type="checkbox" id="includeViews" ${includeViews?"checked":""}>${t("Include open tracks and verified export settings","Inclure les pistes ouvertes et les réglages d’export vérifiés")}</label>` : ""}
 ${btn("save", t("Save revision", "Enregistrer la révision"), "", "studio", when(true))}<small ${when(false)}>${t("Compose before saving a revision.", "Composez la planche avant d’enregistrer.")}</small></div></div></div>
 <div id="plateArea">${plate ? `<section class="stack"><div class="between"><h2>${t("Plate preview", "Aperçu de la planche")}</h2>${btn("export:plate", t("Export plate", "Exporter la planche"), "primary", "export", when(true))}</div><div class="notice warn" ${when(false)}>${t("This is the previous version. Compose again to save or export your changes.", "Ceci est la version précédente. Recomposez la planche pour enregistrer ou exporter vos modifications.")}</div><div class="figure card">${display(plate)}</div>${printReport(plate)}${notices(plate.report,plate.warnings_fr)}${plateLegend(plate)}</section>` : ""}</div></div>`;
}
const outputs = () => ({ panel, comparison, plate: plateCurrent() ? plate : null });
// Each track keeps its own draft and last verified export. Explore, Evidence
// and the plate always use the source panel, even while a draft is open.
const exportCopy = (base) => base?.styled || base;
const printValues = (base) => {
    const s = exportCopy(base).job.settings;
    return Object.fromEntries(config.exportStyle.map((key) => [key, s[key]]));
};
const styleChanged = (base) => !!base.printDraft &&
    config.exportStyle.some((key) => base.printDraft[key] !== exportCopy(base).job.settings[key]);
function printControls(base) {
    const s = base.printDraft;
    const field = (key, label, type = "number") => control(key, label, type, s, "print");
    const colorField = (key, label) => `<label>${esc(label)}
        <input data-print="${key}" type="color" value="${esc(s[key])}">
        <span class="hex" aria-hidden="true">${esc(s[key].toUpperCase())}</span></label>`;
    return `<aside class="card compact" id="printControls" aria-labelledby="printHeading">
 <div class="between"><h2 id="printHeading">${t("Figure settings", "Réglages de la figure")}</h2>
 ${square("resetPrint", t("Restore original figure", "Rétablir la figure d’origine"), "reset")}</div>
 <p class="sub">${t("Changes apply to this export only. Explore and your plate stay as they are.", "Seul cet export change. Le panneau dans Explorer et la planche restent intacts.")}</p>
 <label>${t("Figure title", "Titre de la figure")}<input type="text" data-print="title" value="${esc(s.title)}" maxlength="100" placeholder="${t("Optional", "Facultatif")}" autocomplete="off"></label>
 <div class="thirds presets" role="group" aria-label="${t("Print width", "Largeur imprimée")}">
 ${[90, 135, 180].map((w) => btn("printWidth:" + w, w + " mm", "small")).join("")}</div>
 <div class="editor-grid">
 ${field("width_mm", t("Width (mm)", "Largeur (mm)"))}${field("height_mm", t("Height (mm)", "Hauteur (mm)"))}
 ${field("dpi", t("PNG resolution (dpi)", "Résolution PNG (ppp)"))}
 <label>${t("Text (pt)", "Texte (pt)")}<input type="number" step="any" data-print="font_pt" value="${esc(s.font_pt)}" placeholder="Auto"></label>
 </div>
 <div class="rule fill-setting">
 <label for="rowFill">${t("Row fill", "Hauteur des traits")}</label><output for="rowFill" id="fillValue"></output>
 <input id="rowFill" type="range" min="0.2" max="1" step="0.01" value="${s.row_fill}" data-print="row_fill">
 </div>
 <div class="thirds inks">${colorField("hp1", "HP1")}${colorField("hp2", "HP2")}${colorField("grey", t("Unphased", "Sans phase"))}</div>
 <div class="print-checks">${field("grayscale", t("Grayscale", "Niveaux de gris"), "check")}
 ${field("labels", t("Labels", "Libellés"), "check")}
 ${field("depth_by_hp", t("Depth by haplotype", "Profondeur par haplotype"), "check")}</div>
 <div class="rule compact">
 ${btn("proof", t("Update preview", "Actualiser l’aperçu"), "primary", "check", 'aria-keyshortcuts="Control+Enter"')}
 ${btn("finishPrint", t("Back to export", "Retour à l’export"), "", "export")}
 </div>${styleButtons()}</aside>`;
}
function refreshPrintControls() {
    const base = outputs()[output], s = base.printDraft, changed = styleChanged(base);
    for (const el of $$("[data-do^='printWidth:']"))
        el.setAttribute("aria-pressed", Number(el.dataset.do.split(":")[1]) === s.width_mm);
    $("#fillValue").textContent = Math.round(s.row_fill * 100) + "%";
    for (const el of $$(".inks input")) {
        el.disabled = s.grayscale;
        el.nextElementSibling.textContent = el.value.toUpperCase();
    }
    $("#pendingPrint").hidden = !changed;
    const preview = $('[data-do="proof"]'), finish = $('[data-do="finishPrint"]');
    preview.disabled = !changed;
    preview.classList.toggle("primary", changed);
    finish.classList.toggle("primary", !changed);
    $('[data-do="finishPrint"] span').textContent = changed
        ? t("Discard pending edits", "Annuler les modifications en attente")
        : t("Back to export", "Retour à l’export");
    $('[data-do="resetPrint"]').disabled = !changed && !base.styled;
}
async function updatePreview() {
    const base = outputs()[output];
    if (!base?.printDraft || !styleChanged(base)) return;
    const next = await run("restyle", { id: base.id, settings: base.printDraft },
        t("Preparing the export preview", "Préparation de l’aperçu avant export"));
    base.styled = next;
    base.printDraft = printValues(base);
    lastSaved = null;
    draw();
    $("#printPreview").focus({ preventScroll: true });
    $("#printPreview").scrollIntoView({ block: "nearest" });
}
function printPreview(base) {
    const r = exportCopy(base), p = r.report.preflight, png = p.exports.png;
    return `<section class="figure card" id="printPreview" tabindex="-1" aria-label="${t("Export preview", "Aperçu avant export")}">
 <div class="between print-head"><span class="line">${icon("check")}${base.styled ? t("Verified export copy", "Copie d’export vérifiée") : t("Original figure", "Figure d’origine")}</span>
 <div class="line">${btn("printZoom", "2×", "small", "", `aria-pressed="false" aria-label="${t("Enlarge preview", "Agrandir l’aperçu")}"`)}</div></div>
 <div class="pending-print" id="pendingPrint" role="status" hidden>${t("Changes pending. This preview still shows the last verified figure.", "Modifications en attente. L’aperçu montre encore la dernière figure vérifiée.")}</div>
 ${display(r)}
 <div class="caption between"><b>${p.width_mm} × ${p.height_mm} mm</b><span>PNG · ${png.width_px} × ${png.height_px} px · ${png.dpi} ${t("dpi", "ppp")}</span></div>
 </section>`;
}
function receipt() {
    return lastSaved
        ? `<div class="notice"><b>${t("Saved", "Enregistré")} · ${esc(lastSaved.name)}</b><br>${lastSaved.files.map(esc).join(" · ")}</div>`
        : "";
}
function exportsPage() {
    const source = outputs();
    if (!source[output]) output = Object.keys(source).find((k) => source[k]);
    const base = source[output], r = exportCopy(base);
    if (!r)
        return jobs.length
            ? btn("nav:studio", t("Compose the plate", "Composer la planche"), "primary", "studio")
            : needPanel();
    return `<div class="stack"><div class="between"><div class="line">${Object.keys(source)
        .map((k, i) =>
            source[k]
                ? btn(
                      "export:" + k,
                      [t("Panel A", "Panneau A"), t("Track B", "Piste B"), t("Plate", "Planche")][i],
                      k === output ? "primary" : "",
                  )
                : "",
        )
        .join("")}</div>${base.job && !base.printDraft ? `<div class="line">${btn("addExport",t("Add this version to plate","Ajouter cette version à la planche"),"", "plus")}${btn("customize", t("Customize figure", "Personnaliser la figure"), "", "edit")}</div>` : base===plate ? btn("design:style",t("Customize plate","Personnaliser la planche"),"","edit") : ""}</div>${receipt()}
 <div class="grid print-grid"><div class="stack">${base.job ? printPreview(base) : `<div class="figure card">${display(r)}</div>`}${notices(r.report, r.warnings_fr)}${base.job ? "" : printReport(r)+plateLegend(r)}
 <details class="card"><summary>${t("Methods", "Méthodes")} · EN</summary><pre>${esc(r.methods)}</pre></details></div>
 ${base.printDraft ? printControls(base) : saveControls(base)}</div></div>`;
}
function saveControls(base) {
    return `<aside class="card stack">
 <h2>${t("Complete bundle", "Archive complète")}</h2><p>${t("All three formats, methods and verification files. Keep this folder together for replay.", "Les trois formats, les méthodes et les fichiers de contrôle. Conservez le dossier complet.")}</p>
 ${btn("archive", t("Save verified bundle", "Enregistrer l’archive vérifiée"), "primary", "export")}
 <div class="rule stack"><h3>${t("Article files", "Fichiers pour l’article")}</h3>
 <div class="line">${["pdf", "svg", "png"].map((k) => `<label class="check"><input type="checkbox" value="${k}" name="formats" ${formats.includes(k) ? "checked" : ""}>${k.toUpperCase()}</label>`).join("")}</div>
 ${btn("article", t("Save selection", "Enregistrer la sélection"))}</div><p class="sub">${t("Files are checked against the engine report at save time. Check labels, coordinates and annotations before sharing.", "Les fichiers sont contrôlés à l’enregistrement. Relisez les libellés, coordonnées et annotations avant tout partage.")}</p>
 ${base.styled ? btn("resetPrint", t("Restore original figure", "Rétablir la figure d’origine"), "bare", "reset") : ""}
 </aside>`;
}
function modal(title, body, controls) {
    dialog.innerHTML = `<div class="between dialog-head"><h2 id="editorTitle">${esc(title)}</h2>${square("dismissEditor", t("Close", "Fermer"), "close")}</div><div class="dialog-body stack"><div class="notice warn" hidden id="editorError"></div>${body}</div><div class="between dialog-foot">${btn("dismissEditor", t("Close", "Fermer"))}${controls || ""}</div>`;
    if (!dialog.open) dialog.showModal();
}
function editor(job, action = "render", index = -1) {
    draft = copy(job || { settings: config.defaults, names: {} });
    touched = false;
    mode = action;
    editIndex = index;
    const field = (k, en, fr, type = "number") => control(k, t(en, fr), type);
    const section = (name, fields) =>
        `<details><summary>${name}</summary><div class="editor-grid">${fields.map((args) => field(...args)).join("")}</div></details>`;
    const compare = action === "compare";
    const title = compare
        ? t("Configure track B", "Configurer la piste B")
        : action === "job"
          ? t("Edit panel ", "Modifier le panneau ") + letter(index)
          : t("Panel settings", "Paramètres du panneau");
    modal(
        title,
        `<div id="files" class="files compact"></div>
 <div class="editor-grid">
 ${field("region", "Region · 1-based inclusive", "Région · bornes incluses dès 1", "text")}
 ${field("deletion", "Target deletion · optional", "Délétion cible · facultative", "text")}
 <label>${t("Phasing", "Phasage")}<select data-setting="phase"><option value="hp">${t("Use existing HP tags", "Utiliser les tags HP")}</option><option value="whatshap" ${draft.settings.phase === "whatshap" ? "selected" : ""}>WhatsHap</option></select></label>
 ${control("sample", t("VCF sample · optional", "Échantillon VCF · facultatif"), "text", draft, "source")}</div>
 <p class="sub">${t("Example: syn1:1001-1360 and 1157-1220. A VCF annotates sites. Reassignment requires WhatsHap, phased variants and the matching reference.", "Exemple : syn1:1001-1360 et 1157-1220. Un VCF annote les sites. La réassignation nécessite WhatsHap, des variants phasés et la référence correspondante.")}</p>
 <div class="thirds">${field("mapq", "MAPQ ≥", "MAPQ ≥")}${field("per_hp", "Rows per HP", "Lignes par HP")}${field("seed", "Seed", "Graine")}</div>
 ${field("all_reads", "Show all eligible reads", "Afficher toutes les lectures éligibles", "check")}
 ${field("title", "Figure title", "Titre de la figure", "text")}
 ${control("zoom", t("Linked detail · optional subregion of the parent", "Zoom lié · sous-région facultative du parent"), "text", draft, "source")}
 ${section(t("Structural events, linked window and genes", "Événements structuraux, fenêtre liée et gènes"), [
     ["inversion", "Inversion · start-end", "Inversion · début-fin", "text"],
     ["duplication", "Tandem duplication · start-end", "Duplication en tandem · début-fin", "text"],
     ["insertion", "Insertion · position:length", "Insertion · position:longueur", "text"],
     ["translocation", "Translocation · position,position", "Translocation · position,position", "text"],
     ["partner", "Linked window · region", "Fenêtre liée · région", "text"],
     ["transcripts", "Genes or transcripts to draw", "Gènes ou transcrits à dessiner", "text"],
 ])}
 ${section(t("Eligibility and phasing", "Éligibilité et phasage"), [
     ["unphased", "Unphased row limit", "Lignes sans phase"],
     ["anchor", "Flank length (bp)", "Ancrage (pb)"],
     ["tolerance", "Tolerance (bp)", "Tolérance (pb)"],
     ["probes", "Probe positions", "Positions sondées", "text"],
     ["split_reads", "Join split reads (supplementary)", "Réunir les lectures scindées (supplémentaires)", "check"],
     ["exclude_duplicates", "Exclude duplicates", "Exclure les doublons", "check"],
     ["exclude_qcfail", "Exclude QC failures", "Exclure les échecs QC", "check"],
     ["exclude_mapq255", "Exclude MAPQ 255", "Exclure MAPQ 255", "check"],
     ["ignore_rg", "WhatsHap · ignore read groups", "WhatsHap · ignorer les groupes", "check"],
     ["exclude_target", "WhatsHap · exclude target", "WhatsHap · exclure la cible", "check"],
     ["annotate_vcf", "Annotate VCF sites", "Annoter les sites VCF", "check"],
 ])}
 ${section(t("Events and mismatches", "Événements et bases différentes"), [
     ["mismatches", "Show mismatches", "Bases différentes", "check"],
     ["min_depth", "Minimum depth", "Profondeur minimale"],
     ["min_alt", "Minimum alternate count", "Minimum de bases alternatives"],
     ["min_fraction", "Minimum fraction", "Fraction minimale"],
     ["min_baseq", "Minimum base quality", "Qualité de base minimale"],
     ["clip_after", "Guide after base", "Repère après la base"],
     ["clips", "Soft clips", "Soft clips", "check"],
     ["min_clip", "Minimum clip (bp)", "Clip minimal (pb)"],
     ["insertions", "Insertions", "Insertions", "check"],
     ["min_ins", "Minimum insertion (bp)", "Insertion minimale (pb)"],
 ])}
 ${section(t("Size, colours and depth", "Taille, couleurs et profondeur"), [
     ["width_mm", "Width (mm)", "Largeur (mm)"],
     ["height_mm", "Height (mm)", "Hauteur (mm)"],
     ["dpi", "PNG · dpi", "PNG · dpi"],
     ["row_fill", "Row fill (0.2–1)", "Hauteur relative (0,2–1)"],
     ["font_pt", "Font size (pt)", "Corps (pt)"],
     ["tick_step", "Tick interval", "Intervalle des graduations"],
     ["hp1", "HP1", "HP1", "color"],
     ["hp2", "HP2", "HP2", "color"],
     ["grey", "Unphased", "Sans phase", "color"],
     ["depth_max", "Depth limit", "Limite de profondeur"],
     ["depth_scale", "Depth scale", "Échelle de profondeur", "check"],
     ["depth_by_hp", "Stack by HP", "Empiler par HP", "check"],
     ["labels", "HP labels", "Libellés HP", "check"],
     ["grayscale", "Grayscale", "Niveaux de gris", "check"],
 ])}`,
        btn(
            "apply",
            compare
                ? t("Compare", "Comparer")
                : action === "job"
                  ? t("Update panel", "Mettre à jour")
                  : t("Render panel", "Générer le panneau"),
            "primary",
            "check",
        ),
    );
    files();
    $("[data-setting=region]").placeholder = "syn1:1001-1360";
    $("[data-setting=deletion]").placeholder = "1157-1220";
    const showAll = $("[data-setting=all_reads]");
    const updateLimits = () => {
        $("[data-setting=per_hp]").disabled = $("[data-setting=unphased]").disabled = showAll.checked;
    };
    showAll.addEventListener("change", updateLimits);
    updateLimits();
    dialog.scrollTop = 0;
}
const files = () => keepFocus(drawFiles);
// Only a hint. The engine reads the actual format from the file.
const isCram = () => /\.cram$/i.test(draft.names.bam || "");
const ROLES = { bam: "BAM / CRAM", fasta: "FASTA", bed: "BED", genes: "GTF / GFF3", vcf: "VCF" };
function drawFiles() {
    const required = { bam: true, fasta: isCram() };
    $("#files").innerHTML =
        Object.keys(ROLES)
            .map(
                (
                    k,
                ) => `<div class="line">${btn("pick:" + k, ROLES[k] + (required[k] ? " *" : "") + "    ·    " + (draft.names[k] || t("Choose…", "Choisir…")), "grow", "open")}
 ${k === "bam" ? btn("contigs", "Contigs", "small", "", draft.bam ? "" : "disabled") : draft[k] ? square("unpick:" + k, t("Remove", "Retirer"), "close") : ""}</div>`,
            )
            .join("") +
        (required.fasta && !draft.fasta
            ? `<p class="sub">${t("CRAM needs the reference FASTA used to create it. Contigs are available without it.", "Un CRAM nécessite le FASTA de référence utilisé pour le créer. Les contigs restent accessibles sans lui.")}</p>`
            : "") +
        '<div id="contigs" hidden></div>';
}

const defaults = () => ({
    columns: 2,
    width_mm: 180,
    panel_height_mm: 46,
    dpi: 600,
    shared_depth: true,
    legend: true,
    title: "",
});
function editPlate() {
    lastSaved = null;
    go("studio", false);
}
function move(from, to) {
    if (from < 0 || to < 0 || from >= jobs.length || to >= jobs.length || to === from) return;
    jobs.splice(to, 0, ...jobs.splice(from, 1));
    editPlate();
    $('[data-do="job:' + to + '"]')?.focus();
}
const choose = (kind) =>
    run("pick", { kind, lang }, t("Choose in the system dialog", "Choisissez dans la fenêtre système"));
async function pickFile(kind) {
    const x = await choose(kind);
    if (!x.cancelled) {
        touched = true;
        draft[kind] = x.handle;
        draft.names[kind] = x.name;
        files();
    }
}
function readValue(el) {
    if (el.type === "checkbox") return el.checked;
    if (el.type === "number") {
        if (el.validity.badInput)
            throw Error(t("Check the numeric fields.", "Vérifiez les valeurs numériques."));
        return el.value === "" ? null : el.valueAsNumber;
    }
    return el.value.trim();
}
/* The current result stays until its replacement is complete. A failed job stays in the editor. */
async function replace(op, data, label) {
    try {
        return await run(op, data, label);
    } catch (e) {
        if (!dialog.open && !["cancelled", "closed"].includes(e.code)) editor(data.job, op);
        throw e;
    }
}
async function render(job, kept = false) {
    const next = await replace("render", { job }, t("Rendering panel", "Génération du panneau"));
    clearPanel();
    lastJob = null;
    panel = { ...next, kept };
    if (trackB?.settings.region !== panel.job.settings.region) trackB = null;
    dialog.close();
    output = "panel";
    go("explore");
}
async function second(job, kept = false) {
    trackB = job;
    if (!panel) throw Error(t("Render panel A again first.", "Générez d’abord de nouveau le panneau A."));
    const next = await replace(
        "compare",
        { id: panel.id, job },
        t("Checking the reference and rendering B", "Contrôle de la référence et calcul de B"),
    );
    comparison = { ...next, kept };
    lastSaved = null;
    dialog.close();
    go("compare");
}
async function compose() {
    go("studio", false);
    plate = await run("compose", { jobs, options }, t("Composing the plate", "Composition de la planche"));
    lastSaved = null;
    jobs = copy(plate.jobs);
    options = copy(plate.options);
    output = "plate";
    go("studio", false);
    $("#plateArea").scrollIntoView({ block: "start" });
}
async function restore(demo) {
    if (
        jobs.length &&
        !confirm(t("Replace the current plate?", "Remplacer la planche actuelle ?"))
    )
        return;
    const binding = demo ? null : await choose("project");
    if (binding?.cancelled) return;
    const plan = await run(
        demo ? "demo_plate" : "open",
        demo ? {} : { project: binding.handle },
        t("Opening the plate", "Ouverture de la planche"),
    );
    resetDesigner();
    jobs = plan.jobs;
    options = plan.options;
    if (panel && !plan.views?.length) includeViews = false;
    if (!demo && plan.views?.length) {
        for (const [i,view] of plan.views.entries()) {
            if (i===0) await render(view.job,true);
            else await second(view.job,true);
            const base = i===0 ? panel : comparison;
            if (view.style) {
                base.styled = await run("restyle",{id:base.id,settings:view.style},
                    t("Restoring export settings","Restauration des réglages d’export"));
                base.styled.kept = true;
            }
        }
    }
    await compose();
    savedPlan = planKey();
}
async function save(kind) {
    const revision = kind === "save",
        article = kind === "article";
    const target = revision ? plate : exportCopy(outputs()[output]);
    if (article && !formats.length)
        throw Error(t("Select at least one format.", "Sélectionnez un format."));
    const dest = await choose("output");
    if (dest.cancelled) return;
    const data = { id: target.id, output: dest.handle };
    if (revision && includeViews) {
        data.views = [panel,comparison].filter(Boolean).map(r=>({ id:r.id, style:r.styled?.id }));
    }
    if (article) Object.assign(data, { article, formats });
    const saved = await run(
        revision ? "save" : "export",
        data,
        t("Checking and saving files", "Vérification et enregistrement"),
    );
    if (revision) {
        savedPlan = plain([target.jobs, target.options]);
        if (includeViews) for (const r of [panel,comparison].filter(Boolean)) {
            r.kept = true;
            if (r.styled) r.styled.kept = true;
        }
    }
    else lastSaved = saved;
    if (kind === "archive") target.kept = true;
    go(page);
    message(
        (revision ? t("Private revision saved", "Révision privée enregistrée") : t("Saved", "Enregistré")) +
            " · " +
            dest.name +
            " / " +
            saved.name,
    );
}
function setZoom(next) {
    const v = $(".viewport"),
        img = $("#drawing");
    if (!v || !img) return;
    const center = (v.scrollLeft + v.clientWidth / 2) / img.offsetWidth;
    zoom = Math.max(1, Math.min(8, next));
    img.style.width = zoom * 100 + "%";
    v.scrollLeft = center * img.offsetWidth - v.clientWidth / 2;
    $("[data-do=fit] span").textContent = Math.round(zoom * 100) + "%";
}
function help() {
    modal(
        t("Quick guide", "Guide rapide"),
        `<h3>${t("From alignments to figure", "Des alignements à la figure")}</h3>
 <p>${t("Open BAM or CRAM starts a local file dialog. Enter a region with both endpoints included. A missing index is built in temporary storage. Add the reference for base differences. It is required for CRAM. Choose WhatsHap explicitly to reassign reads on a working copy.", "Ouvrir un BAM ou CRAM lance un sélecteur local. Les deux bornes de la région sont incluses. Un index manquant est créé en zone temporaire. Ajoutez la référence pour les différences de bases. Elle est obligatoire pour un CRAM. Sélectionnez WhatsHap pour réassigner les lectures sur une copie de travail.")}</p>
 <p>${t("Run the 64 bp example. Under Evidence search for 57D, then choose Omitted. All four matches remain. Returning to Explore preserves the figure. D marks a deletion, N a reference skip, and dotted lines project unaligned sequence.", "Lancez l’exemple de 64 pb. Dans Lectures, recherchez 57D, puis choisissez Omises. Les quatre résultats restent. Le retour à Explorer préserve la figure. D désigne une délétion, N un saut, les pointillés projettent la séquence non alignée.")}</p>
 <p>${t("Add panels to Studio. Save a private revision to reproduce the plate. In Export save a complete bundle for verification. Keep your inputs, projects and exports on approved local storage.", "Ajoutez vos panneaux au Studio. Enregistrez une révision privée pour reproduire la planche. Dans Export, enregistrez l’archive complète pour la vérification. Conservez les fichiers sur un disque local autorisé.")}</p>
 <p>${t("In Export, choose Customize figure for panel A or track B. Adjust the print settings, update the preview and return to Export. The saved files use the verified preview.", "Dans Export, choisissez Personnaliser la figure pour le panneau A ou la piste B. Réglez la mise en page, actualisez l’aperçu et revenez à l’export. Les fichiers reprennent l’aperçu vérifié.")}</p>
 <h3>${t("Keyboard", "Clavier")}</h3><p>Alt + 1–6 · ${t("Navigate", "Naviguer")}<br>Ctrl + Enter · ${t("Apply settings", "Appliquer les paramètres")}<br>← → · ${t("Browse matches", "Parcourir les résultats")}<br>+ / − · Zoom</p>
 <div class="notice">${t("Closing or reloading this tab ends the session. An inactive session ends after 30 minutes, with a warning five minutes earlier.", "Fermer ou recharger cet onglet termine la session. Une session inactive se termine après 30 minutes, avec un avertissement cinq minutes avant.")}</div>`,
        btn("clear", t("Clear workspace", "Vider l’espace"), "danger"),
    );
}
async function action(key) {
    const [a, k] = key.split(":"),
        n = Number(k);
    if (a === "cancel") return cancel();
    if (pending || ended) return;
    message("");
    const error = $("#editorError");
    if (error) error.hidden = true;
    switch (a) {
        case "dismiss":
            return $("#top h1").focus({ preventScroll: true });
        case "lang":
            lang = t("fr", "en");
            return draw();
        case "help":
            return help();
        case "clear":
            if (!confirm(t("Discard unsaved work?", "Abandonner le travail non enregistré ?"))) return;
            await run("clear", {});
            reset();
            dialog.close();
            return go("home");
        case "end":
            if (
                !confirm(
                    t(
                        "End this local session and discard unsaved work?",
                        "Fermer la session et abandonner le travail non enregistré ?",
                    ),
                )
            )
                return;
            try {
                await rpc("close");
            } finally {
                terminate();
            }
            return;
        case "dismissEditor":
            dialog.close();
            draft = null;
            return;
        case "nav":
            if (k === "evidence" && panel) return inspect(page === "evidence" ? filters : {});
            await verify(
                {
                    explore: panel,
                    compare: comparison || panel,
                    studio: plate,
                    export: exportCopy(outputs()[output] || panel || plate),
                }[k],
                k,
            );
            return go(k);
        case "demo":
            return render((await run("demo", { key: demos[n] })).job, true);
        case "blank":
            return editor(null);
        case "new":
            editor(null);
            return pickFile("bam");
        case "toggleRows": {
            await verify(panel, "explore");
            const job = copy(panel.job);
            job.settings.all_reads = !job.settings.all_reads;
            return render(job);
        }
        case "edit":
            return editor(panel.job);
        case "again":
            return editor(lastJob);
        case "pick":
            return pickFile(k);
        case "unpick":
            touched = true;
            draft[k] = "";
            delete draft.names[k];
            return files();
        case "contigs": {
            const { contigs } = await run(
                "contigs",
                { bam: draft.bam },
                t("Reading the file header", "Lecture de l’en-tête du fichier"),
            );
            const box = $("#contigs");
            box.hidden = false;
            box.innerHTML = `<label>${t("Choose a contig, then adjust the interval", "Choisissez un contig puis ajustez la région")}<select id="contig"><option value="">…</option>${Object.entries(
                contigs,
            )
                .map(
                    ([name, size]) =>
                        `<option value="${esc(name)}:1-${Math.min(size, 1000)}">${esc(name)} · ${size}</option>`,
                )
                .join("")}</select></label>`;
            return;
        }
        case "apply":
            for (const el of $$("[data-setting]")) draft.settings[el.dataset.setting] = readValue(el);
            for (const el of $$("[data-source]")) draft[el.dataset.source] = readValue(el);
            if (!draft.bam || !draft.settings.region)
                throw Error(t("Select a BAM or CRAM and enter a region.", "Sélectionnez un BAM ou un CRAM et une région."));
            if (isCram() && !draft.fasta)
                throw Error(
                    t(
                        "CRAM needs its reference. Select the FASTA used to create the file.",
                        "Un CRAM nécessite sa référence. Sélectionnez le FASTA utilisé pour créer le fichier.",
                    ),
                );
            if (mode === "job") {
                jobs[editIndex] = copy(draft);
                dialog.close();
                return editPlate();
            }
            if (mode === "compare") return second(draft);
            return render(draft);
        case "more":
            return setZoom(zoom * 1.5);
        case "less":
            return setZoom(zoom / 1.5);
        case "fit":
            return setZoom(1);
        case "flag": {
            const flag = panel.report.analysis.sampling.flags[n];
            return inspect({
                flag,
                hp: flag.hp,
                // A split read links two alignments. It is not a CIGAR operation to search for.
                query: flag.kind === "target" || joined[flag.kind] ? "" : flag.length + flag.kind,
                base: joined[flag.kind] ? "" : (flag.start ?? flag.after),
            });
        }
        case "plotRow":
            return inspect({ index: n });
        case "inspect":
            return inspect();
        case "prev":
        case "next":
        case "row":
            selected = Math.max(0, a === "row" ? n : selected + (a === "next" ? 1 : -1));
            return updateMatches(true);
        case "resetSearch":
            filters = {};
            selected = 0;
            draw();
            $("#query").focus();
            return;
        case "trackB":
            return editor(comparison?.job || trackB || panel.job, "compare");
        case "demoB":
            return second((await run("demo", { key: "whatshap" })).job, true);
        case "addExport":
        case "add":
        case "detail": {
            if (jobs.length >= 26)
                throw Error(t("A plate can hold 26 panels.", "Une planche est limitée à 26 panneaux."));
            const use = a==="addExport" ? exportCopy(outputs()[output]) : panel;
            await rpc("check", { id: use.id });
            const job = copy(use.job);
            if (a === "detail") {
                const [chr, range] = job.settings.region.split(":");
                const [lo, hi] = range.split("-").map(Number),
                    mid = (lo + hi) / 2;
                const region = prompt(
                    t(
                        "Detail interval. Keep the parent reads and order.",
                        "Région détaillée. Les lectures du parent et leur ordre sont conservés.",
                    ),
                    job.zoom || chr + ":" + Math.floor((lo + mid) / 2) + "-" + Math.ceil((hi + mid) / 2),
                );
                if (!region) return;
                job.zoom = region.trim();
            }
            jobs.push(job);
            belowFrames();
            if (jobs.length === 1) {
                options = defaults();
                options.columns = 1;
                options.width_mm = job.settings.width_mm;
                options.panel_height_mm = job.settings.height_mm;
                options.dpi = job.settings.dpi;
            }
            lastSaved = null;
            go("studio");
            return;
        }
        case "activate":
            return render(copy(jobs[n]));
        case "job":
            return editor(jobs[n], "job", n);
        case "up":
        case "down":
            return move(n, n + (a === "up" ? -1 : 1));
        case "remove":
            jobs.splice(n, 1);
            options.frames?.splice(n,1);
            return editPlate();
        case "open":
        case "demoPlate":
            return restore(a === "demoPlate");
        case "storeStyle":
            return storeStyle();
        case "loadStyle":
            return $("#styleFile").click();
        case "design":
            if (!designTab) return enterDesigner(k);
            designTab=k;
            return draw();
        case "sheetWidth":
            applySheetWidth(n);
            draw();
            return scheduleProof();
        case "unify":
            return applyPlateStyle(jobs[0].settings,false);
        case "revertDesign":
            ({jobs,options}=copy(beforeDesign));
            frameIndex=0;
            draw();
            return scheduleProof();
        case "boxZoom":
            return addDetail();
        case "gridSheet":
            delete options.frames;
            draw();
            return scheduleProof();
        case "freeSheet":
            options.frames ??= gridBoxes();
            draw();
            return scheduleProof();
        case "align": {
            const box=options.frames[frameIndex];
            if (k==="below") {
                const prev=options.frames[frameIndex-1];
                box.x=prev.x;
                box.y=prev.y+prev.height;
            } else {
                if (k==="wide") box.width=options.width_mm;
                box.x=(options.width_mm-box.width)*(k==="center" ? 0.5 : k==="right" ? 1 : 0);
            }
            draw();
            return scheduleProof();
        }
        case "finishDesign":
            clearTimeout(proofTimer);
            designTab="";
            designError="";
            beforeDesign=null;
            return go("studio");
        case "compose":
            return compose();
        case "export":
            await rpc("check", { id: exportCopy(outputs()[k]).id });
            output = k;
            lastSaved = null;
            return go("export");
        case "customize": {
            const base = outputs()[output];
            base.printDraft = printValues(base);
            lastSaved = null;
            draw();
            return $('[data-print="title"]').focus();
        }
        case "printWidth": {
            const field = $('[data-print="width_mm"]');
            field.value = n;
            field.dispatchEvent(new Event("input", { bubbles: true }));
            return;
        }
        case "printZoom": {
            const viewport = $("#printPreview .viewport");
            const enlarged = viewport.classList.toggle("enlarged");
            $('[data-do="printZoom"]').setAttribute("aria-pressed", enlarged);
            viewport.scrollLeft = enlarged ? (viewport.scrollWidth - viewport.clientWidth) / 2 : 0;
            return;
        }
        case "proof":
            return updatePreview();
        case "resetPrint": {
            const base = outputs()[output];
            await rpc("check", { id: base.id });
            delete base.styled;
            if (base.printDraft) base.printDraft = printValues(base);
            lastSaved = null;
            return draw();
        }
        case "finishPrint":
            delete outputs()[output].printDraft;
            draw();
            return $('[data-do="customize"]').focus();
        case "save":
        case "archive":
        case "article":
            return save(a);
    }
}
let acting = false;
async function dispatch(key) {
    if (key === "cancel") return cancel();
    if (key === "keep") return keepAlive(true);
    // Language only redraws the current view. It must neither wait for a
    // navigation check nor release the lock held by that check.
    const exclusive = key !== "lang";
    if (pending || ended || (exclusive && acting)) return;
    if (exclusive) acting = true;
    try {
        if (inFlight && !/^(?:lang|align:.*|design:.*|sheetWidth:.*|unify|freeSheet|gridSheet|revertDesign|boxZoom)$/.test(key))
            await inFlight.catch(() => {});
        await action(key);
    } catch (e) {
        showError(e);
    } finally {
        if (exclusive) acting = false;
    }
}
document.addEventListener("click", (e) => {
    const el = e.target.closest("button[data-do]");
    if (el) dispatch(el.dataset.do);
});
document.addEventListener("input", (e) => {
    const el = e.target;
    if (dialog.contains(el)) touched = true;
    if (el.dataset.print) {
        const draft = outputs()[output].printDraft;
        draft[el.dataset.print] = el.type === "range" ? el.valueAsNumber
            : el.type === "number" && el.validity.badInput ? null
            : el.type === "color" ? el.value.toUpperCase() : readValue(el);
        refreshPrintControls();
    }
    if (el.id === "contig" && el.value) $("[data-setting=region]").value = el.value;
    if (el.dataset.layout) {
        options[el.dataset.layout] = el.type === "number" && el.validity.badInput ? null : readValue(el);
        lastSaved = null;
        // Keep the field being edited. Only show what still applies to the preview.
        for (const part of $$("[data-plate]"))
            part.hidden = (part.dataset.plate === "true") !== plateCurrent();
    }
    if (el.id === "includeViews") includeViews=el.checked;
    if (el.name === "formats") formats = $$("input[name=formats]:checked").map((i) => i.value);
    if (["query", "base", "hp", "subset"].includes(el.id)) {
        const next = Object.fromEntries(
            ["query", "base", "hp", "subset"].map((id) => [id, $("#" + id).value]),
        );
        if (el.id === "subset" && filters.flag) next.flag = filters.flag;
        else if (filters.flag || filters.index != null) {
            $("#matches").previousElementSibling?.querySelector(".chip")?.remove();
        }
        filters = next;
        selected = 0;
        updateMatches();
    }
});
let drag = -1;
document.addEventListener("dragstart", (e) => {
    const item = e.target.closest("[data-index]");
    if (item) {
        drag = Number(item.dataset.index);
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", String(drag));
    }
});
document.addEventListener("dragover", (e) => {
    if (drag >= 0 && e.target.closest("[data-index]")) e.preventDefault();
});
document.addEventListener("drop", (e) => {
    e.preventDefault();
    const item = e.target.closest("[data-index]");
    if (drag >= 0 && item) move(drag, Number(item.dataset.index));
    drag = -1;
});
document.addEventListener("dragend", () => {
    drag = -1;
});
document.addEventListener("keydown", (e) => {
    if (pending || ended) return;
    let key;
    // The number row types other characters on an AZERTY keyboard. AltGr is Ctrl+Alt on Windows.
    const digit = /^(?:Digit|Numpad)(\d)$/.exec(e.code)?.[1],
        alt = e.altKey && !e.ctrlKey && !e.metaKey && !e.getModifierState("AltGraph");
    if (dialog.open) {
        if (e.ctrlKey && e.key === "Enter" && $("[data-do=apply]")) key = "apply";
    } else if (e.ctrlKey && e.key === "Enter" && $("#printControls")) key = "proof";
    else if (alt && pages[digit - 1]) key = "nav:" + pages[digit - 1];
    else if (!e.altKey && !e.ctrlKey && !e.metaKey && !e.target.matches("input,select,textarea")) {
        if (page === "evidence" && inspection) key = { ArrowLeft: "prev", ArrowRight: "next" }[e.key];
        if (page === "explore" && panel)
            key = { "+": "more", "-": "less", 0: "fit" }[digit === "0" && !e.shiftKey ? 0 : e.key];
    }
    if (key) {
        e.preventDefault();
        dispatch(key);
    }
});
draw();
