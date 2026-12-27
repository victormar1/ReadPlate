/* Optional browser test. The browser talks to a real local worker on synthetic data only. */
const { chromium } = require("playwright-core");
const { execFileSync, spawn } = require("node:child_process");
const { once } = require("node:events");
const { readFile, utimes, writeFile } = require("node:fs/promises");
const { createInterface } = require("node:readline");
const path = require("node:path");
const { fileURLToPath, pathToFileURL } = require("node:url");
const assert = require("node:assert/strict");
const win = process.platform === "win32";
const python = win ? ".desktop/Scripts/python.exe" : ".venv/bin/python";
const root = path.resolve(__dirname, "..");
const hostProgram = String.raw`
from pathlib import Path
import os, tempfile, shutil
from studio import webhost
from studio.webhost import StudioHost
from studio.webengine import WebEngine
from readplate.audit import verify_bundle
from studio.projects import PRIVATE, ARCHIVE
from readplate.examples import ROOT
PRIVATE.mkdir(exist_ok=True)
webhost.IDLE = float(os.environ.get("STUDIO_IDLE", webhost.IDLE))
with tempfile.TemporaryDirectory(dir=PRIVATE,prefix="test studio é ") as tmp:
    work=Path(tmp)
    data=work/"inputs"
    shutil.copytree(ROOT/"examples/data",data)
    def pick(kind):
        if kind=="output":
            return work
        if kind=="project":
            return next(work.glob("*/project.json"))
        cram=data/"demo.cram"
        if kind=="bam" and cram.exists():
            return cram
        return data/{"bam":"demo.bam","fasta":"reference.fa","bed":"exons.bed","genes":"genes.gtf","vcf":"variants.vcf"}[kind]
    host=StudioHost(WebEngine,pick)
    try:
        print(host.launch(tmp),flush=True)
        host.serve()
    finally:
        host.finish()
    for report in work.glob("*/report.json"):
        assert verify_bundle(report.parent)["status"]=="matched"
        assert set(p.name for p in report.parent.iterdir())==set(ARCHIVE)
        assert not (report.parent/"sources.local.json").exists()
        assert "display_index" not in report.read_text(encoding="utf-8")
`;
async function checkStandaloneDemo(browser) {
    const url = pathToFileURL(path.join(root, "docs", "demo.html")).href;
    const ctx = await browser.newContext({ acceptDownloads: true, offline: true });
    try {
        const demo = await ctx.newPage();
        const errors = [];
        demo.on("pageerror", error => errors.push(error.message));
        await demo.addInitScript(() => {
            window.blockedDirectives = [];
            document.addEventListener("securitypolicyviolation", e => window.blockedDirectives.push(e.effectiveDirective));
        });
        demo.on("request", r => {
            if (r.url() !== url && !/^(data|blob):/.test(r.url())) errors.push("Unexpected request");
        });
        const click = name => demo.getByRole("button", { name, exact: true }).click();
        await demo.goto(url);
        assert.equal(await demo.locator("html").getAttribute("lang"), "en");
        const version = await demo.locator(".brand .badge").innerText();
        assert.deepEqual(await demo.locator("nav button").allInnerTexts(),
            ["Home", "Explore", "Evidence", "Compare", "Studio", "Export"]);
        await click("Passer en français");
        assert.equal(await demo.locator("html").getAttribute("lang"), "fr");
        await click("Démo synthétique");
        await demo.getByRole("dialog").getByText("Studio local", { exact: true }).waitFor();
        await click("Fermer");
        await click("Switch to English");
        assert.equal(await demo.locator("html").getAttribute("lang"), "en");
        await demo.evaluate(() => document.fonts.ready);
        assert.equal(await demo.evaluate(() => [...document.fonts].filter(f => f.status === "loaded").length), 3);
        const plot = await demo.locator(".trace > svg").boundingBox();
        await demo.mouse.move(plot.x + plot.width * 0.1, plot.y + plot.height / 2);
        assert.equal(await demo.locator("#depth").innerText(), "240×");
        await demo.mouse.move(plot.x + plot.width * 0.5, plot.y + plot.height / 2);
        assert.equal(await demo.locator("#depth").innerText(), "120×");
        await click("Paper");
        await demo.locator(".screen.sheet .print-plot").waitFor();
        await click("Paper");
        await click("118 sampling alerts");
        await click("Inspect 57D · 1157 · HP1");
        assert.match(await demo.locator("main").innerText(), /\b4 \/ 240\b/);
        await click("Back to locus");
        await click("Evidence");
        const query = demo.getByRole("textbox", { name: "CIGAR" });
        await query.fill("57D");
        await query.press("Enter");
        await click("Omitted");
        assert.match(await demo.locator("main").innerText(), /\b4 \/ 240\b/);
        await click("Shown");
        assert.match(await demo.locator("main").innerText(), /No reads match these filters/);
        await click("Explore");
        const picker = demo.getByRole("combobox", { name: "Example" });
        assert.equal(await picker.locator("option").count(), 5);
        for (let index = 0; index < 5; index++) {
            await picker.selectOption({ index });
            assert.ok(await demo.locator("main svg rect").count() > 5);
        }
        await click("Studio");
        await click("Go to export");
        await demo.getByRole("heading", { name: "Export plate" }).waitFor();
        for (let i = 1; i <= 6; i++) {
            await demo.keyboard.press(String(i));
            await demo.locator("nav button:nth-child(" + i + ")[aria-current=page]").waitFor();
        }
        // The number row of an AZERTY keyboard types other characters, such as "-" for 6.
        await demo.keyboard.press("2");
        await azerty(demo, "Digit6", "-");
        await demo.locator("nav button:nth-child(6)[aria-current=page]").waitFor();
        await azerty(demo, "Digit3", "#", { shiftKey: true });
        await demo.locator("nav button:nth-child(6)[aria-current=page]").waitFor();
        await azerty(demo, "Digit2", "2", { shiftKey: true });
        await demo.locator("nav button:nth-child(2)[aria-current=page]").waitFor();
        // Keyboard focus stays in the redrawn page.
        for (const name of ["Zoom in", "Zoom out", "Paper"]) {
            await demo.getByRole("button", { name, exact: true }).focus();
            await demo.keyboard.press("Enter");
            assert.equal(await demo.evaluate(() => document.activeElement.title || document.activeElement.innerText), name);
        }
        await demo.keyboard.press("Enter");
        await click("Evidence");
        await demo.getByRole("textbox", { name: "CIGAR" }).fill("D");
        await demo.keyboard.press("Enter");
        assert.equal(await focused(demo, "id"), "query");
        const field = await contrast(demo.locator("#query"), "borderTopColor", ["self", "parent"]);
        assert.ok(field >= 3, "Demo field border " + field);
        await click("Studio");
        await demo.locator(".panel").last().focus();
        await demo.keyboard.press("Enter");
        assert.equal(await focused(demo, "aria-label"), await demo.locator(".panel").last().getAttribute("aria-label"));
        for (const [property, name] of [["borderTopColor", "Selected panel"], ["outlineColor", "Focus ring"]]) {
            const ratio = await contrast(demo.locator(".panel.chosen"), property, ["parent"]);
            assert.ok(ratio >= 3, name + " on white " + ratio);
        }
        await click("Export");
        const download = async (label, name) => {
            const [file] = await Promise.all([demo.waitForEvent("download"), click(label)]);
            assert.equal(await file.failure(), null);
            assert.equal(file.suggestedFilename(), "readplate-demo-" + name);
            return readFile(await file.path());
        };
        const svg = await download("SVG", "plate.svg");
        assert.ok(svg.toString().includes("ReadPlate " + version + " · Synthetic alignment plate"));
        const png = await download("PNG", "plate.png");
        assert.equal(png.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
        const recipe = JSON.parse(await download("Demo recipe · JSON", "recipe.json"));
        assert.equal(recipe.kind, "readplate-demo");
        assert.equal(recipe.synthetic, true);
        assert.equal(recipe.engine, version);
        const text = await download("Caption and methods · EN", "methods.txt");
        assert.equal(text.toString(), recipe.legend + "\n\n" + recipe.methods);
        assert.ok(recipe.methods.includes("ReadPlate " + version));
        assert.deepEqual(errors, []);
        assert.deepEqual(await demo.evaluate(() => window.blockedDirectives), []);
        console.log("PASS standalone demo, language switch, sampling alerts, five examples and exports");
    } finally {
        await ctx.close();
    }
}

/* Start a companion and open its page. `launch` reads the single-use ticket. */
async function openStudio(browser, env = {}, acceptDownloads = false) {
    const ctx = await browser.newContext({
        viewport: { width: 1440, height: 940 },
        acceptDownloads,
    });
    // Prepare the page first. A fast host may print its single-use ticket
    // while Chromium is still creating a tab.
    const page = await ctx.newPage();
    const host = spawn(path.resolve(root, python), ["-B", "-u", "-X", "utf8", "-c", hostProgram], {
        cwd: root,
        env: { ...process.env, ...env },
        stdio: ["ignore", "pipe", "inherit"],
    });
    const done = once(host, "exit");
    const lines = createInterface({ input: host.stdout });
    const errors = [];
    const snap = async (name) => {
        if (process.env.STUDIO_SHOTS)
            await page.screenshot({ path: path.join(process.env.STUDIO_SHOTS, name + ".png") });
    };
    page.setDefaultTimeout(18000);
    page.on("pageerror", (err) => errors.push(err.message));
    page.on("console", (m) => {
        if (m.type() === "error") errors.push(m.text().slice(0, 170));
    });
    ctx.on("request", (req) => {
        const u = new URL(req.url());
        if (u.protocol === "https:" || (u.protocol === "http:" && u.hostname !== "127.0.0.1"))
            errors.push("nonlocal request");
    });
    const act = (a) => page.locator('[data-do="' + a + '"]').first();
    const click = async (a) => {
        await act(a).click();
        await page.locator("#busy").waitFor({ state: "hidden", timeout: 85000 });
    };
    const expect = async (txt) => {
        await page.getByText(txt, { exact: false }).first().waitFor();
    };
    const launch = async () => {
        const ticket = await Promise.race([
            once(lines, "line").then((x) => x[0]),
            done.then(() => {
                throw Error("Host exited at launch");
            }),
        ]);
        await page.goto(ticket, { waitUntil: "commit" });
        await page.waitForURL(/\/studio$/);
        await expect("Local workspace");
        return path.dirname(fileURLToPath(ticket)); // The working folder with the picker's inputs.
    };
    const report = async () => {
        console.error(
            errors,
            await page
                .locator("body")
                .innerText({ timeout: 2000 })
                .then((t) => t.slice(0, 750))
                .catch(() => ""),
        );
        await snap("failure");
    };
    // Close the tab as a person does. The companion must then stop by itself and delete its files.
    const stop = async () => {
        if (!page.isClosed()) {
            page.on("dialog", (d) => d.accept().catch(() => {}));
            const closed = page.waitForEvent("close").catch(() => {});
            await page.close({ runBeforeUnload: true });
            await closed;
        }
        if (host.exitCode === null) {
            const timer = setTimeout(() => {
                console.error("FAIL the companion outlived its tab");
                process.exitCode = 1;
                host.kill();
            }, 15000);
            await done;
            clearTimeout(timer);
        }
        await ctx.close();
    };
    return { page, done, errors, snap, act, click, expect, launch, report, stop };
}

/* A failure or a typo must not cost the current figure or the settings being edited. */
async function checkRecovery(browser) {
    const studio = await openStudio(browser);
    const { page, act, click, expect, errors } = studio;
    const shown = () => page.locator("#drawing").waitFor();
    const error = async (text) => {
        await page.locator("#editorError", { hasText: text }).waitFor();
        assert.equal(await page.locator("#editor").evaluate((d) => d.open), true);
    };
    const open = async (space) => {
        await click("nav:" + space);
        await page.locator('nav [data-do="nav:' + space + '"][aria-current=page]').waitFor();
    };
    const value = (key) => page.locator('[data-setting="' + key + '"]').inputValue();
    let crashed = ""; // Answer the next such request like a stopped engine, without reaching the host.
    try {
        const work = await studio.launch();
        await page.route("**/api", (route) => {
            const { id, op } = route.request().postDataJSON();
            if (op !== crashed) return route.continue();
            crashed = "";
            return route.fulfill({ json: {
                id, ok: false, code: "engine",
                error: "The local engine stopped. Check the installation and retry.",
            } });
        });
        await click("new");
        await click("pick:fasta");
        const region = await page.locator("[data-setting=region]").getAttribute("placeholder");
        await page.fill("[data-setting=region]", region);
        await click("apply");
        await shown();

        // A setting that the engine refuses, then a crash, with a figure and a draft at stake.
        await click("edit");
        await page.fill("[data-setting=title]", "Draft title");
        await page.fill("[data-setting=mapq]", "999");
        await click("apply");
        await error("MAPQ");
        await page.fill("[data-setting=mapq]", "20");
        crashed = "render";
        await click("apply");
        await error("engine stopped");
        assert.deepEqual([await value("title"), await value("region")], ["Draft title", region]);
        await expect("demo.bam");
        await click("dismissEditor");
        await shown();
        await click("export:panel");
        await click("archive");
        await expect("report.json");

        // The previous plate stays in view until its replacement is complete.
        await click("nav:explore");
        await click("add");
        await click("compose");
        await act("save").waitFor();
        const plate = page.locator("#plateArea img");
        await page.fill("[data-layout=columns]", "0");
        await plate.waitFor();
        assert.equal(await act("save").isVisible(), false);
        assert.equal(await act("export:plate").isVisible(), false);
        await click("compose");
        await page.locator("#message.error").waitFor();
        await plate.waitFor();
        await open("export");
        assert.equal(await act("export:plate").count(), 0);
        await open("studio");
        await page.fill("[data-layout=columns]", "1");
        assert.equal(await act("save").isVisible(), true);

        // A changed source is different: the results that used it are withdrawn, never the settings.
        await open("compare");
        await utimes(path.join(work, "inputs", "demo.bam"), new Date(), new Date());
        await click("nav:explore");
        await page.locator("#message.error").waitFor();
        assert.equal(await page.locator("#drawing").count(), 0);
        await open("export");
        assert.equal(await act("archive").count(), 0);
        await open("explore");
        await click("again");
        assert.equal(await value("region"), region);
        await expect("demo.bam");
        await click("apply");
        await shown();
        assert.deepEqual(errors, []);
        console.log("PASS failed renders, invalid settings and changed sources keep the work");
    } catch (e) {
        await studio.report();
        throw e;
    } finally {
        await studio.stop();
    }
}

/* WCAG contrast between a border or outline and each colour next to it. */
const contrast = (locator, property, neighbours) => locator.evaluate((el, [property, neighbours]) => {
    const parse = (value) => value.match(/[\d.]+/g).map(Number);
    const fill = (node) => {
        for (; node; node = node.parentElement) {
            const colour = parse(getComputedStyle(node).backgroundColor);
            if (colour.length === 3 || colour[3] === 1) return colour;
        }
        return [255, 255, 255];
    };
    const light = (colour) => colour.slice(0, 3)
        .map((v) => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
        .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
    const edge = light(parse(getComputedStyle(el)[property]));
    return Math.min(...neighbours.map((name) => {
        const beside = light(fill(name === "self" ? el : el.parentElement));
        return (Math.max(edge, beside) + 0.05) / (Math.min(edge, beside) + 0.05);
    }));
}, [property, neighbours]);
const focused = (page, attribute) =>
    page.evaluate((name) => document.activeElement?.getAttribute(name), attribute);
/* Keys as an AZERTY layout reports them. Playwright only types on a US layout. */
const azerty = (page, code, key, options = {}) => page.evaluate(([code, key, options]) =>
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown",
        { code, key, bubbles: true, cancelable: true, ...options })), [code, key, options]);

async function checkControls(browser) {
    const studio = await openStudio(browser);
    const { page, act, click, expect, errors } = studio;
    const current = (space) =>
        page.locator('nav [data-do="nav:' + space + '"][aria-current=page]').waitFor();
    const query = page.locator("#query");
    const formats = () => page.locator("input[name=formats]:checked").evaluateAll((all) =>
        all.map((input) => input.value));
    try {
        await studio.launch();
        await click("demo:0");
        await page.locator("#drawing").waitFor();

        // Every space opens from an AZERTY number row. AltGr still types its characters.
        await azerty(page, "Digit3", '"', { altKey: true });
        await current("evidence");
        await azerty(page, "Digit2", "~", { altKey: true, ctrlKey: true });
        await azerty(page, "Digit2", "é", { altKey: true });
        await current("explore");
        await click("more");
        await azerty(page, "Digit0", "à");
        assert.equal(await act("fit").textContent(), "100%");
        await click("nav:evidence");
        await query.waitFor();

        // A query that cannot match must not look like an absent event.
        const [operation] = (await page.locator("#observations code").first().innerText()).match(/\d+[A-Z=]/);
        await query.fill(operation);
        await expect("matches");
        for (const malformed of [operation.slice(-1) + operation.slice(0, -1), "0D", operation + "?"]) {
            await query.fill(malformed);
            await page.locator("#matches [role=alert]").waitFor();
            assert.equal(await query.getAttribute("aria-invalid"), "true");
            assert.equal(await page.getByText("0 matches").count(), 0);
        }
        await query.fill("D");
        assert.equal(await query.getAttribute("aria-invalid"), null);
        await page.locator("#base").press("e");
        assert.equal(await page.locator("#base").getAttribute("aria-invalid"), "true");
        await page.locator("#matches [role=alert]").waitFor();
        await click("resetSearch");
        await query.fill("M"); // Position search covers D, N, I and S only.
        await page.fill("#base", "1");
        await page.locator("#matches [role=alert]").waitFor();

        // Focus stays on the control that redrew the page, or on the nearest one left.
        await click("resetSearch");
        await query.fill("D");
        const total = Number((await page.locator("#matches").innerText()).match(/\d+/)[0]);
        await act("next").focus();
        for (let i = 1; i < Math.min(total, 3); i++) {
            await page.keyboard.press("Enter");
            assert.equal(await focused(page, "data-do"), "next");
        }
        await act("prev").focus();
        while (await act("prev").isEnabled()) await page.keyboard.press("Enter");
        assert.equal(await focused(page, "data-do"), "next");
        await act("lang").focus();
        await page.keyboard.press("Enter");
        await expect("résultats");
        assert.equal(await focused(page, "data-do"), "lang");

        // Errors follow the language of the interface.
        await click("nav:explore");
        await click("edit");
        await page.fill("[data-setting=mapq]", "999");
        await click("apply");
        await expect("MAPQ doit être compris");
        await act("pick:vcf").focus();
        await page.keyboard.press("Enter");
        await expect("variants.vcf");
        assert.equal(await focused(page, "data-do"), "pick:vcf");
        await act("unpick:vcf").focus();
        await page.keyboard.press("Enter");
        assert.equal(await focused(page, "data-do"), "pick:vcf");
        for (const field of ["[data-setting=region]", "[data-setting=phase]"]) {
            const ratio = await contrast(page.locator(field), "borderTopColor", ["self", "parent"]);
            assert.ok(ratio >= 3, field + " border " + ratio);
        }
        await click("dismissEditor");

        // A choice of formats outlives the save and the visit to another space.
        await click("export:panel");
        for (const format of ["svg", "png"]) await page.uncheck("input[value=" + format + "]");
        await click("article");
        await expect("figure.pdf");
        assert.deepEqual(await formats(), ["pdf"]);
        await click("nav:explore");
        await current("explore");
        await click("nav:export");
        await current("export");
        assert.deepEqual(await formats(), ["pdf"]);

        await click("nav:explore");
        await current("explore");
        await click("add");
        await act("remove:0").waitFor();
        await click("add");
        await act("remove:1").focus();
        await page.keyboard.press("Enter");
        await page.waitForFunction(() => !document.querySelector('[data-do="remove:1"]'));
        assert.equal(await focused(page, "data-do"), "remove:0");
        assert.deepEqual(errors, []);
        console.log("PASS malformed queries, AZERTY, focus, French errors, formats and contrast");
    } catch (e) {
        await studio.report();
        throw e;
    } finally {
        await studio.stop();
    }
}

/* Work in the page keeps the session open. An idle session still ends, after a warning. */
async function checkExpiry(browser) {
    const idle = 9;
    const studio = await openStudio(browser, { STUDIO_IDLE: String(idle) });
    const { page, act, click, expect, errors } = studio;
    const later = (seconds) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));
    const guarded = () => page.evaluate(() => {
        const event = new Event("beforeunload", { cancelable: true });
        window.dispatchEvent(event);
        return event.defaultPrevented;
    });
    const requests = [];
    page.on("request", (r) => {
        if (r.url().endsWith("/api")) requests.push(r.postDataJSON().op);
    });
    const warning = page.locator("#expiry");
    try {
        await studio.launch();
        await click("demo:0");
        await page.locator("#drawing").waitFor();
        assert.equal(await guarded(), false, "An untouched example is not unsaved work");
        await click("nav:evidence");
        await page.locator("#query").waitFor();
        for (let i = 0; i < idle + 3; i++) {
            await page.locator("#query").press(i % 2 ? "Backspace" : "D");
            await later(1);
        }
        assert.equal(await warning.isVisible(), false);
        await expect("matches");

        await warning.waitFor({ timeout: idle * 1000 });
        assert.match(await page.title(), /closing/i);
        await act("keep").click();
        await warning.waitFor({ state: "hidden" });
        assert.equal(await page.title(), "ReadPlate Studio");

        await click("nav:explore");
        await click("edit");
        assert.equal(await guarded(), false);
        await page.fill("[data-setting=title]", "Unsaved title");
        assert.equal(await guarded(), true);
        await click("apply");
        await page.locator("#editor").waitFor({ state: "hidden" });
        assert.equal(await guarded(), true);
        await click("export:panel");
        await click("archive");
        await expect("report.json");
        assert.equal(await guarded(), false);
        await click("nav:studio");
        await click("add");
        await act("job:0").waitFor();
        assert.equal(await guarded(), true);
        await click("compose");
        await click("save");
        await expect("Private revision saved");
        assert.equal(await guarded(), false);
        await page.fill("[data-layout=title]", "Changed");
        const [prompt] = await Promise.all([
            page.waitForEvent("dialog"),
            page.evaluate(() => setTimeout(() => location.reload())),
        ]);
        assert.equal(prompt.type(), "beforeunload");
        await prompt.dismiss();
        await click("nav:home");
        await expect("Local workspace");

        requests.length = 0;
        await expect("Session closed");
        assert.deepEqual(requests, ["close"], "An idle page must not keep the session open");
        assert.equal((await studio.done)[0], 0);
        assert.deepEqual(errors, []);
        console.log("PASS activity, expiry warning, unsaved work and idle shutdown");
    } catch (e) {
        await studio.report();
        throw e;
    } finally {
        await studio.stop();
    }
}

async function checkWorkflow(browser) {
    const studio = await openStudio(browser);
    const { page, done, errors, snap, act, click, expect } = studio;
    const fit = async () =>
        assert.ok(
            await page.evaluate(
                () => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1,
            ),
        );
    const panel = async () => {
        await page.locator("#drawing").waitFor();
        await page.locator("#drawing").evaluate((i) => i.decode());
        await expect("78 / 120");
        await expect("32 / 45");
    };
    try {
        await studio.launch();
        await fit();
        await snap("home");
        await click("demo:0");
        await panel();
        await fit();
        await snap("explore");
        await expect("112 supported by one row");
        await click("toggleRows");
        await expect("Restore row limits");
        assert.deepEqual(await page.locator(".counts .num").allTextContents(), ["240", "240", "0"]);
        assert.equal(await act("flag:0").count(), 0);
        await click("edit");
        assert.ok(await page.locator("[data-setting=per_hp]").isDisabled());
        await click("dismissEditor");
        await click("toggleRows");
        await panel();
        await expect("Show all reads");
        await click("more");
        assert.equal(await act("fit").textContent(), "150%");
        await click("flag:0");
        await expect("4 matches");
        await expect("4 omitted");
        await click("next");
        await expect("2 / 4");
        await page.locator(".readstrip svg").waitFor();
        await snap("evidence");
        await click("resetSearch");
        await page.fill("#query", "57D");
        await page.selectOption("#subset", "omitted");
        await expect("4 matches");
        await page.fill("#base", "1157");
        await expect("4 matches");
        await page.fill("#query", "57N");
        await expect("0 matches");
        await click("nav:explore");
        await panel();
        assert.equal(await act("fit").textContent(), "150%");
        await click("fit");
        await click("export:panel");
        await click("archive");
        await expect("report.json");
        console.log("PASS selected, omitted, 57D vs 57N, zoom, verified export");
        if (!process.argv.includes("--short")) {
            await click("nav:compare");
            await click("demoB");
            await expect("WhatsHap haplotag");
            await snap("compare");
            await click("nav:studio");
            await click("demoPlate");
            await act("save").waitFor();
            await snap("plate");
            await click("save");
            await expect("Private revision saved");
            page.once("dialog", (d) => d.accept());
            await click("open");
            await act("save").waitFor();
            await click("up:1");
            assert.equal(await act("save").isVisible(), false);
            await click("down:0");
            await click("activate:5");
            await panel();
            await expect("Parent alignments");
            await expect("syn1:1121-1280");
            await click("nav:home");
            await click("new");
            await expect("demo.bam");
            await click("contigs");
            await page.selectOption("#contig", { index: 1 });
            await page.fill("[data-setting=region]", "syn1:1001-1360");
            await page.fill("[data-setting=deletion]", "1157-1220");
            await click("pick:fasta");
            await click("pick:bed");
            assert.deepEqual(
                await page.evaluate(() => [
                    document.documentElement.translate,
                    ...[...document.querySelectorAll("#editor input")].map((i) => i.spellcheck),
                ].filter(Boolean)),
                [],
            );
            await snap("editor");
            await click("apply");
            await panel();
            await click("export:panel");
            await click("archive");
            await expect("report.json");
            await click("article");
            await expect("figure.svg");
            console.log("PASS comparison, A–F, save and reopen, picker handles, verified replay");
            for (const i of [1, 2, 3]) {
                await click("nav:home");
                await click("demo:" + i);
                await page.locator("#drawing").waitFor();
                await page.locator("#drawing").evaluate((i) => i.decode());
                await fit();
            }
            await click("nav:home");
            await act("demo:4").click();
            await page.locator("#cancel").click();
            await page.locator("#busy").waitFor({ state: "hidden" });
            await expect("cancelled");
            if (await act("dismissEditor").isVisible()) await click("dismissEditor");
            await click("demo:0");
            await panel();
        }
        await click("lang");
        await expect("Explorer");
        await page.setViewportSize({ width: 390, height: 850 });
        assert.equal(await page.locator("nav button").count(), 6);
        for (let i = 1; i <= 6; i++) {
            await page.keyboard.press("Alt+" + i);
            await page.locator("nav button:nth-child(" + i + ")[aria-current=page]").waitFor();
            await fit();
            if (i === 2) await snap("phone");
        }
        await page.setViewportSize({ width: 720, height: 470 });
        await click("nav:home");
        await fit();
        assert.deepEqual(errors, []);
        console.log("PASS keyboard, French, narrow layout, no external browser requests");
        page.once("dialog", (d) => d.accept());
        await click("end");
        await expect("Session terminée");
        assert.equal((await done)[0], 0);
    } catch (e) {
        await studio.report();
        throw e;
    } finally {
        await studio.stop();
    }
}

/* The engine joins split reads. The page must send the setting, then draw and name the result. */
async function checkSplitReads(browser) {
    const studio = await openStudio(browser);
    const { page, click, expect, errors } = studio;
    let sent;
    // Add one joined read to genuine replies. The synthetic BAM has no supplementary record.
    const link = { left: 1101, right: 1301 };
    try {
        await studio.launch();
        await page.route("**/api", async (route) => {
            const { op, data } = route.request().postDataJSON();
            if (op !== "render" && op !== "inspect") return route.continue();
            if (op === "render") sent = data.job.settings.split_reads;
            const response = await route.fetch(),
                reply = await response.json();
            if (op === "render")
                reply.result.report.analysis.sampling.flags.unshift({
                    kind: "J", hp: 1, ps: "P1", length: 200, start: 1102, end: 1301,
                    full: 1, eligible: 120, selected: 1, shown: 45, reason: "shift",
                });
            else
                Object.assign(reply.result.rows[0], {
                    cigar: "101M400H + 101H400M", target_class: "split", blocks: [[1000, link.left], [link.right, 1360]],
                    splits: [[link.left, link.right]], audit_events: [["J", link.left, 200, null]],
                });
            return route.fulfill({ response, json: reply });
        });
        await click("demo:0");
        await page.locator("#drawing").waitFor();
        await click("edit");
        await page.locator("#editor summary", { hasText: "Eligibility" }).click();
        await page.check("[data-setting=split_reads]");
        await click("apply");
        await page.locator("#drawing").waitFor();
        assert.equal(sent, true);
        await expect("Split read · 200 bp");
        await click("flag:0");
        await expect("1 matches");
        assert.equal(await page.locator("#searchProblem").count(), 0);
        await page.locator("#observations .chip", { hasText: "Split read" }).waitFor();
        assert.equal(await page.locator(".readstrip path.split").count(), 1);
        await click("lang");
        await page.locator("#observations .chip", { hasText: "Lecture scindée" }).waitFor();
        await click("resetSearch");
        await page.locator("#observations td", { hasText: "Correspondance exacte" }).first().waitFor();
        await studio.snap("split");
        assert.deepEqual(errors, []);
        console.log("PASS split reads: setting, alert, search and evidence strip");
    } catch (e) {
        await studio.report();
        throw e;
    } finally {
        await studio.stop();
    }
}

/* Real rearranged reads, from the settings to the counts and the evidence strip. */
async function checkStructural(browser) {
    const cases = [
        {
            kind: "inversion", region: "synA:9001-16000", mark: "11001-13000",
            chip: "Inversion · 11001–13000", french: "Inversion · 11001–13000",
        },
        {
            kind: "translocation", region: "synA:10001-12000", mark: "11000,30000", partner: "synB:29001-31000",
            chip: "Translocation · 11000 → synB:30000", french: "Translocation · 11000 → synB:30000",
        },
    ];
    for (const { kind, region, mark, partner, chip, french } of cases) {
        const studio = await openStudio(browser);
        const { page, click, expect, errors } = studio;
        try {
            const inputs = path.join(await studio.launch(), "inputs");
            const bam = path.relative(root, path.join(inputs, "demo.bam")).replaceAll("\\", "/");
            const engine = win
                ? ["wsl.exe", "-d", process.env.READPLATE_WSL || "Ubuntu", "--cd", root, "--exec", ".venv/bin/python"]
                : [path.resolve(root, python)];
            execFileSync(engine[0], [...engine.slice(1), "-B", "-m", "tests.structural_data", kind, bam], { cwd: root });
            const exon = (n, a, b) =>
                `synA\tsyn\texon\t${a}\t${b}\t.\t+\t.\tgene_id "G"; transcript_id "T"; gene_name "SYNGENE"; exon_number "${n}";`;
            await writeFile(path.join(inputs, "genes.gtf"), [exon(1, 10200, 10500), exon(2, 11400, 11700)].join("\n") + "\n");
            await click("new");
            await page.fill("[data-setting=region]", region);
            await click("pick:genes");
            await expect("genes.gtf");
            await page.locator("#editor summary", { hasText: "Structural events" }).click();
            await page.fill(`[data-setting=${kind}]`, "wrong");
            await click("apply");
            await page.locator("#editorError").waitFor();
            await page.fill(`[data-setting=${kind}]`, mark);
            if (partner) await page.fill("[data-setting=partner]", partner);
            await click("apply");
            await page.locator("#drawing").waitFor();
            await expect(chip);
            if (partner) await expect(partner);
            await studio.snap(kind);
            await click("nav:evidence");
            await page.locator("#observations td", { hasText: "Exact match" }).first().click();
            await page.locator(".readstrip").first().waitFor();
            assert.ok(await page.locator(".readstrip path[stroke='#16202b']").count() > 0, "No joined end");
            await studio.snap(kind + "-evidence");
            await click("nav:explore");
            await click("lang");
            await expect(french);
            assert.deepEqual(errors, []);
        } catch (e) {
            await studio.report();
            throw e;
        } finally {
            await studio.stop();
        }
    }
    console.log("PASS structural events: linked window, genes, counts, evidence and French");
}

/* A CRAM takes the same role as a BAM, but the page must ask for its reference first. */
async function checkCram(browser) {
    const studio = await openStudio(browser);
    const { page, act, click, expect, errors } = studio;
    try {
        const inputs = path.join(await studio.launch(), "inputs");
        const files = ["demo.bam", "reference.fa", "demo.cram"].map((name) =>
            path.relative(root, path.join(inputs, name)).replaceAll("\\", "/"));
        const engine = win
            ? ["wsl.exe", "-d", process.env.READPLATE_WSL || "Ubuntu", "--cd", root, "--exec", ".venv/bin/python"]
            : [path.resolve(root, python)];
        execFileSync(engine[0], [...engine.slice(1), "-B", "tests/cram_data.py", ...files], { cwd: root });

        await click("new");
        await expect("demo.cram");
        assert.match(await act("pick:fasta").innerText(), /FASTA \*/);
        await expect("Contigs are available without it");
        await click("contigs");
        assert.equal(await page.locator("#contig option").nth(1).innerText(), "syn1 · 6000");
        await page.fill("[data-setting=region]", "syn1:1001-1360");
        await click("apply");
        await page.locator("#editorError", { hasText: "CRAM needs its reference" }).waitFor();
        await click("pick:fasta");
        assert.equal(await page.getByText("Contigs are available without it").count(), 0);
        await page.fill("[data-setting=deletion]", "1157-1220");
        await click("apply");
        await page.locator("#drawing").waitFor();
        await expect("CRAM HP tags only");
        await click("nav:evidence");
        await page.locator("#observations").waitFor();
        // Keep the real check pending while the user changes language. The
        // toolbar stays visible during navigation, even on a slow disk.
        let resume;
        const gate = new Promise((resolve) => { resume = resolve; });
        const isCheck = (request) => request.url().endsWith("/api") && request.postDataJSON()?.op === "check";
        const delayed = async (route) => {
            if (isCheck(route.request())) await gate;
            await route.continue();
        };
        await page.route("**/api", delayed);
        try {
            const checking = page.waitForRequest(isCheck);
            await click("nav:explore");
            await checking;
            await click("lang");
            assert.equal(await page.locator("html").getAttribute("lang"), "fr");
            await click("nav:home");
            await page.locator("#observations").waitFor();
        } finally {
            resume();
        }
        await expect("Tags HP du CRAM uniquement");
        await page.unroute("**/api", delayed);
        await click("edit");
        await click("unpick:fasta");
        await expect("Les contigs restent accessibles sans lui");
        await click("apply");
        await page.locator("#editorError", { hasText: "Un CRAM nécessite sa référence" }).waitFor();
        await studio.snap("cram");
        assert.deepEqual(errors, []);
        console.log("PASS CRAM: contigs, required reference, HP tags and evidence");
    } catch (e) {
        await studio.report();
        throw e;
    } finally {
        await studio.stop();
    }
}

async function checkPrint(browser) {
    const studio = await openStudio(browser);
    const { page, act, click, errors, snap, expect } = studio;
    const field = name => page.locator('[data-print="' + name + '"]');
    // Keep the actual SVG blobs for byte comparison. The app deliberately
    // blocks fetch(blob:) and the browser test must run under that policy.
    await page.addInitScript(() => {
        const create = URL.createObjectURL.bind(URL);
        window.testFigures = new Map();
        URL.createObjectURL = blob => {
            const url = create(blob);
            window.testFigures.set(url, blob);
            return url;
        };
    });
    const image = () => page.locator("#printPreview img").evaluate(async el => {
        await el.decode();
        return window.testFigures.get(el.src).text();
    });
    try {
        const work = await studio.launch();
        await click("demo:0");
        await click("export:panel");
        const original = await image();
        await click("customize");
        await snap("print");
        assert.ok(await act("proof").isDisabled());
        await click("printWidth:135");
        await field("title").fill("Synthetic panel");
        await field("dpi").fill("300");
        await field("row_fill").press("ArrowLeft");
        assert.equal(await page.locator("#fillValue").textContent(), "79%");
        await field("depth_by_hp").check();
        await field("grayscale").check();
        assert.ok(await field("hp1").isDisabled());
        await field("grayscale").uncheck();
        await field("hp1").fill("#16558a");
        assert.equal(await act("archive").count(), 0);
        assert.ok(await page.locator("#pendingPrint").isVisible());
        assert.equal(await image(), original);
        await click("lang");
        await expect("Réglages de la figure");
        assert.equal(await field("width_mm").inputValue(), "135");
        await click("proof");
        await expect("Copie d’export vérifiée");
        await expect("La profondeur et les effectifs incluent toutes les lignes éligibles.");
        await expect("135 × 44.5 mm");
        const styled = await image();
        assert.ok(styled.includes("Synthetic panel") && styled.toLowerCase().includes("#16558a"));
        assert.ok(await act("proof").isDisabled());
        await snap("print-fr");
        await click("printZoom");
        assert.ok(await page.locator("#printPreview .viewport").evaluate(el => el.scrollWidth > el.clientWidth));
        await click("printZoom");
        await field("width_mm").fill("1");
        await click("proof");
        await page.locator("#message.error").waitFor();
        assert.equal(await image(), styled);
        assert.equal(await field("width_mm").inputValue(), "1");
        await click("dismiss");
        await click("nav:explore");
        await expect("78 / 120");
        await click("export:panel");
        assert.equal(await field("width_mm").inputValue(), "1");
        await click("finishPrint");
        await click("archive");
        const name = (await page.locator(".notice b").first().innerText()).split(" · ").at(-1);
        assert.equal(await readFile(path.join(work, name, "figure.svg"), "utf8"), styled);
        await click("resetPrint");
        await page.locator(".print-head", { hasText: "Figure d’origine" }).waitFor();
        assert.ok(await image() === original, "Reset must restore the original engine SVG");
        await page.setViewportSize({ width: 390, height: 844 });
        await click("customize");
        await click("printWidth:180");
        await snap("print-narrow");
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
        await click("resetPrint");
        await page.locator('[data-do="printWidth:90"][aria-pressed=true]').waitFor();
        assert.equal(await field("width_mm").inputValue(), "90");
        assert.deepEqual(errors, []);
        console.log("PASS export settings, verified preview, recovery, original panel and French mobile layout");
    } catch (e) {
        await studio.report();
        throw e;
    } finally {
        await studio.stop();
    }
}

async function checkDesigner(browser) {
    const studio=await openStudio(browser, {}, true);
    const {page,act,click,expect,errors,snap}=studio;
    const verified=()=>page.locator("#designStatus").filter({hasText:"Verified preview"}).waitFor({timeout:85000});
    const frame=key=>page.locator('[data-box="'+key+'"]');
    try {
        await studio.launch();
        await click("demo:0");
        await click("export:panel");
        await click("customize");
        await click("printWidth:135");
        await page.fill("[data-print=title]","Private synthetic panel");
        await page.fill("[data-print=dpi]","220");
        await click("proof");
        await click("finishPrint");
        await click("addExport");
        await click("compose");
        await click("design:style");
        await page.fill("[data-global=hp1]","#16558a");
        await page.fill("[data-global=font_pt]","6");
        await page.fill("[data-page=width_mm]","180");
        await verified();
        const [download]=await Promise.all([page.waitForEvent("download"),click("storeStyle")]);
        const bytes=await readFile(await download.path());
        const profile=JSON.parse(bytes.toString());
        assert.equal(profile.settings.hp1,"#16558A");
        assert.ok(!/syn1|Private|demo.bam|mapq|seed/.test(bytes.toString()));
        await page.fill("[data-global=font_pt]","7");
        await page.locator("#styleFile").setInputFiles({name:"style.json",mimeType:"application/json",buffer:bytes});
        await page.waitForFunction(()=>document.querySelector("[data-global=font_pt]")?.value==="6");
        await verified();
        await snap("style");
        await click("design:layout");
        await click("freeSheet");
        page.once("dialog", d=>d.accept("syn1:1121-1280"));
        await click("boxZoom");
        await frame("y").fill("0");
        await expect("Panels A and B overlap");
        assert.ok(await act("export:plate").isDisabled());
        await click("align:below");
        await frame("width").fill("115");
        await frame("height").fill("56");
        await click("align:right");
        await verified();
        assert.equal(await frame("x").inputValue(),"65");
        const handle=page.locator('[data-frame="1"] [data-grip]');
        await handle.scrollIntoViewIfNeeded();
        const pt=await handle.boundingBox();
        await page.mouse.move(pt.x+12,pt.y+12);
        await page.mouse.down();
        await page.mouse.move(pt.x-14,pt.y+12,{steps:4});
        await page.mouse.up();
        const width=Number(await frame("width").inputValue());
        assert.ok(width<115 && width>=55);
        await verified();
        await snap("frames");
        assert.match(await page.locator("#liveProof pre").first().textContent(),/78 matches among 120/);
        await click("finishDesign");
        await click("save");
        await expect("Private revision saved");
        page.once("dialog", d=>d.accept());
        await click("open");
        await act("save").waitFor({timeout:85000});
        await click("design:layout");
        await page.selectOption("#boxSelection","1");
        assert.equal(Number(await frame("width").inputValue()),width);
        await click("lang");
        await expect("Placement libre");
        await page.setViewportSize({width:390,height:844});
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));
        await click("finishDesign");
        await click("export:plate");
        await click("export:panel");
        await click("customize");
        assert.equal(await page.inputValue("[data-print=width_mm]"),"135");
        assert.equal(await page.inputValue("[data-print=title]"),"Private synthetic panel");
        assert.deepEqual(errors,[]);
        console.log("PASS portable style, live plate, frame validation, linked detail, drag, saved workspace");
    } catch (e) {
        await studio.report();
        throw e;
    } finally {
        await studio.stop();
    }
}

async function main() {
    const browser = await chromium.launch({
        channel: process.env.BROWSER_CHANNEL || (win ? "chrome" : undefined),
        headless: true,
    });
    const checks = { designer: checkDesigner, workflow: checkWorkflow, recovery: checkRecovery, expiry: checkExpiry, controls: checkControls, print: checkPrint, split: checkSplitReads, structural: checkStructural, cram: checkCram, demo: checkStandaloneDemo };
    // Name one or more checks to run only those, for example: node tests/web_flow.cjs demo
    const chosen = process.argv.slice(2).filter((name) => name in checks);
    try {
        for (const name of chosen.length ? chosen : Object.keys(checks)) await checks[name](browser);
    } finally {
        await browser.close();
    }
}
main().catch((e) => {
    console.error(e);
    process.exitCode = 1;
});
