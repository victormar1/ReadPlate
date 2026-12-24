// Runs in a disposable dedicated worker. No URL, remote file or filesystem path inputs.
(() => {
  'use strict';
  function check(condition, message) {
    if (!condition) throw new Error(message);
  }
  async function textFile(file, limit) {
    check(file.size <= limit, 'Annotation or index too large. Use a smaller local file or Local Studio.');
    const data = /\.gz$/i.test(file.name)
      ? await RPBam.gunzip(file,limit) : await file.arrayBuffer();
    return new TextDecoder('utf-8', {fatal:true}).decode(data);
  }
  async function referenceWindow(files, name, length, lo, hi) {
    const {fasta,fai} = files;
    if (!fasta && !fai) return null;
    check(fasta && fai, 'Select an uncompressed FASTA and its matching .fai.');
    const entries = (await textFile(fai, 8*1024*1024)).split(/\r?\n/).filter(s=>s.split('\t',1)[0]===name);
    check(entries.length===1, 'Expected exactly one matching contig in the FASTA index.');
    const fields = entries[0].split('\t').slice(1,5);
    check(fields.length===4 && fields.every(s=>/^\d+$/.test(s)), 'Invalid numeric fields in the FASTA index.');
    const [n,offset,bases,width] = fields.map(Number);
    check(n===length && [n,offset,bases,width].every(Number.isSafeInteger) && offset>0 && bases>0 &&
      bases<=n && (n===bases || width>bases) && width>=bases && width<=bases+2,
      'FASTA index or contig length differs from the alignment file.');
    const byte = p => offset + Math.floor(p/bases)*width + p%bases;
    check(byte(n-1)<fasta.size, 'The FASTA is shorter than its index.');
    // Length alone misses single-byte shifts and indexes from a differently wrapped FASTA.
    // Bound every probe, including for a chromosome stored on one very long line.
    const head=await fasta.slice(Math.max(0,offset-65536),offset).text();
    const header=/(?:^|\n)>([^\s]+)[^\r\n]*\r?\n$/.exec(head);
    check(header && header[1]===name, 'FAI offset does not match the FASTA contig header. Check the index.');
    if (n>bases) {
      const newline=await fasta.slice(offset+bases,offset+width).text();
      check(newline===(width-bases===2?'\r\n':'\n'), 'FASTA line width differs from the FAI. Check the index.');
    }
    const tail=await fasta.slice(byte(n-1)+1,byte(n-1)+5).text();
    check(!tail || /^\r?\n(?:>|$)/.test(tail), 'FASTA contig end differs from the FAI. Check the index.');
    const seq = (await fasta.slice(byte(lo),byte(hi-1)+1).text()).replace(/[\n\r]/g,'').toUpperCase();
    check(seq.length===hi-lo && /^[ACGTRYSWKMBDHVN]+$/.test(seq), 'Invalid FASTA bases or stale .fai.');
    return seq;
  }
  async function annotations(file, isBed, name, length, lo, hi, reference, warnings) {
    if (!file) return [];
    const marks = [];
    let header = isBed, found = false;
    const source = await textFile(file,16*1024*1024);
    const lines = /[^\r\n]+/g;
    for (const [line] of source.matchAll(lines)) {
      if (!isBed && line.startsWith('#CHROM\t')) {
        check(!header && line.split('\t',8).join('\t')==='#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO',
          'Invalid VCF #CHROM header.');
        header=true;
      }
      if (line.startsWith('#') || (isBed && /^(track|browser)\s/.test(line))) continue;
      check(header,'Missing VCF #CHROM header.');
      const fields = line.split('\t',8);
      if (fields[0]!==name) continue;
      found = true;
      check(/^\d+$/.test(fields[1]) && (!isBed || /^\d+$/.test(fields[2])),
        'Use decimal integer coordinates in BED and VCF tracks.');
      const start = Number(fields[1]) - (isBed ? 0 : 1);
      const end = isBed ? Number(fields[2]) : start+1;
      check(fields.length>=(isBed?3:8) && Number.isSafeInteger(start) && start>=0 &&
        Number.isSafeInteger(end) && end>start && end<=length, 'Check annotation coordinates and assembly.');
      if (end<=lo || start>=hi) continue;
      check(marks.length<200,'More than 200 annotations in this window. Narrow it or remove the track.');
      if (isBed) marks.push([start,end,(fields[3] || '').slice(0,40)]);
      else {
        const ref=fields[3].toUpperCase(), alt=fields[4];
        check(/^[ACGTN]+$/.test(ref) && alt.length && !/\s/.test(alt) && start+ref.length<=length,
          'Check VCF REF and ALT alleles and the reference assembly.');
        if (alt==='.') continue;
        if (reference) {
          const overlap = Math.min(ref.length, hi-start);
          check(reference.slice(start-lo,start-lo+overlap)===ref.slice(0,overlap),
            'VCF REF disagrees with the FASTA. Check the assembly and files.');
        }
        marks.push([start,ref.length+alt.length<20 ? ref+'>'+alt : 'VCF']);
      }
    }
    check(header,'Missing VCF #CHROM header.');
    if (!found) warnings.push((isBed?'BED':'VCF')+' has no records for this contig. Check the assembly.');
    return marks;
  }
  async function job({files,settings:o}) {
    const isCram=!!files.cram;
    const type=isCram?'CRAM':'BAM';
    const index=isCram?files.crai:files.index;
    check(index && (isCram ? !files.bam && !files.index : files.bam && !files.crai),
      'Choose one BAM + BAI/CSI or CRAM + CRAI and its FASTA + FAI.');
    const source=isCram ? await RPCram.open(files,referenceWindow)
      : await RPBam.open(files.bam,index,{reads:20000});
    if (!o) return {contigs:source.contigs};
    const {contig,lo,hi,target}=o;
    const length=source.contigs.find(c=>c.name===contig)?.length;
    check(length && Number.isInteger(lo) && Number.isInteger(hi) &&
      hi>lo && lo>=0 && hi<=length && hi-lo<=100000,'Use an interval of 1–100,000 bp inside an alignment contig.');
    check(!target || (target[0]>=lo && target[1]<=hi && target[0]<target[1]),'Deletion outside this window.');
    const warnings=[];
    const reference=await referenceWindow(files,contig,length,lo,hi).catch(err=>{
      if (err instanceof DOMException || /Cannot read this local file/.test(err.message)) {
        throw new Error('Cannot read FASTA or FAI. Reopen both from a local drive or try another browser.');
      }
      throw err;
    });
    const features=await annotations(files.bed,true,contig,length,lo,hi,reference,warnings);
    const sites=await annotations(files.vcf,false,contig,length,lo,hi,reference,warnings);
    if (index.lastModified<(files.cram || files.bam).lastModified) warnings.push('Index timestamp predates '+type+'. Confirm it was built for these exact alignments before interpreting results.');
    if (files.fai && files.fai.lastModified<files.fasta.lastModified) warnings.push('FAI timestamp predates FASTA. Verify the reference index.');
    const eligible = r=>r.cigar && !(r.flag & 0x904) && r.mapq>=o.mapq &&
      !(o.excludeDuplicates && (r.flag & 1024)) && !(o.excludeQcfail && (r.flag & 512)) &&
      !(o.excludeMapq255 && r.mapq===255);
    const reads=await source.fetch(contig,lo,hi,eligible);
    if (isCram) warnings.push(...source.warnings);
    check(reads.length>0,'No overlapping alignments. Check the region, assembly and '+type+' index.');
    check(reads.length<=20000,'More than 20,000 overlapping records. Narrow the window or use the CLI.');
    // Never return raw phase identifiers. Derive P1, P2, ... in eligible file order.
    const phaseLabels=new Map();
    let cigarBytes=0;
    for (const r of reads) {
      if (!eligible(r)) continue;
      cigarBytes+=r.cigar.length;
      check(cigarBytes<=4000000,'CIGAR data exceed the browser limit. Use a smaller window or the CLI.');
      if ((r.hp!==1 && r.hp!==2) || r.ps===null) continue;
      if (!phaseLabels.has(r.ps)) phaseLabels.set(r.ps,phaseLabels.size+1);
      r.ps=phaseLabels.get(r.ps);
    }
    const result=await RPAnalyze(reads,{...o,reference});
    check(result.rows.length,'No eligible alignments. Check the interval and filters.');
    check(result.rows.some(r=>r.display),'No rows to display. Check the unassigned limit.');
    if (o.all) check(result.rows.every(r=>r.display),'Too many rows for full display. Use inspection instead.');
    if (sites.length) warnings.push('VCF sites are annotations only. They do not assign phase.');
    if (result.excluded.supplementary) warnings.push('Supplementary alignments excluded. Use --split-reads in the CLI with the same alignment file.');
    if (!result.rows.some(r=>r.hp)) warnings.push('No usable HP tags in this window. All rows are unassigned.');
    const blocks = new Set(result.rows.filter(r=>r.hp).map(r=>r.ps));
    if (blocks.size>1) warnings.push('HP labels are local to each phase set. Do not compare them across blocks.');
    result.warnings=[...new Set([...warnings,...result.warnings])];
    // This verifies the reproduced window, not the identity of the complete file.
    const fingerprint = new TextEncoder().encode(JSON.stringify([result.rows,Array.from(result.depth),
      result.flags,result.excluded,features,sites,reference]));
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', fingerprint));
    const hash=Array.from(digest,x=>x.toString(16).padStart(2,'0')).join('');
    return {...result,features,sites,hash};
  }
  // Minimal read-only File interface for file:// workers with opaque origins.
  function localFile(role,{size,lastModified,gzip}) {
    function read(start,end) {
      return new Promise((resolve,reject)=>{
        const {port1,port2}=new MessageChannel();
        port1.onmessage=({data})=>{
          port1.close();
          if (data===null) reject(new Error('Cannot read this local file. Select it again.'));
          else resolve(data);
        };
        self.postMessage({role,start,end},[port2]);
      });
    }
    return {
      size,lastModified,name:gzip?'track.gz':'track',
      arrayBuffer:()=>read(0,size),
      slice(start,end) {
        const arrayBuffer=()=>read(Math.min(start,size),Math.min(end,size));
        return {arrayBuffer,text:async()=>new TextDecoder().decode(await arrayBuffer())};
      },
      stream() {
        let start=0;
        return new ReadableStream({async pull(controller){
          if (start===size) return controller.close();
          const end=Math.min(start+256*1024,size);
          controller.enqueue(new Uint8Array(await read(start,end)));
          start=end;
        }});
      }
    };
  }
  self.onmessage = async e => {
    try {
      const {ranges,settings}=e.data;
      const files=ranges?Object.fromEntries(Object.entries(ranges).map(([k,v])=>[k,localFile(k,v)])):e.data.files;
      self.postMessage({result:await job({files,settings})});
    }
    catch (err) { self.postMessage({error:err.message || 'Check input files and try again.'}); }
  };
})();
