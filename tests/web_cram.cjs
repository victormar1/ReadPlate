/* Synthetic CRAM and BAM must give identical window fingerprints in the shipped HTML. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { gunzipSync } = require("node:zlib");
const { pathToFileURL } = require("node:url");
const { start } = require("./web_private.cjs");

const app = path.resolve(process.argv[2]);
const dir = path.resolve(process.argv[3]);
const example = (name) => path.resolve("examples/data", name);
const fasta = [example("reference.fa"), example("reference.fa.fai")];
const pair = (stem) => [path.join(dir, stem + ".cram"), path.join(dir, stem + ".cram.crai")];
const binary = (name, buffer) => ({ name, mimeType: "application/octet-stream", buffer });

start(app, async ({ page, el, click, save, context, html }) => {
    page.setDefaultTimeout(15000);
    const input = (list) => el("#picker").setInputFiles(list);
    const problem = (re) => el("#problem").filter({ hasText: re }).waitFor();
    const submit = async (region = "syn1:1001-1360", target = "1157-1220") => {
        await el("#pick-region").fill(region);
        await el("#pick-deletion").fill(target);
        await el("#open-form button").click();
        await el("#progress").waitFor({ state: "hidden" });
    };
    const analyze = async (files, region, target) => {
        await click("open");
        await input(files);
        await click("header");
        await submit(region, target);
        assert.equal(
            await el("#modal[open]").count(),
            0,
            await page.evaluate(() => document.getElementById("problem")?.textContent),
        );
        const depth = (await save("depth")).toString();
        await click("export-current");
        const report = JSON.parse(await save("report"));
        assert.doesNotMatch(JSON.stringify(report), /synthetic_private_|\.cram|sampleA|alpha/);
        return { depth, hash: report.panels[0].hash, warnings: report.panels[0].warnings };
    };
    await click("export-current");
    const baseline = JSON.parse(await save("report")).panels[0];
    await click("open");
    await input(pair("3.0"));
    assert.equal(await el("#read-header").isDisabled(), true);
    assert.match(await el("#setup").textContent(), /FASTA.*FAI/);
    await input(example("demo.bam"));
    await problem(/either BAM/);
    await click("close");
    const bam = await analyze([example("demo.bam"), example("demo.bam.bai"), ...fasta]);
    for (const name of ["2.1", "3.0", "3.1", "many", "embedded"]) {
        const files = [...pair(name), ...fasta];
        const cram = await analyze(files);
        assert.equal(cram.hash, bam.hash, name);
        assert.equal(cram.depth, bam.depth);
        assert.match((await save("methods")).toString(), /CRAM.*CRAI/);
        if (name === "3.1") {
            const project = await save("project");
            assert.deepEqual(JSON.parse(project).inputs, ["crai", "cram", "fai", "fasta"]);
            const svg = await save("svg");
            await click("clear");
            await click("open");
            await input(files);
            await input(binary("project.json", project));
            await click("header");
            await el("#plate svg").waitFor();
            await click("export");
            assert.ok((await save("svg")).equals(svg));
            assert.ok((await save("offline")).equals(html));
        }
    }
    const b = path.join(dir, "operations.bam");
    const ops = await analyze([b, b + ".bai", ...fasta], "syn1:1101-1200", "1157-1161");
    const same = await analyze([...pair("operations"), ...fasta], "syn1:1101-1200", "1157-1161");
    assert.equal(ops.hash, same.hash);
    assert.match(same.depth, /^1157\t2$/m);
    assert.ok(same.warnings.some((w) => w.includes("2 unrecognized HP")));
    const report = JSON.parse(await save("report"));
    assert.deepEqual(report.panels[0].groups.map((g) => g.n).sort(), [1, 1, 2]);
    const unchanged = await save("svg");
    const reject = async (batches, re, header = false, region) => {
        await click("open");
        for (const batch of batches) await input(batch);
        await click("header");
        if (!header) await submit(region, region ? "" : "1157-1220");
        await problem(re);
        await click("close");
        assert.ok((await save("svg")).equals(unchanged));
    };
    const [cram, crai] = pair("3.0");
    const badRef = fs.readFileSync(fasta[0]);
    const pos = badRef.indexOf(10) + 1 + 1156 + Math.floor(1156 / 60);
    badRef[pos] = badRef[pos] === 65 ? 67 : 65;
    for (const name of ["3.0", "embedded"])
        await reject([[...pair(name), fasta[1]], binary("wrong.fa", badRef)], /reference mismatch/);
    await reject([[cram, ...fasta], binary("wrong.crai", Buffer.from("broken"))], /Invalid CRAI/);
    const index = gunzipSync(fs.readFileSync(crai));
    await reject([[cram, ...fasta], binary("wrong.crai", Buffer.concat([index, index]))], /CRAI/);
    const truncated = fs.readFileSync(cram).subarray(0, -38);
    await reject([[crai, ...fasta], binary("truncated.cram", truncated)], /Truncated CRAM/, true);
    await reject([[...pair("operations"), ...fasta]], /Multiple samples/, false, "syn1:1101-1250");
    // Exercise the file:// range proxy separately with a reference, BED and a plain CRAI.
    // WebKit's offline switch blocks file:// navigation itself. The harness also denies HTTP.
    if (context.browser().browserType().name() !== "webkit") await context.setOffline(true);
    const local = await context.newPage();
    await local.goto(pathToFileURL(app).href);
    await local.locator(".stats").waitFor();
    await local.locator('header [data-do="open"]').click();
    await local.locator("#picker").setInputFiles([cram, ...fasta, example("exons.bed")]);
    await local.locator("#picker").setInputFiles(binary("index.crai", index));
    await local.locator("#read-header").click();
    await local.locator("#pick-region").fill("syn1:1001-1360");
    await local.locator("#pick-deletion").fill("1157-1220");
    await local.locator("#open-form button").click();
    await local.locator("#modal").waitFor({ state: "hidden" });
    await local.locator('[data-do="export-current"]').click();
    const downloadLocal = async (id) => {
        const [dl] = await Promise.all([
            local.waitForEvent("download"),
            local.locator(`[data-do="${id}"]`).click(),
        ]);
        return fs.readFileSync(await dl.path());
    };
    assert.equal(JSON.parse(await downloadLocal("report")).panels[0].hash, baseline.hash);
    const pdf = await downloadLocal("pdf");
    assert.equal(pdf.toString("ascii", 0, 5), "%PDF-");
    assert.ok(!pdf.includes(Buffer.from("/Subtype /Image")));
    console.log("PASS CRAM to vector PDF from standalone offline HTML");
    await local.close();
    console.log(
        "PASS indexed CRAM 2.1/3.0/3.1, BAM parity, embedded reference, CRAI, error recovery and offline replay",
    );
}).catch((e) => {
    console.error(e);
    process.exitCode = 1;
});
