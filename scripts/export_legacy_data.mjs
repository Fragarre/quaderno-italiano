import fs from "node:fs";
import vm from "node:vm";

const html = fs.readFileSync(new URL("../index.html", import.meta.url), "utf8");
const script = html.split("<script>")[1].split("</script>")[0];
const boundary = script.indexOf("let notes=");
if (boundary < 0) throw new Error("No se encontró la biblioteca original.");
const context = {};
vm.runInNewContext(`${script.slice(0, boundary)};globalThis.data={grammar,verbs,vocab,expressions};`, context);
process.stdout.write(JSON.stringify(context.data));
