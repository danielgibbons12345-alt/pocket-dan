// Builds SOP-Builder.html: one self-contained file (libraries inlined) that can be copied to any
// computer and opened by double-clicking, with no install and no internet needed.
// Run: node sop/build-portable.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
const dir = dirname(fileURLToPath(import.meta.url));
let html = readFileSync(join(dir, "index.html"), "utf8");
const libs = { pdf:"pdf.min.js", pdfworker:"pdf.worker.min.js", mammoth:"mammoth.browser.min.js" };
const blocks = Object.entries(libs).map(([k, f]) => `<script type="text/plain" id="lib-${k}">${readFileSync(join(dir, "lib", f), "utf8").replace(/<\/script/gi, "<\\/script").replace(/<!--/g, "<\\!--")}</script>`).join("\n");
html = html.replace('<link rel="manifest" href="manifest.webmanifest">\n', "").replace("</body>", () => blocks + "\n</body>");
writeFileSync(join(dir, "SOP-Builder.html"), html);
console.log("Wrote sop/SOP-Builder.html", (html.length / 1048576).toFixed(2) + " MB");
