# Let an AI assistant make the figure

If you work with an AI assistant that can run commands on your computer, it can use ReadPlate for you. Its instructions are in [AGENTS.md](../AGENTS.md). Many coding assistants open that file by themselves when they work in the ReadPlate folder.

## What to send

[Install ReadPlate](installation.md) first. Open your assistant in the ReadPlate folder, then adapt this message.

~~~text
Read AGENTS.md in the ReadPlate folder and follow it.

BAM: D:/sample.bam
Region: chr9:1000001-1010000, GRCh38
Task: draw the deletion of about 5 kb and count the reads that carry it on each haplotype.
Save the figure in D:/figure-1
Privacy: this sample is [public / not a patient / approved for this assistant].
~~~

For a CRAM, supply its path and the original local reference FASTA. The assistant can use `--inspect --cram FILE` for the header and must add `--fasta REFERENCE` for every regional query.

Approximate coordinates are fine. The assistant can look for the deletion with `--inspect`. If you have them, add the reference FASTA, a BED file with the exons and the width of the figure.

## Before you share patient data

ReadPlate works on your computer and sends nothing. Your assistant may work differently. **Most assistants send what they read to the company that runs the model.** That includes the region, the read counts, the file names and any figure they open. Ask your institution before using one with patient data, or choose a model that runs on your own computer.

ReadPlate leaves sample names, read names and sequences out of the answers it gives to the assistant. Coordinates and counts can still identify a rare variant. An assistant with access to your files could also open the BAM itself. The guide tells it not to, but only the permissions of your computer can prevent it.

## What to check yourself

An assistant can write a wrong sentence next to a correct figure. Take a few minutes for these points.

1. **The files.** Run `--verify` on the figure folder. The status must be `matched`. See [what this check covers](validation.md#verify-a-saved-export).
2. **The numbers.** Compare the text with `report.json` or `methods.txt`. The totals are the eligible alignments, not the rows drawn.
3. **The options.** `settings.json` lists every filter. Ask why if the mapping quality, the seed or the tolerance differs from the default.
4. **The words.** The figure shows reads. It does not prove a genotype, an allele frequency or a parental origin.
5. **The warnings.** Ask the assistant to list all of them.

## What the assistant uses

| Command | Result |
|---|---|
| `--agent-guide` | Prints the same instructions as AGENTS.md |
| `--inspect --bam FILE` | Contigs, genome assembly and index |
| `--inspect --bam FILE --region REGION` | Reads per haplotype, observed deletions and other structural events, with the options that draw them |
| `--brief` | Compact JSON for one figure. Check `summary.sampling` for omissions and the next action. All files are still saved. |
| `--all-reads` | Render every eligible row within the [display limits](cli.md#show-every-eligible-row). Keep the original filters and use a new output directory. |
| `--json` | A structured answer with a [short summary](cli.md#read-the-json-answer), a draft caption and the full report |

These commands work without an assistant too. See the [command-line guide](cli.md#look-before-drawing).
