// Build the CRAM-only part of the disposable worker. No URL or filesystem backend.
"use strict";
const path = require("node:path");
const fs = require("node:fs");
const modules = path.resolve(__dirname, "../.runtime/browser-checks/node_modules");
const esbuild = require(path.join(modules, "esbuild"));
const root = path.join(modules, "@gmod/cram/esm");
const local = {
    name: "local-cram",
    setup(build) {
        build.onResolve({ filter: /^@gmod\/cram$/ }, () => ({ path: path.join(root, "cramFile/file.js") }));
        build.onResolve({ filter: /\/(io|sliceWorkerPool)\.js$/ }, ({ path: p }) => ({
            path: path.basename(p),
            namespace: "local",
        }));
        build.onLoad({ filter: /.*/, namespace: "local" }, () => ({
            contents: `
      export function open(url, path, handle) {
        if (url || path || !handle) throw new Error("Local file required");
        return handle;
      }
      export const getSharedSliceWorkerPool = () => undefined;
    `,
        }));
        // The column decoder collapses a floating-point 1.0 and an integer 1.
        // Preserve the type distinction before it discards the third tag byte.
        build.onLoad({ filter: /[/\\]slice[/\\]decodeContext\.js$/ }, ({ path: p }) => {
            const source = fs.readFileSync(p, "utf8");
            const key = "tagColumn.keyIdFor(tagId.slice(0, 2))";
            if (source.split(key).length !== 2)
                throw new Error("Check CRAM tag handling before upgrading.");
            return {
                contents: source.replace(
                    key,
                    'tagColumn.keyIdFor(tagId==="HPf" || tagId==="PSf" ? tagId : tagId.slice(0, 2))',
                ),
            };
        });
    },
};
esbuild
    .build({
        entryPoints: [path.join(__dirname, "cram.js")],
        platform: "browser",
        format: "iife",
        target: "es2022",
        bundle: true,
        minify: true,
        write: false,
        plugins: [local],
        metafile: true,
    })
    .then(({ outputFiles, metafile }) => {
        const code = outputFiles[0].text;
        if (
            /\b(?:fetch|eval|importScripts|XMLHttpRequest)\s*\(|new (?:Worker|Function)\s*\(/.test(code) ||
            Object.keys(metafile.inputs).some((p) => p.includes("generic-filehandle2"))
        ) {
            throw new Error("Unexpected dynamic code or external access in the CRAM build.");
        }
        process.stdout.write(code);
    })
    .catch((err) => {
        console.error(err);
        process.exitCode = 1;
    });
