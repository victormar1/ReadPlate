/* Disposable private instance. Only the exact generated HTML is served, never a directory. */
"use strict";
const assert = require("node:assert/strict");
const { randomBytes } = require("node:crypto");
const { once } = require("node:events");
const { readFile } = require("node:fs/promises");
const http = require("node:http");
const path = require("node:path");
const engines = require("playwright-core");

async function privateInstance(html, run) {
  const endpoint = "/" + randomBytes(24).toString("hex");
  let hits = 0;
  const server = http.createServer((req, res) => {
    if (req.method !== "GET" || req.headers.host !== host || req.url !== endpoint) {
      res.writeHead(404);
      res.end();
      return;
    }
    hits++;
    res.writeHead(200, {
      "Content-Type":"text/html; charset=utf-8",
      "Content-Length":html.length,
      "Cache-Control":"no-store",
      "Content-Security-Policy":"frame-ancestors 'none'",
      "X-Content-Type-Options":"nosniff",
      "Referrer-Policy":"no-referrer",
    });
    res.end(html);
  });
  server.listen(0,"127.0.0.1");
  await once(server,"listening");
  const host = "127.0.0.1:" + server.address().port;
  try {
    await run("http://" + host + endpoint);
    assert.equal(hits,1,"Only the initial document may be requested");
  } finally {
    server.close();
    server.closeAllConnections();
    await once(server,"close");
  }
}

const channel = process.env.BROWSER_CHANNEL || "chrome";
async function launchBrowser() {
  const type = ["webkit","firefox"].includes(channel) ? channel : "chromium";
  const options = {headless:true};
  if (process.env.RP_ENGINE_PATH) options.executablePath=process.env.RP_ENGINE_PATH;
  else if (type==="chromium") options.channel=channel;
  return engines[type].launch(options);
}

async function start(file, suite) {
  const html = await readFile(file);
  const browser = await launchBrowser();
  try {
    await privateInstance(html,async url=>{
      const context=await browser.newContext({acceptDownloads:true,viewport:{width:1366,height:850}});
      const page=await context.newPage();
      page.setDefaultTimeout(9000);
      const failures=[], requests=[];
      page.on("pageerror",err=>failures.push(err.message));
      page.on("websocket",()=>requests.push("websocket"));
      context.on("request",r=>{
        if (/^(https?|wss?):/.test(r.url())) requests.push(r.url()===url?"document":"unexpected");
      });
      await context.route(/^https?:/,route=>route.request().url()===url && route.request().isNavigationRequest()
        ?route.continue():route.abort());
      console.log(channel,browser.version(),"private loopback");
      await page.goto(url);
      const el=sel=>page.locator(sel);
      const click=id=>el('[data-do="'+id+'"]').first().click();
      const save=async id=>{
        const [download]=await Promise.all([page.waitForEvent("download"),click(id)]);
        return readFile(await download.path());
      };
      const stats=expected=>page.waitForFunction(value=>[...document.querySelectorAll(".stats strong")]
        .map(n=>n.textContent).join(" ")===value,expected);
      try {
        await stats("240 90 150 0");
        await suite({page,el,click,save,stats,html,context});
        assert.deepEqual(failures,[]);
        assert.deepEqual(requests,["document"]);
        assert.deepEqual(await page.evaluate(async()=>[
          localStorage.length,sessionStorage.length,
          indexedDB.databases?(await indexedDB.databases()).length:0,
          (await caches.keys()).length,(await navigator.serviceWorker.getRegistrations()).length
        ]),[0,0,0,0,0]);
        console.log("PASS private instance, one document, no additional network or web storage");
      } catch(err) {
        console.error("Page errors",failures,"visible error",await el("#problem").first().textContent({timeout:300}).catch(()=>"none"));
        throw err;
      } finally {await context.close();}
    });
  } finally {await browser.close();}
}
module.exports={start,launchBrowser};

async function regressions({page,el,click,save,stats,html}) {
  const fixtures=path.resolve(__dirname,"..","examples","data");
  const source=(...names)=>names.map(n=>path.join(fixtures,n));
  const pair=source("demo.bam","demo.bam.bai");
  const file=(name,text)=>({name,mimeType:"application/octet-stream",buffer:Buffer.from(text)});
  const problem=async regex=>el("#problem").filter({hasText:regex}).waitFor();
  const open=async(additional=[])=>{
    await click("open");
    await el("#picker").setInputFiles(pair);
    if(additional.length) await el("#picker").setInputFiles(additional);
    await click("header");
  };
  const submit=async (region="syn1:1001-1009")=>{
    await el("#pick-region").fill(region);
    await el("#open-form button").click();
  };
  const failOpen=async (additional,regex)=>{
    await open(additional);
    await submit();
    await problem(regex);
    await click("close");
    await stats("240 90 150 0");
  };
  assert.ok((await save("offline")).equals(html));
  await click("evidence");
  await el("#query").fill("7D");
  assert.match(await el("#rows h2").textContent(),/^0 matching/);
  await el("#query").fill("57d");
  assert.match(await el("#rows h2").textContent(),/^4 matching/);
  await click("alerts");
  await el("#event-query").fill("7D");
  assert.equal(await el("#events .alert").count(),0);
  await click("close");
  await click("explore");
  await el("#mapq").fill("30");
  await click("paper");
  assert.equal(await el("#mapq").inputValue(),"30");
  await click("export-current");
  assert.equal(await el("#apply").count(),1,"unapplied filters must block export");
  await click("discard");
  await el("#mapq").fill("25");
  await page.evaluate(()=>{
    document.querySelector("#apply").click();
    document.querySelector('#progress [data-do="cancel"]').click();
  });
  await el("#progress").waitFor({state:"hidden"});
  assert.equal(await el("#progress-text").textContent(),"");
  await stats("240 90 150 0");
  await click("discard");
  assert.equal(await el("#mapq").inputValue(),"20");
  await el("#mapq").fill("255");
  await el("#apply").click();
  await problem(/eligible/i);
  await click("close");
  await click("add");
  assert.equal(await el("#apply").count(),1,"a failed analysis must not silently add an old result");
  await click("discard");
  await click("export-current");
  const original=JSON.parse(await save("project"));
  const svg=await save("svg");
  const altered=structuredClone(original);
  altered.panels[0].settings.mapq=31; // same reads, different declared method
  await click("open");
  await el("#example-project").setInputFiles(file("edited.json",JSON.stringify(altered)));
  await problem(/integrity/);
  await click("close");
  assert.ok((await save("svg")).equals(svg));
  const legacy=structuredClone(original);
  delete legacy.integrity;
  delete legacy.schema;
  for (const accept of [false,true]) {
    await click("open");
    const warning=page.waitForEvent("dialog");
    page.once("dialog",d=>accept?d.accept():d.dismiss());
    await el("#example-project").setInputFiles(file("legacy.json",JSON.stringify(legacy)));
    assert.match((await warning).message(),/no settings checksum/);
    if (accept) {
      await el("#modal").waitFor({state:"hidden"});
      await click("export");
    } else await click("close");
    assert.ok((await save("svg")).equals(svg));
  }
  await click("open");
  await el("#example-project").setInputFiles(file("original.json",JSON.stringify(original)));
  await el("#modal").waitFor({state:"hidden"});
  await click("export");
  assert.ok((await save("svg")).equals(svg));
  page.once("dialog",d=>d.accept());
  await click("clear");
  assert.equal(await el("#progress-text").textContent(),"");
  assert.equal(await el("#root .graph").count(),0);
  await el("#root [data-do=demo]").click();
  await stats("240 90 150 0");
  const fa=await readFile(source("reference.fa")[0]);
  const fai=await readFile(source("reference.fa.fai")[0],"utf8");
  const shifted=fai.replace("\t6\t","\t7\t");
  await failOpen([file("ref.fa",fa),file("ref.fa.fai",shifted)],/FAI offset/);
  await failOpen([file("ref.fa",fa),file("ref.fa.fai",fai.replace("\t61","\t62"))],/FASTA/);
  await failOpen([file("bad.bed","syn1\t\t1005\tMissing start\n")],/decimal integer/);
  const fields="#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n";
  await failOpen([file("invalid.vcf",fields+"syn1\t1e3\t.\tG\tA\t60\tPASS\t.\n")],/decimal integer/);
  await failOpen([file("invalid.vcf",fields+"syn1\t1001\t.\t\tA\t60\tPASS\t.\n")],/REF/);
  const ref=fa.toString().split(/\r?\n/).slice(1).join("");
  const alt=ref[1000]==="A"?"C":"A";
  await failOpen([file("ref.fa",fa),file("ref.fa.fai",fai),
    file("ref.vcf",fields+"syn1\t1001\t.\t"+alt+"\tG\t60\tPASS\t.\n")],/REF disagrees/);
  const crlf=fa.toString().replaceAll("\n","\r\n");
  await open([file("ref.fa",crlf),file("ref.fa.fai","syn1\t6000\t7\t60\t62\n")]);
  await submit("syn1:1,001-1,360");
  await el("#modal").waitFor({state:"hidden"});
  await stats("240 90 150 0");
  assert.ok((await save("offline")).equals(html));
  await click("export-current");
  assert.ok((await save("pdf")).toString("ascii",0,5)==="%PDF-");
  const png=await save("png");
  assert.equal(png.readUInt32BE(16),4252);
  assert.equal(png.readUInt32BE(41),23622);
  await click("page");
  await el("#region").fill("syn1:1-6000");
  await el("#deletion").fill("1157-1157");
  await el("#apply").click();
  await el("h1").filter({hasText:"syn1:1-6000"}).waitFor();
  await click("add");
  await click("export");
  await el("#dpi").selectOption("300");
  await el("#print-warnings").filter({hasText:/target spans less than two pixels/}).waitFor();
  const report=JSON.parse(await save("report"));
  assert.ok(report.panels[1].warnings.some(w=>w.includes("two pixels")));
  assert.ok(!report.panels[0].warnings.some(w=>w.includes("two pixels")));
  assert.match((await save("methods")).toString(),/two pixels/);
  console.log("PASS exact CIGAR search, stale edits, session clear, replay integrity, track validation and downloads");
}
// Serve just the two built pages inside Playwright. Never send test inputs to a real website.
async function hosted(app, folder) {
  const root="https://readplate.test/";
  const pages=new Map([
    [root,await readFile(path.join(folder,"index.html"))],
    [root+"demo.html",await readFile(path.join(folder,"demo.html"))]
  ]);
  const browser=await launchBrowser();
  try {
    const context=await browser.newContext({acceptDownloads:true});
    const requests=[], failures=[];
    context.setDefaultTimeout(12000);
    context.on("page",p=>{
      p.on("pageerror",error=>failures.push(error.message));
      p.on("websocket",()=>failures.push("Unexpected socket"));
    });
    await context.route(/^https?:/,route=>{
      const r=route.request(), url=r.url();
      requests.push([r.method(),url]);
      if (!r.isNavigationRequest() || !pages.has(url)) return route.abort();
      return route.fulfill({contentType:"text/html; charset=utf-8",body:pages.get(url)});
    });
    const page=await context.newPage();
    await page.goto(root);
    const open=page.getByRole("button",{name:"Open your files",exact:true});
    const demo=page.getByRole("link",{name:"Try the demo",exact:true});
    await page.locator(".stats strong").first().waitFor();
    for (const width of [320,390,520,521,680,681,870,1100,1101,1280,1440]) {
      await page.setViewportSize({width,height:900});
      const a=await demo.boundingBox(), b=await open.boundingBox();
      assert.ok(a && b && a.x>=0 && Math.abs(a.y-b.y)<3 && a.x+a.width<=b.x && b.x+b.width<=width,
        "Both entry points must fit at width "+width);
    }
    await open.click();
    await page.locator("#picker").setInputFiles(["demo.bam","demo.bam.bai"].map(
      name=>path.resolve(__dirname,"..","examples","data",name)));
    await page.locator("#read-header").click();
    await page.locator("#pick-region").fill("syn1:1001-1360");
    await page.locator("#open-form button").click();
    await page.locator("#source").filter({hasText:"Local files"}).waitFor();
    assert.deepEqual(await page.locator(".stats strong").allTextContents(),["240","90","150","0"]);
    const [download]=await Promise.all([
      page.waitForEvent("download"),page.locator('footer [data-do="offline"]').click()
    ]);
    assert.ok((await readFile(await download.path())).equals(await readFile(app)),
      "Saving offline must restore the original build without site links or session state");
    assert.deepEqual(requests,[["GET",root]]);
    const [tab]=await Promise.all([context.waitForEvent("page"),demo.click()]);
    const picker=tab.getByRole("combobox",{name:"Example"});
    await picker.waitFor();
    assert.equal(await picker.locator("option").count(),5);
    assert.equal(await tab.locator('input[type="file"]').count(),0);
    assert.equal(await tab.evaluate(()=>window.opener===null && !document.referrer),true);
    await tab.close();
    assert.match(await page.locator("#source").innerText(),/Local files/);
    assert.deepEqual(requests,[["GET",root],["GET",root+"demo.html"]]);
    assert.deepEqual(failures,[]);
    console.log("PASS hosted BAM, offline HTML, responsive controls, isolated demo and two page requests");
  } finally {await browser.close();}
}
if(require.main===module)(process.argv[3] ? hosted(process.argv[2],process.argv[3]) :
  start(process.argv[2],regressions)).catch(err=>{
  console.error(err); process.exitCode=1;
});
