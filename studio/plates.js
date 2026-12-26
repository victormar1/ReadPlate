/* Plate designer. Drafts never authorize a save. Only the matching engine proof can do that. */
let designTab = "", frameIndex = 0, beforeDesign = null, proofTimer, inFlight = null;
let frameDrag = null, designError = "", includeViews = true;
const styleKeys = config.exportStyle.filter(k => !["title", "width_mm", "height_mm", "dpi"].includes(k));
const inkValues = s => Object.fromEntries(styleKeys.map(k => [k, s[k]]));
const planKey = () => plain([jobs, options]);
function resetDesigner() {
    clearTimeout(proofTimer);
    frameDrag = beforeDesign = null;
    designTab = designError = "";
    frameIndex = 0;
    includeViews = true;
}
function enterDesigner(tab) {
    beforeDesign = copy({ jobs, options });
    frameIndex = 0;
    designTab = tab;
    designError = "";
    go("studio");
    if (!plateCurrent()) scheduleProof();
}
function designStatus() {
    if (designError) return designError;
    if (inFlight) return t("Rendering the revised plate…", "Calcul de la nouvelle planche…");
    if (plateCurrent()) return t("Verified preview", "Aperçu vérifié");
    return t("Changes pending · previous preview", "Modifications en attente · aperçu précédent");
}
function syncProof() {
    if (!$("#designStatus")) return;
    $("#designStatus").textContent = designError || designStatus();
    $("#designStatus").className = plateCurrent() && !inFlight ? "chip" : "chip warn";
    for (const b of $$("[data-needs-proof]")) b.disabled = !plateCurrent() || !!inFlight;
}
function scheduleProof() {
    clearTimeout(proofTimer);
    designError = "";
    lastSaved = null;
    syncProof();
    proofTimer = setTimeout(proveDraft, 700);
}
// Coalesce rapid edits. A response for an older draft can never enable Export for a newer one.
async function proveDraft() {
    if (!designTab || page !== "studio" || ended || pending || frameDrag || inFlight || plateCurrent()) return;
    const sent = planKey();
    const analysisKey = list => plain(list.map(j => ({...j,settings:Object.fromEntries(
        Object.entries(j.settings).filter(([key]) => !config.exportStyle.includes(key))
    )})));
    const reference = plate && analysisKey(jobs) === analysisKey(plate.jobs) ? plate.id : undefined;
    inFlight = rpc("compose", { jobs, options, reference });
    syncProof();
    try {
        const proof = await inFlight;
        if (ended) return;
        plate = proof;
        if (sent === planKey()) {
            jobs = copy(proof.jobs);
            options = copy(proof.options);
            output = "plate";
        }
    } catch (e) {
        if (sent === planKey()) designError = e.message;
        if (withdrawn(e) || e.code === "closed") await showError(e);
    } finally {
        inFlight = null;
        if (page === "studio" && designTab && !ended) {
            if (sent !== planKey() && !plateCurrent()) scheduleProof();
            // Only replace the preview. Keep the current field, focus and selection intact.
            const area = $("#liveProof");
            if (area) {
                for (const url of urls) URL.revokeObjectURL(url);
                urls = [];
                area.innerHTML = proofImage();
                if ($("#canvas") && !frameDrag) $("#canvas").innerHTML=sheetCanvas();
            }
            syncProof();
        }
    }
}
const issueLabels = () => ({
    small_text: t("Text below 5 pt", "Texte inférieur à 5 pt"),
    thin_rows: t("Read strokes below 1 px", "Traits de moins d’un pixel"),
    thin_gaps: t("Row gaps below ½ px", "Interlignes de moins de ½ pixel"),
    outside: t("Text beyond a frame", "Texte hors du cadre"),
    overlap: t("Possible text overlap", "Chevauchement possible des textes"),
    narrow_target: t("Narrow target · add a linked detail", "Cible étroite · ajouter un zoom lié"),
    hidden_labels: t("Hidden labels", "Libellés masqués"),
});
function printReport(proof) {
    const report = proof.report, audit = report.print_check;
    if (!audit) return "";
    const issues = audit.issues, names = issueLabels();
    return `<details class="card compact" id="printReview" ${issues.length ? "open" : ""}>
 <summary>${t("Print check", "Contrôle d’impression")} · ${report.width_mm} × ${Number(report.height_mm.toFixed(1))} mm · ${report.dpi} ${t("dpi", "ppp")} · ${issues.length ? t("Review", "À vérifier") : t("Clear", "Aucun signalement")}</summary>
 ${issues.map(issue => `<div class="between"><b>${issue.panel === "page" ? "Page" : esc(issue.panel)} · ${esc(names[issue.code] || issue.code)}</b>${chip("× " + issue.count, "warn")}</div>`).join("")}
 <p class="sub">${t("Check the PDF at final size. Text positions can vary with fonts.", "Relisez le PDF à taille réelle. La position des textes dépend des polices.")}</p></details>`;
}
const plateLegend = proof => `<details class="card compact"><summary>${t("Manuscript caption", "Légende pour l’article")} · EN</summary><pre>${esc(proof.legend)}</pre></details>`;
function proofImage() {
    if (!plate) return `<p class="card">${t("Preparing preview…", "Préparation de l’aperçu…")}</p>`;
    return `<div class="figure card">${display(plate)}</div>${printReport(plate)}${plateLegend(plate)}${notices(plate.report, plate.warnings_fr)}`;
}
function pagePreset(s, isPlate) {
    const dims = isPlate
        ? { width_mm: options.width_mm, height_mm: options.panel_height_mm, dpi: options.dpi }
        : { width_mm: s.width_mm, height_mm: s.height_mm, dpi: s.dpi };
    return { schema: "readplate.style.v1", settings: { ...inkValues(s), ...dims } };
}
function styleButtons() {
    return `<div class="line rule">
 ${btn("storeStyle", t("Save style", "Enregistrer le style"), "small", "export")}
 ${btn("loadStyle", t("Load style", "Charger un style"), "small", "open")}
 <input hidden type="file" id="styleFile" accept=".json,application/json">
 </div><small>${t("Print settings only. No titles, coordinates, filters or paths.", "Réglages d’impression seuls. Aucun titre, coordonnée, filtre ou chemin.")}</small>`;
}
async function storeStyle() {
    const isPlate = page === "studio";
    const source = isPlate ? jobs[0].settings : outputs()[output].printDraft;
    const documentStyle = pagePreset(source, isPlate);
    const checked = await rpc("style", { document: documentStyle });
    const data = JSON.stringify({schema:documentStyle.schema, settings:checked.settings}, null, 2);
    const link = document.createElement("a");
    link.download = "ReadPlate-style.json";
    link.href = URL.createObjectURL(new Blob([data + "\n"], { type:"application/json" }));
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
function applySheetWidth(width) {
    options.width_mm=width;
    if (!options.frames && options.columns*55>width) options.columns=Math.max(1,Math.floor(width/55));
}
function applyPlateStyle(settings, dimensions = true) {
    for (const job of jobs)
        for (const key of styleKeys)
            if (Object.hasOwn(settings, key)) job.settings[key] = settings[key];
    if (dimensions) {
        if (settings.width_mm != null) applySheetWidth(settings.width_mm);
        options.panel_height_mm = settings.height_mm ?? options.panel_height_mm;
        options.dpi = settings.dpi ?? options.dpi;
    }
    draw();
    scheduleProof();
}
document.addEventListener("change", async (event) => {
    if (event.target.id !== "styleFile") return;
    const field = event.target, file = field.files[0];
    if (!file || pending || ended) return;
    field.value = "";
    try {
        if (file.size > 8192) throw Error();
        const documentStyle = JSON.parse(await file.text());
        if (inFlight) await inFlight.catch(() => {});
        const { settings } = await rpc("style", { document: documentStyle });
        if (!field.isConnected || ended) return;
        if (page === "studio") applyPlateStyle(settings);
        else {
            Object.assign(outputs()[output].printDraft, settings);
            draw();
        }
    } catch (e) {
        message(e.code ? e.message : t("Select a valid ReadPlate style JSON.", "Sélectionnez un style ReadPlate JSON valide."), true);
    }
});
function styleDesk() {
    const s = jobs[0].settings;
    const field = (k, label, type="number") => control(k,label,type,s,"global");
    const pageField = (k, label) => control(k,label,"number",options,"page");
    const mixed = jobs.some(j => styleKeys.some(k => j.settings[k] !== s[k]));
    return `<section class="stack compact">
 <h2>${t("Style all panels", "Style de tous les panneaux")}</h2>
 <p class="sub">${t("Changes affect all panels. Titles, filters and row selection stay in place.", "Chaque réglage modifié s’applique à tous les panneaux. Titres, filtres et tirage restent en place.")}</p>
 <div id="mixNote" ${mixed ? "" : "hidden"}><p class="notice warn">${t("Mixed styles. The controls and saved preset use A.", "Styles différents. Les réglages et le modèle enregistré reprennent A.")}</p>
 ${btn("unify", t("Use A throughout", "Appliquer le style de A"), "small")}</div>
 <div class="thirds presets">${[90,135,180].map(w=>btn("sheetWidth:"+w,w+" mm","small")).join("")}</div>
 <div class="editor-grid">${pageField("width_mm",t("Plate width (mm)","Largeur totale (mm)"))}${options.frames ? "" : pageField("panel_height_mm",t("Grid height (mm)","Hauteur en grille (mm)"))}${pageField("dpi","PNG · dpi")}
 <label>${t("Text (pt)","Texte (pt)")}<input type="number" step="any" data-global="font_pt" value="${esc(s.font_pt)}" placeholder="Auto"></label></div>
 <div class="fill-setting"><label for="globalFill">${t("Row fill","Hauteur des traits")}</label><output id="globalPercent">${Math.round(100*s.row_fill)}%</output>
 <input id="globalFill" type="range" min="0.2" max="1" step="0.01" value="${s.row_fill}" data-global="row_fill"></div>
 <div class="thirds inks">${["hp1","hp2","grey"].map((key,i)=>`<label>${["HP1","HP2",t("Unphased","Sans phase")][i]}<input data-global="${key}" type="color" value="${esc(s[key])}"><span class="hex">${esc(s[key])}</span></label>`).join("")}</div>
 <div class="print-checks">${field("grayscale",t("Grayscale","Niveaux de gris"),"check")}${field("labels",t("Labels","Libellés"),"check")}${field("depth_by_hp",t("Depth by haplotype","Profondeur par haplotype"),"check")}</div>
 ${styleButtons()}</section>`;
}

const roundMM = x => Math.round(x*1000)/1000;
const clamp = (x,lo,hi) => Math.max(lo,Math.min(x,hi));
function gridBoxes() {
    const cols = clamp(Math.floor(options.columns || 1),1,Math.min(jobs.length,4));
    const w = options.width_mm/cols, h = options.panel_height_mm;
    return jobs.map((_,i)=>({x:i%cols*w,y:Math.floor(i/cols)*h,width:w,height:h}));
}
function belowFrames() {
    const frames = options.frames;
    if (!frames) return;
    const y = Math.max(0,...frames.map(f=>f.y+f.height));
    frames.push({x:0,y,width:options.width_mm,height:options.panel_height_mm});
}
function layoutDesk() {
    const box = options.frames?.[frameIndex];
    const field = (k,label) => control(k,label,"number",box,"box");
    return `<section class="stack compact">
 <h2>${t("Arrange panels","Disposition des panneaux")}</h2>
 <div class="line">${btn("gridSheet",t("Grid","Grille"),!box?"primary":"", "studio")}
 ${btn("freeSheet",t("Free layout","Placement libre"),box?"primary":"", "edit")}</div>
 <div class="editor-grid">${control("width_mm",t("Plate width (mm)","Largeur totale (mm)"),"number",options,"page")}
 ${box ? "" : control("columns",t("Columns","Colonnes"),"number",options,"page")+control("panel_height_mm",t("Height (mm)","Hauteur (mm)"),"number",options,"page")}</div>
 <label>${t("Selected panel","Panneau sélectionné")}<select id="boxSelection">${jobs.map((j,i)=>`<option value="${i}" ${frameIndex===i?"selected":""}>${letter(i)} · ${esc(j.settings.title || j.settings.region)}</option>`).join("")}</select></label>
 ${box ? `<p class="sub">${t("Drag a frame or its lower right handle. Coordinates start below the header, in mm.","Déplacez un cadre ou sa poignée en bas à droite. Coordonnées en mm depuis le bas de l’en-tête.")}</p>
 <div class="editor-grid">${field("x","X (mm)")}${field("y","Y (mm)")}${field("width",t("Width (mm)","Largeur (mm)"))}${field("height",t("Height (mm)","Hauteur (mm)"))}</div>
 <div class="line">${btn("align:left",t("Left","Gauche"),"small")}${btn("align:center",t("Centre","Centrer"),"small")}${btn("align:right",t("Right","Droite"),"small")}</div>
 <div class="line">${btn("align:wide",t("Full width","Pleine largeur"),"small")}${frameIndex ? btn("align:below",t("Below previous","Sous le précédent"),"small") : ""}</div>` :
 `<p class="sub">${t("Switch to free layout for different panel widths and heights.","Passez au placement libre pour varier la taille de chaque panneau.")}</p>`}
 ${btn("boxZoom",t("Add linked detail","Ajouter un zoom lié"),"","plus")}
 </section>`;
}
const currentBoxes = () => options.frames || gridBoxes();
function paperImage(height) {
    if (!plateCurrent()) return "";
    const url = URL.createObjectURL(new Blob([plate.svg], {type:"image/svg+xml"}));
    urls.push(url);
    const top=plate.report.body_top_mm;
    return `<img alt="" class="paper-art" src="${url}" style="top:${-100*top/height}%">`;
}
function sheetCanvas() {
    const width = Math.max(55,options.width_mm || 0);
    const frames = currentBoxes();
    const height = clamp(Math.max(30,...frames.map(f=>f.y+f.height)) + (options.frames ? 20 : 0),30,4200);
    return `<div class="paper-bed"><div id="sheet" style="aspect-ratio:${width}/${height};max-width:${width/height*480}px">
 ${paperImage(height)}
 ${frames.map((box,i)=>`<button type="button" class="frame" data-frame="${i}" aria-pressed="${i===frameIndex}" aria-label="${t("Panel","Panneau")} ${letter(i)}" style="${frameCSS(box,width,height)}">
 <b>${letter(i)}</b><span>${roundMM(box.width)} × ${roundMM(box.height)} mm</span>${options.frames ? '<i data-grip></i>' : ""}</button>`).join("")}</div></div>`;
}
function frameCSS(f,w,h) {
    return `left:${100*f.x/w}%;top:${100*f.y/h}%;width:${100*f.width/w}%;height:${100*f.height/h}%`;
}
function selectBox(i) {
    frameIndex=i;
    $("#designFields").innerHTML=layoutDesk();
    for (const b of $$("[data-frame]")) b.setAttribute("aria-pressed",b.dataset.frame===String(i));
}
document.addEventListener("pointerdown",e=>{
    const button=e.target.closest("[data-frame]");
    if (!button || e.button!==0) return;
    selectBox(Number(button.dataset.frame));
    if (!options.frames) return;
    const rect=$("#sheet").getBoundingClientRect();
    const scale=options.width_mm/rect.width;
    frameDrag={button,id:e.pointerId,x:e.clientX,y:e.clientY,resize:!!e.target.closest("[data-grip]"),
        scale,height:scale*rect.height,prior:copy(options.frames[frameIndex])};
    button.setPointerCapture(e.pointerId);
});
document.addEventListener("pointermove",e=>{
    if (!frameDrag || frameDrag.id!==e.pointerId) return;
    const {prior,button,scale,x,y,resize,height}=frameDrag;
    if (!button.isConnected) return;
    $("#sheet .paper-art")?.remove();
    const dx=Math.round((e.clientX-x)*scale*2)/2, dy=Math.round((e.clientY-y)*scale*2)/2;
    const f=options.frames[frameIndex];
    if (resize) {
        f.width=clamp(prior.width+dx,55,options.width_mm-f.x);
        f.height=clamp(prior.height+dy,30,160);
    } else {
        f.x=clamp(prior.x+dx,0,options.width_mm-f.width);
        f.y=clamp(prior.y+dy,0,4160-f.height);
    }
    button.style.cssText=frameCSS(f,options.width_mm,height);
    button.querySelector("span").textContent=`${roundMM(f.width)} × ${roundMM(f.height)} mm`;
    for (const input of $$("[data-box]")) input.value=f[input.dataset.box];
    syncProof();
});
function endDrag(e) {
    if (!frameDrag || frameDrag.id!==e.pointerId) return;
    if (e.type==="pointercancel") options.frames[frameIndex]=frameDrag.prior;
    const changed = plain(options.frames[frameIndex])!==plain(frameDrag.prior);
    frameDrag=null;
    if ($("#canvas")) $("#canvas").innerHTML=sheetCanvas();
    if (changed || !plateCurrent()) scheduleProof();
}
document.addEventListener("pointerup",endDrag);
document.addEventListener("pointercancel",endDrag);
document.addEventListener("click", e=>{
    const b=e.target.closest("[data-frame]");
    if (b && e.detail===0) selectBox(Number(b.dataset.frame));
});
document.addEventListener("input",e=>{
    const el=e.target;
    if (el.id==="boxSelection") return selectBox(Number(el.value));
    const {global,box,page:field}=el.dataset;
    if (!global && !box && !field) return;
    const value=el.type==="range" ? el.valueAsNumber : el.type==="color" ? el.value.toUpperCase()
        : el.type==="number" && el.validity.badInput ? null : readValue(el);
    if (global) {
        for (const job of jobs) job.settings[global]=value;
        if (el.type==="color") el.nextElementSibling.textContent=value;
        if (global==="row_fill") $("#globalPercent").textContent=Math.round(100*value)+"%";
        $("#mixNote").hidden = !jobs.some(j=>styleKeys.some(k=>j.settings[k]!==jobs[0].settings[k]));
    } else if (box) options.frames[frameIndex][box]=value;
    else options[field]=value;
    if ($("#canvas")) $("#canvas").innerHTML=sheetCanvas();
    scheduleProof();
});
function designer() {
    const layout=designTab==="layout";
    return `<div class="stack designer">
 <div class="between"><div class="line">${btn("design:style",t("Plate style","Style global"),layout?"":"primary","edit")}${btn("design:layout",t("Layout","Disposition"),layout?"primary":"","studio")}</div>
 <div class="actions">${btn("revertDesign",t("Reset changes","Annuler les réglages"),"bare","reset")}
 ${btn("finishDesign",t("Back to plate","Retour à la planche"),"","arrow")}</div></div>
 <div class="grid"><div class="stack"><div class="between"><span id="designStatus" role="status" class="chip">${esc(designStatus())}</span>
 ${btn("export:plate",t("Export plate","Exporter la planche"),"","export","data-needs-proof"+(plateCurrent()&&!inFlight?"":" disabled"))}</div>
 ${layout ? `<section class="card compact"><div class="between"><h2>${t("Panel positions","Position des panneaux")}</h2><small>${t("Diagram · mm","Schéma · mm")}</small></div><div id="canvas">${sheetCanvas()}</div></section>` : ""}
 <div id="liveProof" class="stack">${proofImage()}</div></div>
 <aside class="card stack designFields" id="designFields">${layout ? layoutDesk() : styleDesk()}</aside></div></div>`;
}
function addDetail() {
    if (jobs.length>=26) throw Error(t("A plate can hold 26 panels.","Une planche est limitée à 26 panneaux."));
    const job=copy(jobs[frameIndex]);
    const [chrom,range]=job.settings.region.split(":"), [lo,hi]=range.split("-").map(Number);
    const interval=prompt(t("Detail within the parent window","Détail dans la région mère"),
        chrom+":"+Math.floor((3*lo+hi)/4)+"-"+Math.ceil((lo+3*hi)/4));
    if (!interval) return;
    job.zoom=interval.trim();
    const match=/^(.+):(\d+)-(\d+)$/.exec(job.zoom);
    if (!match || match[1]!==chrom || +match[2]<lo || +match[2]>+match[3] || +match[3]>hi)
        throw Error(t("Choose a region inside the parent window.","Choisissez une région dans la fenêtre mère."));
    jobs.push(job);
    belowFrames();
    frameIndex=jobs.length-1;
    draw();
    scheduleProof();
}
