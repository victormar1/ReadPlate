// ReadPlate Web. Local file slices are only used by the disposable analysis worker.
(() => {
  'use strict';
  const by = id => document.getElementById(id);
  const esc = text => String(text ?? '').replace(/[&<>"']/g,c=>(
    {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const bytes = s => Uint8Array.from(atob(s),x=>x.charCodeAt(0));
  const code = document.currentScript.textContent;
  const css = document.querySelector('style').textContent;
  const version = build.version;
  const pages = ['Explore','Evidence','Studio','Export'];
  const labels = ['Unassigned','HP1','HP2'];
  const examples = [
    ['64 bp deletion','syn1:1001-1360','1157-1220'],
    ['4 bp deletion','syn1:3001-3096','3052-3055'],
    ['Soft clips + SNP','syn1:5001-5420',''],
    ['Unassigned + VCF','syn1:5001-5420',''],
    ['Two phase sets','syn1:1001-3096','1157-1220']
  ];
  const controls = {
    mapq:['Min MAPQ',20,0,255], perHp:['Rows / HP',45,1,500],
    unphased:['Unassigned',null,0,1000], seed:['Seed',0,0,2147483647],
    minClip:['Min clip (bp)',30,1,100000], minIns:['Min ins. (bp)',5,1,100000],
    minBaseq:['Min base Q',0,0,93], anchor:['Anchor (bp)',0,0,10000],
    tolerance:['Tolerance (bp)',0,0,10000],
    minDepth:['Min site depth',20,1,100000], minAlt:['Min alt count',5,1,100000],
    minPercent:['Min alt (%)',10,0,100]
  };
  const switches = {
    mismatches:['Base differences',true], clips:['Soft clips',true], insertions:['Insertions',true],
    excludeDuplicates:['Exclude duplicates',false], excludeQcfail:['Exclude failed QC',false],
    excludeMapq255:['Exclude MAPQ 255',false]
  };
  const roles = {cram:'CRAM',crai:'CRAI',bam:'BAM',index:'BAI / CSI',fasta:'FASTA',fai:'FAI',bed:'BED',vcf:'VCF'};
  const roleFor = {cram:'cram',crai:'crai',bam:'bam',bai:'index',csi:'index',fa:'fasta',fna:'fasta',fasta:'fasta',
    fai:'fai',bed:'bed',vcf:'vcf',json:'project'};
  const initial = () => ({files:{},demo:null,contigs:[],current:null,panels:[],edit:0,
    page:0,columns:1,widthMm:180,dpi:600,paper:false,filter:'',subset:'all',group:'all',alert:null,offset:0});
  let state = initial(), pending={}, stop=null, toastTimer;
  const downloads = new Set();
  function forgetDownloads() {
    for (const url of downloads) URL.revokeObjectURL(url);
    downloads.clear();
  }
  const sum = counts => Object.values(counts).reduce((a,b)=>a+b,0);
  const num = n=>Number(n).toLocaleString('en-US');
  const locus = o=>o.contig+':'+(o.lo+1)+'-'+o.hi;
  const targetText = o=>o.target?(o.target[0]+1)+'-'+o.target[1]:'';
  const panelLabel = i=>String.fromCharCode(65+i);
  const count = (rows,fn)=>rows.reduce((n,r)=>n+Number(fn(r)),0);
  const action = (id,text,cl='',attrs='')=>`<button type="button" class="${cl}" data-do="${id}" ${attrs}>${esc(text)}</button>`;
  const choices = (values,selected)=>values.map(([id,text])=>`<option value="${esc(id)}" ${String(id)===String(selected)?'selected':''}>${esc(text)}</option>`).join('');
  const input = (id,label,value,attrs='')=>`<label>${esc(label)}<input autocomplete="off" spellcheck="false" id="${id}" value="${esc(value)}" ${attrs}></label>`;
  function check(condition,message) { if (!condition) throw new Error(message); }
  function toast(message) {
    clearTimeout(toastTimer);
    by('notice').textContent=message;
    toastTimer=setTimeout(()=>by('notice').textContent='',4500);
  }
  function dialog(title,content) {
    by('modal').innerHTML=`<div class="line"><h2>${esc(title)}</h2>${action('close','×','close','aria-label="Close"')}</div>
      ${content}<p role="alert" id="problem"></p>`;
    by('modal').showModal();
  }
  function error(err) {
    if (err?.name==='AbortError') return;
    if (!by('modal').open) dialog('Check your request','');
    by('problem').textContent=err.message || 'This operation could not be completed.';
    by('problem').scrollIntoView({block:'nearest'});
  }
  // Under file:// some browsers cannot read File objects inside a blob worker.
  // Keep the handles in the page and transfer only the indexed ranges requested.
  async function sendSlice(files,{role,start,end},port) {
    try {
      const file=Object.hasOwn(files,role) && files[role];
      check(file && Number.isSafeInteger(start) && Number.isSafeInteger(end) &&
        start>=0 && start<=end && end<=file.size && end-start<=256*1024*1024,'Invalid local range.');
      const bytes=await file.slice(start,end).arrayBuffer();
      check(bytes.byteLength===end-start,'Incomplete local read.');
      port.postMessage(bytes,[bytes]);
    } catch {port.postMessage(null);}
    finally {port.close();}
  }
  function analyze(files,settings=null) {
    check(!stop,'An analysis is already running.');
    check(self.isSecureContext && crypto.subtle && self.DecompressionStream && self.Worker,
      'Use a recent desktop browser over HTTPS or open the offline HTML file from disk.');
    const parts=files.cram?[bytes(build.cram),'\n;\n',bytes(build.worker)]:[bytes(build.worker)];
    const url=URL.createObjectURL(new Blob(parts,{type:'text/javascript'}));
    let worker;
    return new Promise((resolve,reject)=>{
      worker=new Worker(url);
      stop=()=>reject(new DOMException('Analysis cancelled','AbortError'));
      by('progress-text').textContent=settings?'Analyzing '+locus(settings)+' on this device…':files.cram?'Reading CRAM header…':'Reading BAM header and index…';
      by('progress').showModal();
      worker.onerror=e=>{e.preventDefault(); reject(new Error('The local worker stopped. Check browser support and memory.'));};
      worker.onmessage=({data,ports})=>{
        if (ports.length) return sendSlice(files,data,ports[0]);
        if (data.error) reject(new Error(data.error));
        else resolve(data.result);
      };
      if (location.protocol==='file:') {
        const ranges=Object.fromEntries(Object.entries(files).map(([role,f])=>[role,{
          size:f.size,lastModified:f.lastModified,gzip:/\.gz$/i.test(f.name)
        }]));
        worker.postMessage({ranges,settings});
      } else worker.postMessage({files,settings});
    }).finally(()=>{
      worker?.terminate();
      URL.revokeObjectURL(url);
      stop=null;
      by('progress').close();
      by('progress-text').textContent='';
    });
  }
  function validated(value) {
    const m=/^([^\s:]+):\s*([\d,]+)\s*[-–]\s*([\d,]+)$/.exec(value.region?.trim());
    check(m,'Use contig:start-end, for example syn1:1001-1360.');
    const coord = s=>{
      check(/^(?:\d+|\d{1,3}(?:,\d{3})+)$/.test(s),'Invalid coordinate grouping.');
      return Number(s.replaceAll(',',''));
    };
    const lo=coord(m[2])-1,hi=coord(m[3]);
    check(lo>=0 && hi>lo && hi-lo<=100000 && Number.isSafeInteger(hi),'Select 1–100,000 bp. Both endpoints are included.');
    let target=null;
    if (value.deletion) {
      const t=/^([\d,]+)\s*[-–]\s*([\d,]+)$/.exec(value.deletion.trim());
      check(t,'Use start-end for the deletion or leave it empty.');
      target=[coord(t[1])-1,coord(t[2])];
      check(target[0]>=lo && target[1]<=hi && target[1]>target[0],'The deletion must be inside the window.');
    }
    const o={contig:m[1],lo,hi,target,all:value.all===true};
    for (const [k,[label,def,min,max]] of Object.entries(controls)) {
      const v=value[k]===undefined?def:value[k];
      if (k==='unphased' && (v==='' || v===null)) {o[k]=null;continue;}
      check(/^\d+$/.test(String(v)) && +v>=min && +v<=max,label+' must be an integer from '+min+' to '+max+'.');
      o[k]=+v;
    }
    o.minFraction=o.minPercent/100;
    for (const [k,[,def]] of Object.entries(switches)) {
      check(value[k]===undefined || typeof value[k]==='boolean','Invalid filter.');
      o[k]=value[k]??def;
    }
    return o;
  }
  const spec = o=>({...Object.fromEntries([...Object.keys(controls),...Object.keys(switches)].map(k=>[k,o[k]])),
    region:locus(o),deletion:targetText(o),all:o.all});
  async function run(files,o,title='') {
    const result=await analyze(files,o);
    return {o,result,title};
  }
  function resetFilters(){
    Object.assign(state,{offset:0,filter:'',group:'all',subset:'all',alert:null});
  }
  function setCurrent(panel) {
    state.current=panel;
    resetFilters();
    draw(0);
  }
  function synthetic(n) {
    const names={bam:n===3?'untagged.bam':'demo.bam',fasta:'reference.fa',fai:'reference.fa.fai',bed:'exons.bed'};
    names.index=names.bam+'.bai';
    if (n===3 || n===2) names.vcf='variants.vcf';
    return Object.fromEntries(Object.entries(names).map(([k,name])=>[k,new File([bytes(build.data[name])],name)]));
  }
  async function demo(n) {
    const files=synthetic(n);
    const [title,region,deletion]=examples[n];
    const current=await run(files,validated({region,deletion}),title);
    state={...initial(),files,demo:n,contigs:[{name:'syn1',length:6000}]};
    by('modal').close();
    setCurrent(current);
  }
  function fileDialog() {
    pending={};
    dialog('Open on this device',`
      <p>Choose one coordinate-sorted sample. Files stay on this device. Opening a new dataset replaces this workspace.</p>
      <label id="drop">${icon('folder')}<b>Drop files here or browse</b>
      <span>BAM + BAI or CSI</span><span>CRAM + CRAI + FASTA + FAI</span>
      <input type="file" id="picker" multiple aria-label="Select local files"></label>
      <div id="picked"></div>
      <p class="hint">For CRAM, use the original uncompressed reference and its index. FASTA is optional for BAM. Add BED or VCF for annotation. Add a ReadPlate Web project JSON to replay a plate.</p>
      <div id="setup"></div>
      <div class="line"><button class="primary" data-do="header" id="read-header">Read header</button>${action('reset-files','Reset')}</div>
      <hr><h3>Try a synthetic BAM</h3><div class="examples">${examples.map(([name],i)=>action('demo',name,'',`data-id="${i}"`)).join('')}</div>
      <label class="link">Reopen a synthetic project<input type="file" id="example-project" accept=".json"></label>`);
    const drop=by('drop');
    drop.ondragover=e=>{e.preventDefault();drop.classList.add('over');};
    drop.ondragleave=()=>drop.classList.remove('over');
    drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');addFiles(e.dataTransfer.files);};
    listFiles();
  }
  function listFiles() {
    by('problem').textContent='';
    by('setup').innerHTML='';
    by('picked').innerHTML=Object.entries(pending).map(([key,f])=>`<div class="file">
      <b>${roles[key]||'Project'}</b><span>${esc(f.name)}</span><small>${size(f.size)}</small>
      ${action('remove-file','×','ghost',`data-id="${key}" aria-label="Remove ${key}"`)}</div>`).join('');
    by('read-header').hidden=false;
    const required=pending.cram || pending.crai ? ['cram','crai','fasta','fai'] : ['bam','index'];
    const missing=required.filter(k=>!pending[k]);
    by('read-header').disabled=missing.length>0;
    if (missing.length && Object.keys(pending).length) {
      by('setup').textContent='Still needed: '+missing.map(k=>roles[k]).join(' + ');
    }
    by('read-header').textContent=pending.project?'Replay project':'Read header';
  }
  function addFiles(files) {
    try {
      const next={...pending};
      for (const f of files) {
        const name=f.name.toLowerCase();
        const ext=name.replace(/\.(bed|vcf)\.gz$/,'.$1').split('.').pop();
        const role=Object.hasOwn(roleFor,ext)?roleFor[ext]:null;
        check(role,'Unsupported file. Choose BAM + BAI/CSI, CRAM + CRAI, uncompressed FASTA + FAI, BED, VCF or a Web project.');
        check(!next[role],'Only one '+(roles[role]||'project')+' per workspace. Remove it before replacing it.');
        next[role]=f;
      }
      check(!((next.cram || next.crai) && (next.bam || next.index)),
        'Choose either BAM + BAI/CSI or CRAM + CRAI. Reset to switch formats.');
      pending=next;
      listFiles();
    } catch (e) {error(e);}
  }
  function size(n) {
    const i=Math.min(4,Math.max(0,Math.floor(Math.log2(n||1)/10)));
    return (n/1024**i).toFixed(i===0?0:1)+' '+['B','KiB','MiB','GiB','TiB'][i];
  }
  const contigs = refs=>`<datalist id="refs">${refs.slice(0,2000).filter(c=>c.length>0).map(c=>
    `<option value="${esc(c.name)}:1-${Math.min(c.length,1000)}">${num(c.length)} bp</option>`).join('')}</datalist>`;
  const locationFields = (region,deletion,refs)=>input('region','Region · 1-based inclusive',region,'list="refs" placeholder="chr1:1001-1360"')+
    contigs(refs)+input('deletion','Target deletion · optional',deletion,'placeholder="start-end"');
  async function header() {
    check(Boolean(pending.fasta)===Boolean(pending.fai),'Choose both FASTA and FAI or remove the reference.');
    const {project,...files}=pending;
    const {contigs:refs}=await analyze(files);
    if (project) return restore(project,files,refs);
    const first=refs[0];
    check(first,'No contigs in the alignment header.');
    by('read-header').hidden=true;
    by('setup').innerHTML=`<p>${num(refs.length)} contigs · ${esc(first.name)} (${num(first.length)} bp)${refs.length>1?' …':''}</p>
      <form id="open-form" autocomplete="off">${locationFields('','',refs).replaceAll('id="','id="pick-').replace('list="refs"','list="pick-refs"')}
      <p class="hint">Confirm the assembly and matching index. Up to 100,000 bp per window. MAPQ ≥ 20.</p>
      <button class="primary">Analyze window</button></form>`;
    by('open-form').onsubmit=async e=>{
      e.preventDefault();
      try {
        const o=validated({region:by('pick-region').value,deletion:by('pick-deletion').value});
        const panel=await run(files,o);
        state={...initial(),files,contigs:refs};
        by('modal').close();
        setCurrent(panel);
      } catch(err){error(err);}
    };
    by('pick-region').focus();
  }
  function icon(key) {
    const paths={
      folder:'M2 6h7l2 2h11v12H2z M12 11v6 M9 14h6',
      zoom:'M16 16l5 5 M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M10 7v6 M7 10h6',
      eye:'M2 12Q12 -2 22 12Q12 26 2 12Z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
      lock:'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3'
    };
    return `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="${paths[key]}"/></svg>`;
  }
  function geometry(p) {
    const {o,result:r,title}=p;
    const rows=r.rows.filter(x=>x.display).sort((a,b)=>a.display-b.display);
    return {title,contig:o.contig,lo:o.lo,hi:o.hi,target:o.target,rows,
      depth:r.depth,features:r.features,sites:r.sites,
      multiplePs:new Set(r.rows.filter(row=>row.hp).map(row=>row.ps)).size>1};
  }
  const opts = ()=>({widthMm:state.widthMm,columns:state.columns,dark:false});
  function chart(panels,options) {
    try {return RPPlot.svg(panels.map(geometry),options);}
    catch (e) {return `<p class="problem">${esc(e.message)}</p>`;}
  }
  function groups(p) {
    const sets = new Set(p.result.rows.filter(r=>r.hp).map(r=>r.ps));
    const groups = new Map();
    for(const row of p.result.rows) {
      const key=(row.hp && sets.size>1?'PS '+(row.ps??'?')+' · ':'')+labels[row.hp];
      if (!groups.has(key)) groups.set(key,{label:key,hp:row.hp,n:0,shown:0,overlap:0,exact:0,classes:new Map()});
      const g=groups.get(key);
      g.n++;
      if (row.display) g.shown++;
      if (!p.o.target || row.targetClass==='outside') continue;
      g.overlap++;
      if (row.targetClass==='exact') g.exact++;
      g.classes.set(row.targetClass,(g.classes.get(row.targetClass)||0)+1);
    }
    return [...groups.values()].sort((a,b)=>(a.hp||3)-(b.hp||3));
  }
  function sideForm(p) {
    const {o}=p;
    const fields=Object.entries(controls).map(([k,[label,,min,max]])=>
      input(k,label,o[k]??'',`type="number" min="${min}" max="${max}" placeholder="Auto" ${k==='unphased'?'':'required'}`));
    return `<aside class="settings">
      <div class="line"><h2>Input</h2>${action('open','Change','link')}</div>
      <div class="file-title">${icon('folder')}<span>${state.files.cram?'Local CRAM':state.demo===null?'Local BAM':'Synthetic BAM'}<small>${size((state.files.cram || state.files.bam).size)} · ${state.contigs.length} contig${state.contigs.length===1?'':'s'}</small></span></div>
      <div class="tracks">${Object.keys(state.files).map(k=>`<span>${k==='index'?state.files.index.name.toLowerCase().endsWith('.csi')?'CSI':'BAI':roles[k]}</span>`).join('')}</div>
      <form id="filters" autocomplete="off">
        ${locationFields(locus(o),targetText(o),state.contigs)}
        <div class="grid2">${fields.slice(0,2).join('')}</div>
        <details><summary>More filters</summary><div class="grid2">${fields.slice(2).join('')}</div>
        ${Object.entries(switches).map(([k,[label]])=>`<label><input id="${k}" type="checkbox" ${o[k]?'checked':''}>${esc(label)}</label>`).join('')}
        <p>Unassigned auto limit is 10 with ≥20 HP-tagged rows, otherwise twice the HP limit. The seed affects selection only.</p></details>
        <button class="primary wide" id="apply">Analyze window</button>
        <small id="dirty" role="status"></small>
        ${action('discard','Discard edits','link','hidden id="discard"')}
      </form>
      <details class="examples-menu" ${state.demo!==null?'open':''}><summary>Synthetic examples</summary>
      ${examples.map(([name],i)=>action('demo',name,i===state.demo?'selected':'',`data-id="${i}"`)).join('')}</details>
    </aside>`;
  }
  function summaries(p) {
    return `<div class="groups">${groups(p).map(g=>`<div class="group hp${g.hp}">
      <div class="line"><b>${esc(g.label)}</b><small>${num(g.shown)} / ${num(g.n)} shown</small></div>
      <div class="meter"><div style="width:${100*g.shown/g.n}%"></div></div>
      ${p.o.target?`<div class="value">${g.overlap?num(g.exact)+' / '+num(g.overlap):'—'} <small>exact / overlapping</small></div>
      <small>${[...g.classes].filter(([k])=>k!=='exact').map(([k,n])=>n+' '+esc(k)).join(' · ')}</small>`:''}
      </div>`).join('')}</div>`;
  }
  const keyOf=f=>f.kind==='target'?'Target':f.length+f.kind;
  const where=f=>f.start?num(f.start)+'–'+num(f.end):'after '+num(f.after)+(f.side?' '+f.side:'');
  function alerts(p) {
    const {flags}=p.result;
    const lost=count(flags,f=>f.reason==='omitted');
    return `<div class="line"><h2>Sampling alerts</h2><span class="tag">${num(flags.length)}</span></div>
      <p>${lost?num(lost)+' checks lost every supporting row.':flags.length?'Selected proportions shifted.':'No alerts in the checked inventory.'}</p>
      ${flags.slice(0,4).map((f,i)=>`<button class="alert" data-do="alert" data-id="${i}">
      <span><b>${esc(keyOf(f))}</b> ${esc(labels[f.hp])} ${esc(f.ps??'')}<small>${esc(where(f))}</small></span>
      <span>${f.selected} / ${f.full} <small>retained ›</small></span></button>`).join('')}
      ${flags.length?action('alerts','Browse all '+num(flags.length),'link'):''}`;
  }
  function observed(p) {
    // Count original CIGAR boundaries. Never classify clipped screen coordinates.
    const counts=new Map();
    for (const row of p.result.rows) {
      let pos=row.start;
      for(const [,value,op] of row.cigar.matchAll(/(\d+)([MIDNSHP=X])/g)){
        const n=Number(value);
        if (op==='D' && n>=20 && pos>p.o.lo && pos+n<p.o.hi) {
          const key=(pos+1)+'-'+(pos+n);
          counts.set(key,(counts.get(key)||0)+1);
        }
        if ('MDN=X'.includes(op)) pos+=n;
      }
    }
    const candidates=[...counts].filter(([,n])=>n>=2).sort((a,b)=>b[1]-a[1]);
    return `<details><summary>Observed deletions (${candidates.length})</summary>
      <p>Top 10 CIGAR D intervals of at least 20 bp, strictly inside the window and present on at least two eligible alignments. Select one to fill the target, then analyze. Counts include complex alignments.</p>
      ${candidates.slice(0,10).map(([interval,n])=>action('target',interval+' ('+n+')','item','data-id="'+interval+'"')).join('')}</details>`;
  }
  function explore(p) {
    const {o,result:r}=p;
    const eligible=r.rows.length,shown=sum(r.shown),excluded=sum(r.excluded);
    const ex=Object.entries(r.excluded).filter(([,n])=>n).map(([k,v])=>esc(k.replaceAll('_',' '))+' '+num(v)).join(' · ');
    const title=o.target?(o.target[1]-o.target[0])+' bp deletion target':'Read alignments';
    return `<div class="workspace">${sideForm(p)}
      <article>
        <div class="line top"><div><small>${esc(title)} · ${num(o.hi-o.lo)} bp window</small>
        <h1>${esc(locus(o))}</h1></div>
        <div class="buttons">${action('add','+ Add to plate')}${action('export-current','Export','primary')}</div></div>
        <div class="instrument">
        <div class="line"><div class="segment">${action('dark','Screen',state.paper?'':'active')}${action('paper','Paper',state.paper?'active':'')}</div>
        <div class="buttons">${action('back','←','','aria-label="Move left"')}${action('zoom-in','+','','aria-label="Zoom in"')}${action('zoom-out','−','','aria-label="Zoom out"')}${action('next','→','','aria-label="Move right"')}</div>
        ${action('all',o.all?'Restore limits':'All rows',o.all?'active':'',`aria-pressed="${o.all}"`)}</div>
        <div class="graph ${state.paper?'paper':''}">${chart([p],{widthMm:180,columns:1,dark:!state.paper})}</div>
        <div class="legend">
          ${[1,2,0].filter(h=>r.shown[h]).map(h=>`<span class="hp${h}">${labels[h]}</span>`).join('')}
          <output id="pointer-depth" aria-hidden="true"></output>
        </div>
        <div class="stats">${[[eligible,'Eligible'],[shown,'Displayed'],[eligible-shown,'Omitted'],[excluded,'Excluded']].map(([n,k])=>`<div><strong>${num(n)}</strong><small>${k}</small></div>`).join('')}</div>
        </div>
        <p>Depth uses all eligible alignments before sampling. Moving or zooming reanalyzes the interval and can change the sample. ${ex?'Excluded · '+ex:''}</p>
        ${r.warnings.map(x=>`<p class="warning">${esc(x)}</p>`).join('')}
        <div class="line"><h2>Depth at position</h2><output id="depth"></output></div>
        <input aria-label="Inspect depth" type="range" id="probe" min="${o.lo+1}" max="${o.hi}" value="${Math.ceil((o.lo+o.hi)/2)}">
        <div class="line"><span>${action('depth','Depth TSV','link')} &nbsp; ${action('config','CLI settings','link')}</span>${action('evidence','Inspect alignments ›','link')}</div>
      </article>
      <aside class="metrics"><h2>${o.target?'Target support':'Eligible alignments'}</h2>
      ${o.target?`<p class="mono">${esc(targetText(o))} · ${o.anchor} bp anchors</p>`:''}
      ${summaries(p)}${observed(p)}
      <p>HP tags describe local phase. Counts refer to alignments, not genotypes or allele fractions.</p>
      <hr>${alerts(p)}</aside></div>`;
  }
  function flagMatch(f,row) {
    if (+f.hp!==row.hp) return false;
    if (f.ps!=null && f.ps!==(row.ps===null?'?':'P'+row.ps)) return false;
    if (f.kind==='target') return row.targetClass==='exact';
    let pos=row.start;
    for (const [,value,op] of row.cigar.matchAll(/(\d+)([MIDNSHP=X])/g)) {
      const n=Number(value);
      if (f.kind===op && f.length===n && pos===(f.start?f.start-1:f.after) &&
          (!f.side || f.side===(pos===row.start?'left':'right'))) return true;
      if ('MDN=X'.includes(op)) pos+=n;
    }
    return false;
  }
  function evidence(p) {
    const f=state.alert;
    return `<article class="page"><div class="line"><h1>Alignment evidence</h1>
      <div class="buttons">${action('alerts','Sampling alerts')}${action('sampling','Sampling TSV')}${action('explore','Back to locus','primary')}</div></div>
      <p>${esc(locus(p.o))} · CIGARs and coordinates can be sensitive. Row numbers refer to the current drawing.</p>
      ${f?`<div class="line warning">${esc(labels[f.hp]+' '+keyOf(f)+' '+where(f))} · ${f.full} supporting, ${f.selected} drawn ${action('reset-search','Clear event')}</div>`:''}
      <div class="buttons search">${input('query','CIGAR or target class',state.filter,'placeholder="e.g. 57D"')}
      <label>Rows<select id="subset">${choices([['all','All eligible'],['shown','Displayed'],['omitted','Omitted']],state.subset)}</select></label>
      <label>HP tag<select id="group">${choices([['all','All groups'],[1,'HP1'],[2,'HP2'],[0,'Unassigned']],state.group)}</select></label>
      ${action('reset-search','Reset')}</div><div id="rows"></div></article>`;
  }
  function showRows() {
    const q=state.filter.toLowerCase();
    // A complete query such as 7D cannot match the tail of 57D.
    const operation=/^(?:\d+[midnshp=x])+$/.test(q) ? new RegExp('(?:^|[^0-9])'+q,'i') : null;
    const matches=state.current.result.rows.filter(r=>
      (state.group==='all' || r.hp===+state.group) &&
      (state.subset==='all' || Boolean(r.display)===(state.subset==='shown')) &&
      (!state.alert || flagMatch(state.alert,r)) &&
      (!q || (operation ? operation.test(r.cigar) :
        r.cigar.toLowerCase().includes(q) || r.targetClass?.includes(q))));
    const from=state.offset;
    by('rows').innerHTML=`<div class="line"><h2>${num(matches.length)} matching</h2>
      <div class="buttons">${matches.length?`${from+1}–${Math.min(from+50,matches.length)}`:''}
      ${action('prev-rows','Previous','',from?'':'disabled')}${action('next-rows','Next','',from+50<matches.length?'':'disabled')}</div></div>
      <div class="scroll"><table><thead><tr>${['Row','Group','PS','Alignment','MAPQ','Strand','Target','CIGAR'].map(x=>'<th>'+x+'</th>').join('')}</tr></thead>
      <tbody>${matches.slice(from,from+50).map(r=>`<tr><td>${r.display||'Omitted'}</td><td class="hp${r.hp}">${labels[r.hp]}</td>
      <td>${esc(r.ps??'—')}</td><td>${num(r.start+1)}–${num(r.end)}</td><td>${r.mapq}</td><td>${r.reverse?'−':'+'}</td>
      <td>${esc(r.targetClass||'—')}</td><td class="cigar">${esc(r.cigar)}</td></tr>`).join('')}</tbody></table></div>`;
  }
  function alertDialog() {
    dialog('Sampling alerts',`<p>Each check compares event support in the drawing and among eligible rows. A pattern can trigger more than one check. Select a row to inspect.</p>
      <div class="buttons">${input('event-query','Filter events','','placeholder="57D or HP1"')}${action('sampling','Save all TSV')}</div>
      <div id="events"></div>`);
    const flags=state.current.result.flags;
    let offset=0;
    function refresh(){
      const q=by('event-query').value.toLowerCase();
      const items=flags.map((f,i)=>[f,i]).filter(([f])=>
        /^\d+[dins]$/.test(q) ? keyOf(f).toLowerCase()===q :
          [f.reason,labels[f.hp],keyOf(f),where(f),f.start,f.after,f.ps].join(' ').toLowerCase().includes(q));
      by('events').innerHTML=`<div class="line"><p>${num(items.length)} checks</p><div class="buttons">
        <button id="prev" ${offset?'':'disabled'}>Previous</button><button id="next-alerts" ${offset+50<items.length?'':'disabled'}>Next</button></div></div>`+
        items.slice(offset,offset+50).map(([f,i])=>`<button class="alert" data-do="alert" data-id="${i}">
        <span>${esc([keyOf(f),labels[f.hp],f.ps].join(' '))} <small>${esc(where(f))}</small></span>
        <span>${f.full}/${f.eligible} → ${f.selected}/${f.shown}<small>${esc(f.reason)}</small></span></button>`).join('');
      by('prev').onclick=()=>{offset-=50;refresh();};
      by('next-alerts').onclick=()=>{offset+=50;refresh();};
    }
    by('event-query').oninput=()=>{offset=0;refresh();};
    refresh();
  }
  // Use the plotted span after margins, group labels and columns. Keep true CIGAR
  // widths even when a raster export cannot resolve them.
  function printWarnings(p) {
    const svg=document.querySelector('#plate svg');
    if (!svg) return ['No plate preview is available. Resolve the layout error before drawing this panel.'];
    const px=Math.round(state.widthMm*state.dpi/25.4)/svg.viewBox.baseVal.width;
    const perBase=svg.dataset.plotWidth*px/(p.o.hi-p.o.lo);
    const warnings=[], {target}=p.o;
    if (target && (target[1]-target[0])*perBase<2)
      warnings.push('The target spans less than two pixels in the PNG. Use a narrower window to show its boundaries.');
    if (perBase<1 && p.result.rows.some(r=>r.display && (r.mismatches.length ||
      r.dels.some(([a,b])=>(b-a)*perBase<1))))
      warnings.push('Some displayed deletions or base differences occupy less than one pixel at genomic scale. Inspect a narrower window or zoom into the vector figure.');
    if (svg.dataset.rowGap*px<1 && sum(p.result.shown)>1)
      warnings.push('Row spacing is below one pixel in the PNG. Use a higher resolution or check the vector figure.');
    return warnings;
  }
  function updatePrintWarnings() {
    if (!by('print-warnings')) return;
    by('print-warnings').innerHTML=state.panels.map((p,i)=>printWarnings(p).map(text=>
      `<p class="warning"><b>${panelLabel(i)} · ${state.dpi} dpi</b> ${esc(text)}</p>`).join('')).join('');
  }
  function studio(exporting) {
    const {panels,edit}=state;
    if (!panels.length) return `<article class="page"><h1>Build a plate</h1><p>Add the current window to start.</p>${action('add','+ Add current window','primary')}</article>`;
    const p=panels[edit];
    const layout=`<div class="grid2"><label>Width<select id="widthMm">${choices([85,90,120,180,210].map(n=>[n,n+' mm']),state.widthMm)}</select></label>
      <label>Columns<select id="columns">${choices([[1,1],[2,2]],state.columns)}</select></label></div>`;
    const preview=`<article class="sheet"><div class="line"><h1>${exporting?'Export plate':'Plate Studio'}</h1>
      <div class="buttons">${panels.length} panel${panels.length===1?'':'s'} · ${state.widthMm} mm
      ${exporting?action('studio','Edit plate'):action('export','Export plate','primary')}</div></div>
      <div id="print-warnings" role="status"></div>
      <div class="paper graph" id="plate">${chart(panels,opts())}</div>
      <p>Check label spacing and row separation at print size. The paper preview uses all panel settings at the time each window was added.</p>
      ${panels.map((x,i)=>`<p class="caption"><b>${panelLabel(i)}</b> ${esc(caption(x))}</p>`).join('')}</article>`;
    const editor=`<h2>Panels</h2>${panels.map((item,i)=>`<button class="item ${edit===i?'selected':''}" data-do="select" data-id="${i}">
      ${panelLabel(i)} &nbsp; ${esc(item.title||locus(item.o))}</button>`).join('')}
      ${input('title','Panel title',p.title,'maxlength="72" placeholder="Optional"')}
      <div class="buttons">${action('up','↑','','aria-label="Move up" '+(edit?'':'disabled'))}${action('down','↓','','aria-label="Move down" '+(edit<panels.length-1?'':'disabled'))}${action('remove','Remove')}</div>
      ${action('revisit','Explore this panel','wide')}${action('explore','Choose another window','wide')}
      <hr><h2>Layout</h2>${layout}${action('project','Save project','wide')}
      <p>One dataset per plate. Open a project with its files to recalculate every panel.</p>`;
    const downloads=`<h2>Publication files</h2>${layout}
      <label>PNG resolution<select id="dpi">${choices([300,600].map(i=>[i,i+' dpi']),state.dpi)}</select></label>
      <div class="downloads">${action('pdf','Vector PDF','primary')}${action('svg','Editable SVG')}${action('png','High-resolution PNG')}</div>
      <hr><h2>Reproducibility</h2>
      <div class="downloads">${action('methods','Methods + captions')}${action('plate-sampling','Sampling TSV')}
      ${action('report','Counts + warnings JSON')}${action('project','Project JSON')}</div>
      <p>Keep exports private. Even intervals, counts and labels can identify a sample. Project files require the original data to reopen.</p>`;
    return `<div class="board">${preview}<aside>${exporting?downloads:editor}</aside></div>`;
  }
  function caption(p) {
    const {o,result:r}=p;
    const groupsText=groups(p).map(g=>g.label+' '+g.shown+'/'+g.n+' shown'+
      (o.target && g.overlap?', '+g.exact+'/'+g.overlap+' exact among overlapping alignments':'')).join('. ');
    return locus(o)+(o.target?' (deletion target '+targetText(o)+')':'')+'. '+groupsText+
      '. Depth uses all '+r.rows.length+' eligible primary alignments at MAPQ ≥ '+o.mapq+
      '. '+r.flags.length+' sampling alerts. HP labels do not establish origin or genotype.';
  }
  function methods() {
    return `ReadPlate Web ${version} · ${state.demo===null?'local alignment':'synthetic example'}\n`+
      'Coordinates are 1-based inclusive. Only mapped primary alignments passing MAPQ were eligible. '+
      'Coverage counts M, = and X before sampling. D is a deletion, N a reference skip, and soft clips are projected. '+
      'Existing HP tags only. No haplotagging. Phase labels can switch between blocks. '+
      'The default selection ranks reads by SHA-256 of seed, read group, read identifier and mate flags independently of target support. '+
      'Reported omissions and shifts concern CIGAR patterns, not variant calls. A shift means at least 10 percentage points. '+
      (state.files.cram?'CRAM was decoded locally using @gmod/cram 15.0.0, CRAI and the supplied reference FASTA. ':'')+
      'Do not estimate allele fractions from displayed rows.\nInputs: '+Object.keys(state.files).join(', ')+
      '\nPlate width (mm): '+state.widthMm+' · Columns: '+state.columns+' · PNG dpi: '+state.dpi+'\n'+
      state.panels.map((p,i)=>'\n'+panelLabel(i)+' '+p.title+'\n'+caption(p)+'\nSettings: '+JSON.stringify(spec(p.o))+
        '\nWindow SHA-256: '+p.result.hash+'\n'+[...p.result.warnings,...printWarnings(p)].join('\n')).join('\n')+'\n';
  }
  function cliSettings(p) {
    const {o}=p;
    const settings={region:locus(o),deletion:targetText(o),title:p.title,phase:'hp',
      mapq:o.mapq,seed:o.seed,anchor:o.anchor,tolerance:o.tolerance,
      min_clip:o.minClip,min_ins:o.minIns,min_baseq:o.minBaseq,
      min_alt:o.minAlt,min_depth:o.minDepth,min_fraction:o.minFraction,
      exclude_duplicates:o.excludeDuplicates,exclude_qcfail:o.excludeQcfail,exclude_mapq255:o.excludeMapq255,
      clips:o.clips,insertions:o.insertions,mismatches:o.mismatches,all_reads:o.all};
    if (!o.all) Object.assign(settings,{per_hp:o.perHp,unphased:o.unphased});
    save('settings.json',JSON.stringify(settings,null,2)+'\n','application/json');
    if (state.files.cram) toast('In the CLI, use --config settings.json --cram reads.cram --fasta reference.fa with your local files.');
  }
  function project(report=false) {
    return {
      format:report?'readplate-web-report':'readplate-web-project',version,demo:state.demo,
      inputs:Object.keys(state.files).sort(),columns:state.columns,widthMm:state.widthMm,dpi:state.dpi,
      panels:state.panels.map(p=>{
        const item={title:p.title,settings:spec(p.o),hash:p.result.hash};
        if(report) Object.assign(item,{groups:groups(p).map(g=>({...g,classes:Object.fromEntries(g.classes)})),
          excluded:p.result.excluded,alerts:p.result.flags.length,omittedChecks:count(p.result.flags,f=>f.reason==='omitted'),
          caption:caption(p),warnings:[...p.result.warnings,...printWarnings(p)]});
        return item;
      })
    };
  }
  // The result hash alone cannot detect an edited filter that leaves the counts unchanged.
  async function projectHash(manifest) {
    const data=new TextEncoder().encode(JSON.stringify(manifest));
    const hash=new Uint8Array(await crypto.subtle.digest('SHA-256',data));
    return Array.from(hash,b=>b.toString(16).padStart(2,'0')).join('');
  }
  async function saveProject() {
    const manifest={...project(),schema:2};
    const integrity=await projectHash(manifest);
    save('project.json',JSON.stringify({...manifest,integrity},null,2)+'\n','application/json');
  }
  async function restore(file,files=null,refs=null) {
    check(file.size<=128*1024,'Project file too large.');
    let saved;
    try {saved=JSON.parse(await file.text());}
    catch {throw new Error('Cannot read Web project JSON. Check the original file.');}
    check(saved?.format==='readplate-web-project' && saved.version===version &&
      Array.isArray(saved.panels) && saved.panels.length>=1 && saved.panels.length<=8 &&
      [1,2].includes(saved.columns) && [85,90,120,180,210].includes(saved.widthMm) &&
      [300,600].includes(saved.dpi) && (saved.columns===1 || saved.widthMm>=120),
      'Use a project JSON saved by ReadPlate Web '+version+'.');
    const legacy=!Object.hasOwn(saved,'schema') && !Object.hasOwn(saved,'integrity');
    if (!legacy) {
      const {integrity,...manifest}=saved;
      check(saved.schema===2 && typeof integrity==='string' && integrity===await projectHash(manifest),
        'Project integrity check failed. The saved settings, layout or results changed. The current session is unchanged.');
    }
    if (!files) {
      check(Number.isInteger(saved.demo) && examples[saved.demo],'For a local project, select the JSON with its original files.');
      files=synthetic(saved.demo);
      refs=[{name:'syn1',length:6000}];
    } else check(saved.demo===null,'Use Reopen a synthetic project for this file.');
    check(JSON.stringify(Object.keys(files).sort())===JSON.stringify(saved.inputs),'Select the same input types as the original project.');
    if (legacy && !confirm('This older project has no settings checksum. Only the computed windows can be checked. Recalculate and review all settings?'))return;
    const panels=[];
    for (const item of saved.panels) {
      check(typeof item?.title==='string' && item.title.length<=72 && !/[\u0000-\u001f]/.test(item.title),'Invalid title.');
      check(typeof item.settings?.region==='string' && typeof item.settings.deletion==='string',
        'Missing project settings.');
      const options=validated(item.settings);
      const expected=spec(options);
      check(Object.keys(expected).length===Object.keys(item.settings).length &&
        Object.entries(expected).every(([k,v])=>v===item.settings[k]),'Incomplete or invalid project settings.');
      const p=await run(files,options,item.title);
      check(p.result.hash===item.hash,'Panel '+panelLabel(panels.length)+' changed. Check the original files and settings. The current session is unchanged.');
      panels.push(p);
    }
    state={...initial(),files,contigs:refs,panels,current:panels[0],demo:saved.demo,
      columns:saved.columns,widthMm:saved.widthMm,dpi:saved.dpi};
    by('modal').close();
    draw(2);
    toast(legacy?'Windows match. Check the unverified legacy settings.':'Replayed all panels. Settings and window fingerprints match.');
  }
  function save(name,content,type='text/plain;charset=utf-8') {
    const blob=content instanceof Blob?content:new Blob([content],{type});
    const url=URL.createObjectURL(blob);
    downloads.add(url);
    const a=document.createElement('a');
    a.href=url;
    a.download='ReadPlate-'+name;
    a.click();
    setTimeout(()=>{if(downloads.delete(url)) URL.revokeObjectURL(url);},20000);
  }
  async function saveOffline() {
    // Reconstruct from the original build only. Never serialize the working document.
    const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(code));
    const digest=btoa(String.fromCharCode(...new Uint8Array(hash)));
    const source=new TextDecoder().decode(bytes(build.shell))
      .replace('{{digest}}',digest).replace('{{fonts}}\n{{css}}',()=>css.slice(1,-1))
      .replace('{{scripts}}',()=>code);
    save('Web-'+version+'.html',source,'text/html;charset=utf-8');
  }
  function sampling(panels,plate) {
    const columns='reason kind hp ps start end after length side full eligible selected shown delta_pp'.split(' ');
    const lines=[(plate?'panel\t':'')+columns.join('\t')];
    for (const [i,p] of panels.entries()) for (const f of p.result.flags) {
      const row=columns.map(k=>String(f[k]??'').replace(/[\r\n\t]/g,' ').replace(/^[=+@-](?!\d)/,"'$&"));
      if(plate)row.unshift(panelLabel(i));
      lines.push(row.join('\t'));
    }
    save('sampling.tsv',lines.join('\n')+'\n','text/tab-separated-values');
  }
  function downloadDepth(p) {
    const rows=Array.from(p.result.depth,(n,i)=>[i+p.o.lo+1,n].join('\t'));
    save('depth.tsv','position_1based\tdepth\n'+rows.join('\n')+'\n','text/tab-separated-values');
  }
  async function png(svg,width,dpi) {
    const url=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml'}));
    try {
      const img=new Image();
      img.src=url;
      await img.decode();
      const canvas=document.createElement('canvas');
      const box=new DOMParser().parseFromString(svg,'image/svg+xml').documentElement.viewBox.baseVal;
      const w=Math.round(width*dpi/25.4),h=Math.round(w*box.height/box.width);
      check(w*h<=45000000 && h>0 && h<=16000,'Plate too large for PNG. Reduce DPI, width or panel count.');
      canvas.width=w; canvas.height=h;
      const context=canvas.getContext('2d');
      context.fillStyle='white'; context.fillRect(0,0,w,h);
      context.drawImage(img,0,0,w,h);
      const blob=await new Promise(resolve=>canvas.toBlob(resolve));
      check(blob,'Could not render the PNG. Use a smaller plate.');
      save('plate.png',await pngDensity(blob,dpi),'image/png');
    } finally {URL.revokeObjectURL(url);}
  }
  // Canvas exports normally advertise 96 dpi. Write the actual print density and CRC.
  async function pngDensity(blob,dpi) {
    const image=new Uint8Array(await blob.arrayBuffer());
    const parts=[image.subarray(0,33)];
    const chunk=new Uint8Array(21), v=new DataView(chunk.buffer);
    v.setUint32(0,9);
    chunk.set([112,72,89,115],4);
    v.setUint32(8,Math.round(dpi/0.0254)); v.setUint32(12,v.getUint32(8)); chunk[16]=1;
    let crc=0xffffffff;
    for(const n of chunk.subarray(4,17)){
      crc^=n;
      for(let j=0;j<8;j++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);
    }
    v.setUint32(17,crc^0xffffffff);
    parts.push(chunk);
    const src=new DataView(image.buffer);
    for(let i=33;i<image.length;){
      const end=i+src.getUint32(i)+12;
      if(src.getUint32(i+4)!==v.getUint32(4))parts.push(image.subarray(i,end));
      i=end;
    }
    return new Blob(parts,{type:'image/png'});
  }
  function depthProbe() {
    const n=+by('probe').value,p=state.current;
    by('depth').textContent=num(n)+' bp   ·   '+num(p.result.depth[n-p.o.lo-1])+'×';
  }
  function trackDepth(panel) {
    // Follow the actual printed depth axis, including its variable phase-label margin.
    const axis=document.querySelector('.instrument [data-layer="depth-axis"]');
    if (!axis) return;
    const frame=axis.closest('.graph'), output=by('pointer-depth');
    const clear=()=>{frame.classList.remove('tracking');output.textContent='';};
    frame.onpointerleave=clear;
    frame.onpointermove=e=>{
      const rect=axis.getBoundingClientRect();
      if (e.clientX<rect.left || e.clientX>=rect.right || !rect.width) return clear();
      const bin=Math.floor((e.clientX-rect.left)/rect.width*panel.result.depth.length);
      by('probe').value=panel.o.lo+bin+1;
      depthProbe();
      output.textContent=by('depth').textContent;
      frame.style.setProperty('--cursor',(e.clientX-frame.getBoundingClientRect().left+frame.scrollLeft)+'px');
      frame.classList.add('tracking');
    };
  }
  function draw(page=state.page) {
    state.page=page;
    const p=state.current;
    document.querySelector('nav').innerHTML=p?pages.map((name,i)=>action('page',name+(i===2 && state.panels.length?' ('+state.panels.length+')':''),
      page===i?'current':'',`data-id="${i}" ${page===i?'aria-current="page"':''}`)).join(''):'';
    by('source').textContent=!p?'No files open':(state.demo===null?'Local files':'Synthetic · '+examples[state.demo][0])+'   /   1-based inclusive';
    by('root').innerHTML=!p?`<section class="empty"><h1>ReadPlate Web</h1>
      <p>Open a BAM or CRAM with its index. Analysis runs in this browser.</p>
      <div class="buttons">${action('open','Open local files','primary')}${action('demo','Try an example','','data-id="0"')}</div></section>`:
      page===0?explore(p):page===1?evidence(p):studio(page===3);
    if (!p) return;
    if (page===0){
      depthProbe();
      trackDepth(p);
      by('filters').oninput=changed;
      by('filters').onsubmit=async e=>{
        e.preventDefault();
        try {
          const values=Object.fromEntries(['region','deletion',...Object.keys(controls)].map(k=>[k,by(k).value]));
          for(const k of Object.keys(switches)) values[k]=by(k).checked;
          const o=validated({...values,all:p.o.all});
          setCurrent(await run(state.files,o,locus(o)===locus(p.o)?p.title:''));
        } catch(e){error(e);}
      };
    }
    if(page===1)showRows();
    if(page>=2)updatePrintWarnings();
    if(by('title'))by('title').oninput=e=>{
      state.panels[state.edit].title=e.target.value;
      by('plate').innerHTML=chart(state.panels,opts());
      updatePrintWarnings();
      const item=state.panels[state.edit];
      document.querySelector('.item.selected').textContent=panelLabel(state.edit)+'   '+(item.title || locus(item.o));
    };
  }
  function changed() {
    const form=by('filters');
    if (!form) return false;
    const changed=[...form.querySelectorAll('input')].some(element=>
      element.type==='checkbox' ? element.checked!==element.defaultChecked :
        element.validity.badInput || element.value!==element.defaultValue);
    by('dirty').textContent=changed?'Unapplied settings. The figure still shows the previous analysis.':'';
    by('discard').hidden=!changed;
    return changed;
  }
  function preview(p,paper) {
    state.paper=paper;
    const graph=document.querySelector('.instrument .graph');
    graph.classList.toggle('paper',paper);
    graph.classList.remove('tracking');
    graph.innerHTML=chart([p],{widthMm:180,columns:1,dark:!paper});
    for(const b of document.querySelectorAll('.instrument .segment button')) {
      b.classList.toggle('active',b.dataset.do===(paper?'paper':'dark'));
    }
    by('pointer-depth').textContent='';
    trackDepth(p);
  }
  async function move(id) {
    const {o}=state.current;
    const size=o.hi-o.lo,limit=state.contigs.find(c=>c.name===o.contig).length;
    const w=Math.min(limit,100000,id==='zoom-in'?Math.ceil(size/2):id==='zoom-out'?size*2:size);
    const step=Math.ceil(w/3);
    const center=o.lo+size/2+(id==='next'?step:id==='back'?-step:0);
    const lo=Math.max(0,Math.min(limit-w,Math.floor(center-w/2)));
    if (lo===o.lo && w===size) return toast('Window limit reached.');
    const clear=o.target && (o.target[0]<lo || o.target[1]>lo+w);
    setCurrent(await run(state.files,{...o,lo,hi:lo+w,target:clear?null:o.target}));
    if (clear) toast('Target outside the new window. Target cleared.');
  }
  function add(current) {
    check(state.panels.length<8,'Eight panels per plate. Save this project or remove a panel first.');
    state.edit=state.panels.push({...current})-1;
  }
  async function command(id,value) {
    const i=+value, p=state.current, list=state.panels;
    if (['paper','dark'].includes(id)) return preview(p,id==='paper');
    if (id==='discard') return draw(0);
    if (!['privacy','offline','close','clear','cancel','target'].includes(id) && changed()) {
      by('apply').focus();
      toast('Analyze the window or discard edits before continuing.');
      return;
    }
    switch(id){
      case 'page': return draw(i);
      case 'close': return by('modal').close();
      case 'cancel': return stop?.();
      case 'open': case 'reset-files': return fileDialog();
      case 'remove-file': delete pending[value]; return listFiles();
      case 'header': return header();
      case 'demo':
        if (list.length && !confirm('Replace this plate with a synthetic dataset? Save a project first to keep it.'))return;
        return demo(i);
      case 'clear':
        if (list.length && !confirm('Discard this plate and clear the session?'))return;
        by('modal').close();
        forgetDownloads();
        state=initial(); pending={}; by('notice').textContent='';
        return draw(0);
      case 'privacy':
        return dialog('Processing on this device',`<p>${icon('lock')} This page reads only files you select. A local web worker decodes indexed BAM blocks or CRAM slices and computes the figures. No uploads, telemetry or persistent project storage.</p>
        <p>Open the downloaded app offline on an approved workstation. Closing the tab ends the session. Downloads remain on disk. Avoid shared or synchronized folders, extensions and remote assistants when handling sensitive data.</p>
        <p>Confirm the assembly and use matching indexes. HP labels come from the alignment file only. The installed CLI accepts BAM and CRAM for WhatsHap, split reads and batch jobs.</p>
        <details><summary>CRAM decoder and third-party notices</summary><pre>${esc(new TextDecoder().decode(bytes(build.notices)))}</pre></details>
        <p>ReadPlate Web ${version} · GPL-3.0-or-later · Research use</p>${action('offline','Save offline app','primary')}`);
      case 'offline':return saveOffline();
      case 'all':return setCurrent(await run(state.files,{...p.o,all:!p.o.all},p.title));
      case 'zoom-in':case 'zoom-out':case 'back':case 'next':return move(id);
      case 'explore':return draw(0);
      case 'evidence':case 'reset-search':resetFilters();return draw(1);
      case 'prev-rows':state.offset-=50;return showRows();
      case 'next-rows':state.offset+=50;return showRows();
      case 'alerts':return alertDialog();
      case 'alert':
        by('modal').close();
        resetFilters();state.alert=p.result.flags[i];return draw(1);
      case 'add':add(p);return draw(2);
      case 'studio':return draw(2);
      case 'select':state.edit=i;return draw(2);
      case 'revisit':return setCurrent({...list[state.edit]});
      case 'up':case 'down':{
        const dest=state.edit+(id==='up'?-1:1);
        list.splice(dest,0,list.splice(state.edit,1)[0]);
        state.edit=dest;return draw(2);
      }
      case 'remove':list.splice(state.edit,1);state.edit=Math.max(0,state.edit-1);return draw(2);
      case 'export-current':
        if (!list.length) add(p);
        else if (!list.some(x=>x.result===p.result)){
          if (!confirm('Add the current window to the plate before exporting all panels?'))return;
          add(p);
        }
        return draw(3);
      case 'export':return draw(3);
      case 'config':return cliSettings(p);
      case 'target':
        by('deletion').value=value;by('deletion').focus();
        changed();return;
      case 'depth':return downloadDepth(p);
      case 'sampling':return sampling([p],false);
      case 'plate-sampling':return sampling(list,true);
      case 'project':return saveProject();
      case 'report':return save('report.json',JSON.stringify(project(true),null,2)+'\n','application/json');
      case 'methods':return save('methods.txt',methods());
      case 'pdf':return save('plate.pdf',RPPlot.pdf(list.map(geometry),opts()),'application/pdf');
      case 'svg':return save('plate.svg',RPPlot.svg(list.map(geometry),opts()),'image/svg+xml');
      case 'png':return png(RPPlot.svg(list.map(geometry),opts()),state.widthMm,state.dpi);
    }
  }
  document.addEventListener('click',e=>{
    const button=e.target.closest('button[data-do]');
    if (button && !button.disabled) command(button.dataset.do,button.dataset.id).catch(error);
  });
  document.addEventListener('input',e=>{
    if (e.target.id==='probe')depthProbe();
    if (e.target.id==='query'){
      state.filter=e.target.value.trim();state.offset=0;showRows();
    }
  });
  document.addEventListener('change',e=>{
    const {id,value,files}=e.target;
    if (id==='picker') {addFiles(files);e.target.value='';}
    if (id==='example-project' && files.length) restore(files[0]).catch(error);
    if (['subset','group'].includes(id)){state[id]=value;state.offset=0;showRows();}
    if (['widthMm','columns','dpi'].includes(id)){
      state[id]=+value;
      if (state.columns===2 && state.widthMm<120) {
        if(id==='columns')state.widthMm=180;
        else state.columns=1;
        toast('Two columns require at least 120 mm. Layout adjusted.');
      }
      draw();
    }
  });
  by('modal').addEventListener('close',()=>{
    if (by('modal').open) return;
    pending={};
    by('modal').replaceChildren();
  });
  by('progress').addEventListener('cancel',()=>stop?.());
  // Do not restore file handles or the evidence table from a history snapshot.
  window.addEventListener('pagehide',()=>{
    stop?.();
    forgetDownloads();
    state=initial(); pending={};
    by('modal').close();
    by('modal').replaceChildren();
    by('notice').textContent='';
    by('progress-text').textContent='';
    draw(0);
  });
  for(const name of ['dragover','drop'])document.addEventListener(name,e=>e.preventDefault());
  by('version').textContent='Web '+version;
  draw(0);
  demo(0).catch(error);
})();
