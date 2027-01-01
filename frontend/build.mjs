import { build } from "esbuild";
import { copyFileSync as copy, mkdirSync(to, { recursive: true });
for (const ext of ["css", "js"]) {
  copy("node_modules/maplibre-gl/dist/maplibre-gl." + ext, to + "maplibre." + ext);
}
for (const name of ["maps"]) {
  await build({
    entryPoints: ["frontend/" + name + ".js"],
    outfile: to + name + ".js",
    format: "iife",
    target: "es2021",
    bundle: true,
    minify: true,
    legalComments: "eof",
    logLevel: "info",
  });
}
const licenses = [];
for (const pkg of Object.keys(JSON.parse(readFileSync("package.json")).dependencies)) {
  for (const name of ["LICENSE", "LICENSE.txt", "LICENSE.md", "LICENSE-MIT"]) {
    try {
      licenses.push(pkg + "\n" + readFileSync("node_modules/" + pkg + "/" + name, "utf8"));
      break;
    } catch {}
  }
}
writeFileSync(to + "LICENSES.txt", licenses.join("\n\n"));
