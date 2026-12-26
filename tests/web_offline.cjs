/* End-to-end test of the single HTML artifact, including real File handles. Synthetic only. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { gzipSync } = require("node:zlib");
const { launchBrowser } = require("./web_private.cjs");
const root = path.resolve(__dirname, "..");
const example = name => path.join(root, "examples", "data", name);
const input = ["demo.bam", "demo.bam.bai", "reference.fa", "reference.fa.fai", "exons.bed"].map(example);
const main = async () => {
  const file = path.resolve(process.argv[2]);
  const html = await fs.readFile(file);
  const browser = await launchBrowser();
  console.log(browser.browserType().name(),browser.version(),"offline and simulated HTTPS");
  try {
    const context = await browser.newContext({acceptDownloads:true,viewport:{width:1440,height:940}});
    const page = await context.newPage();
    page.setDefaultTimeout(12000);
    const errors = [], requests = [];
    context.on("request", r => {if (/^(https?|wss?):/.test(r.url())) requests.push(r.url());});
    page.on("pageerror", e => errors.push(e.message));
    page.on("console", m => {if (m.type()==="error") errors.push(m.text());});
    page.on("dialog", d=>d.accept());
    const $ = sel=>page.locator(sel);
    const click = k=>$('[data-do="'+k+'"]').first().click();
    const download = async (k,keep=true)=>{
      const [d] = await Promise.all([page.waitForEvent("download"),click(k)]);
      const bytes=await fs.readFile(await d.path());
      if (keep && process.env.RP_TEST_OUTPUT) await fs.writeFile(path.join(process.env.RP_TEST_OUTPUT,d.suggestedFilename()),bytes);
      return bytes;
    };
    const stats = async values => {
      await page.waitForFunction(v=>Array.from(document.querySelectorAll(".stats strong"),el=>el.textContent).join(",")===v,values);
    };
    // Playwright WebKit's offline switch blocks even a blank file:// navigation.
    // Block HTTP(S) explicitly there and assert zero attempts on every engine.
    const webkit=browser.browserType().name()==="webkit";
    await context.route(/^https?:/,route=>route.abort());
    if (!webkit) await context.setOffline(true);
    await page.goto(pathToFileURL(file).href);
    await stats("240,90,150,0");
    assert.match(await $(".metrics .hp1").innerText(),/78 \/ 120/);
    const axis=await $('[data-layer="depth-axis"]').boundingBox();
    await page.mouse.move(axis.x+axis.width/2,axis.y+5);
    await $("#pointer-depth").filter({hasText:"120×"}).waitFor();
    const depth=await download("depth");
    const ref=await fs.readFile(path.join(root,"examples/del64/depth.tsv"),"utf8");
    assert.deepEqual(depth.toString().trim().split(/\r?\n/).slice(1),ref.trim().split(/\r?\n/).slice(1)
      .map(line=>line.split("\t")[1]+"\t"+line.split("\t").at(-1)));
    await click("alerts");
    await $("#event-query").fill("57D");
    await $("#events .alert").first().click();
    assert.equal(await $("#rows tbody tr").count(),4);
    assert.deepEqual(await $("#rows tbody td:first-child").allTextContents(),Array(4).fill("Omitted"));
    const tsv=(await download("sampling")).toString().trim().split(/\r?\n/);
    const expected=(await fs.readFile(path.join(root,"examples/del64/sampling.tsv"),"utf8")).trim().split(/\r?\n/);
    const normalize=lines=>lines.slice(1).map(l=>{
      const fields=l.split("\t"); fields[fields.length-1]=Number(fields.at(-1));return fields.join("\t");
    }).sort();
    assert.equal(tsv[0],expected[0]);
    assert.deepEqual(normalize(tsv),normalize(expected));
    await click("explore");
    await click("all"); await stats("240,240,0,0");
    assert.deepEqual(await download("depth"),depth);
    await click("all"); await stats("240,90,150,0");
    // Follow the offline guide across a fresh load, with only the HTML and a synthetic project.
    await click("export-current");
    const exampleSvg=await download("svg",false);
    const exampleProject=await download("project",false);
    await page.reload();
    await stats("240,90,150,0");
    await click("open");
    await $("#example-project").setInputFiles({name:"example.json",mimeType:"application/json",buffer:exampleProject});
    await $("#plate svg").waitFor();
    await click("export");
    assert.ok((await download("svg",false)).equals(exampleSvg),"Offline project must replay the original figure");
    await click("page"); // Explore
    console.log("PASS offline synthetic project and identical SVG after reload");
    for(const n of [1,2,3,4,0]){
      await $('.examples-menu [data-id="'+n+'"]').click();
      await $("#progress").waitFor({state:"hidden"});
      await $(".graph svg").waitFor();
      if(n===3) {
        assert.equal(await $(".group.hp1").count(),0);
        assert.equal(await $(".group.hp0").count(),1);
      }
      if(n===4) assert.ok(await $(".group.hp1").count()>1);
    }
    await $(".metrics summary").click();
    await $('[data-do="target"]').first().click();
    assert.equal(await $("#deletion").inputValue(),"1157-1220");
    await $("#perHp").fill("12");
    await $("#apply").click();
    await stats("240,24,216,0");
    await click("open");
    await $("#picker").setInputFiles(input.slice(0,4));
    const compressed = async file=>({name:file+".gz",mimeType:"application/gzip",buffer:gzipSync(await fs.readFile(example(file)))});
    await $("#picker").setInputFiles([await compressed("exons.bed"),await compressed("variants.vcf")]);
    await click("header");
    await $("#pick-region").fill("syn1:5001-5420");
    await $("#open-form button").click();
    await $("#modal").waitFor({state:"hidden"});
    assert.match(await $(".graph svg").textContent(),/Ex6/);
    assert.match(await $(".graph svg").textContent(),/G>A/);
    assert.match(await $("article").innerText(),/VCF sites are annotations only/);
    await click("open");
    await $("#picker").setInputFiles(input);
    await click("header");
    await $("#pick-region").fill("syn1:1001-1360");
    await $("#pick-deletion").fill("1157-1220");
    await $("#open-form button").click();
    await $("#modal").waitFor({state:"hidden"});
    await stats("240,90,150,0");
    assert.match(await $("#source").textContent(),/Local files/);
    const config=JSON.parse(await download("config"));
    assert.deepEqual([config.region,config.deletion,config.per_hp,config.mapq],["syn1:1001-1360","1157-1220",45,20]);
    assert.ok(!JSON.stringify(config).includes(".bam"));
    await click("add");
    const attack = '<img src="https://invalid.invalid" onerror="bad()">';
    await $("#title").fill(attack);
    assert.equal(await $("img").count(),0);
    await $("#title").fill("Synthetic target");
    await click("explore");
    await $("#region").fill("syn1:3001-3096");
    await $("#deletion").fill("3052-3055");
    await $("#apply").click();
    await $("h1").filter({hasText:"3001-3096"}).waitFor();
    await click("add");
    await $("#columns").selectOption("2");
    await click("export");
    const pdf=await download("pdf");
    assert.ok(pdf.toString("ascii",0,5)==="%PDF-");
    assert.ok(!pdf.includes(Buffer.from("/Subtype /Image")));
    const svg=await download("svg");
    assert.match(svg.toString(),/Synthetic target/);
    assert.doesNotMatch(svg.toString(),/<image|<script/);
    const png=await download("png");
    assert.equal(png.readUInt32BE(16),Math.round(600*180/25.4));
    assert.equal(png.readUInt32BE(41),Math.round(600/0.0254));
    const saved=await download("project");
    const recipe=JSON.parse(saved);
    assert.equal(recipe.panels.length,2);
    assert.doesNotMatch(saved.toString(),/demo\.bam|reference\.fa|CIGAR|sequence|read_name/i);
    assert.ok((await download("methods")).includes("78/120 exact"));
    assert.equal(JSON.parse(await download("report")).panels.length,2);
    assert.ok((await download("plate-sampling")).includes("panel\treason"));
    const offline=await download("offline");
    assert.ok(offline.equals(html),"Offline copy must be byte-identical with no state or user data.");
    const replay=async buffer=>{
      await click("open");
      await $("#picker").setInputFiles(input);
      await $("#picker").setInputFiles({name:"plate.json",mimeType:"application/json",buffer});
      await click("header");
    };
    await click("clear");
    await replay(saved);
    await $("#modal").waitFor({state:"hidden"});
    await click("export");
    assert.ok((await download("svg")).equals(svg));
    recipe.panels[0].hash="changed";
    await replay(Buffer.from(JSON.stringify(recipe)));
    await $("#problem").filter({hasText:"Project integrity check failed"}).waitFor();
    await click("close");
    assert.ok((await download("svg")).equals(svg),"Failed replay must preserve the workspace");
    // Keep the project intact and change a BED label in panel B only. The first
    // panel will match, but a failed second panel must abort the complete replay.
    await click("open");
    await $("#picker").setInputFiles(input.slice(0,4));
    const changed=(await fs.readFile(input[4],"utf8")).replace("Ex4","Changed");
    await $("#picker").setInputFiles([
      {name:"exons.bed",mimeType:"text/plain",buffer:Buffer.from(changed)},
      {name:"original.json",mimeType:"application/json",buffer:saved}
    ]);
    await click("header");
    await $("#problem").filter({hasText:"Panel B changed"}).waitFor();
    await click("close");
    assert.ok((await download("svg")).equals(svg),"A late fingerprint failure must keep the original plate");
    await click("open");
    await $("#picker").setInputFiles(example("demo.bam"));
    assert.equal(await $("#read-header").isDisabled(),true);
    await $("#picker").setInputFiles({name:"broken.bai",mimeType:"application/octet-stream",buffer:Buffer.from("bad")});
    await click("header");
    await $("#problem").filter({hasText:/index|bai|short|truncated/i}).waitFor();
    await click("close");
    await click("clear");
    assert.equal(await $("#root svg").count(),0);
    assert.deepEqual(requests,[]);
    // Simulated HTTPS static origin. Fulfill just the initial document without starting a server.
    const origin="https://readplate.invalid/";
    await context.route(/^https?:/,route=>route.request().url()===origin?
      route.fulfill({contentType:"text/html; charset=utf-8",body:html}):route.abort());
    await context.setOffline(false);
    await page.goto(origin);
    await stats("240,90,150,0");
    if (!webkit) await context.setOffline(true);
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await click("open");
    await $("#picker").setInputFiles(input);
    await click("header");
    await $("#pick-region").fill("syn1:1001-1360");
    await $("#open-form button").click();
    await $("#modal").waitFor({state:"hidden"});
    await click("export-current");
    assert.ok((await download("pdf",false)).length>1000);
    assert.deepEqual(requests,[origin]);
    assert.deepEqual(errors,[]);
    assert.deepEqual(await page.evaluate(async()=>[localStorage.length,sessionStorage.length,(await indexedDB.databases()).length]),[0,0,0]);
    console.log("Web offline and simulated HTTPS passed. No external requests or web storage.");
  } finally {await browser.close();}
};
main().catch(e=>{console.error(e);process.exitCode=1;});
