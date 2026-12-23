// Copies the installed monaco-editor AMD build (min/vs) into public/monaco/vs so the editor is
// served from this origin (no CDN; CSP stays `script-src 'self'`). The output is git-ignored and
// regenerated from the lockfile-pinned package; a stamp file makes repeat runs a no-op.
//
// It also re-checks the reachability assumption behind the documented DOMPurify advisory (see
// docs/engineering/web-dependencies.md): the build must not enable SAFE_FOR_TEMPLATES. If a
// Monaco upgrade changes that, the copy fails and the advisory must be re-assessed.
import { cpSync, existsSync, readdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const linked = join(web, "node_modules", "monaco-editor");
if (!existsSync(linked)) throw new Error("monaco-editor is not installed; run pnpm install");
const pkgDir = realpathSync(linked);
const pkg = JSON.parse(readFileSync(join(pkgDir, "package.json"), "utf8"));
const wanted = JSON.parse(readFileSync(join(web, "package.json"), "utf8")).dependencies["monaco-editor"];
if (pkg.version !== wanted) throw new Error(`monaco-editor ${pkg.version} installed but package.json pins ${wanted}`);

const src = join(pkgDir, "min", "vs");
const out = join(web, "public", "monaco");
const dest = join(out, "vs");
const stamp = join(out, "VERSION");
const tag = `monaco-editor@${pkg.version}`;

const chunks = readdirSync(src).filter((f) => /^editor-.*\.js$/.test(f));
for (const f of chunks) {
  const text = readFileSync(join(src, f), "utf8");
  if (/SAFE_FOR_TEMPLATES\s*:\s*(!0|true)/.test(text)) {
    throw new Error(`${tag} enables DOMPurify SAFE_FOR_TEMPLATES in ${f}; re-assess the advisory before upgrading`);
  }
}

if (existsSync(stamp) && readFileSync(stamp, "utf8").trim() === tag && existsSync(join(dest, "loader.js"))) {
  console.log(`monaco: ${tag} already in public/monaco`);
} else {
  rmSync(out, { recursive: true, force: true });
  cpSync(src, dest, { recursive: true });
  writeFileSync(stamp, `${tag}\n`);
  console.log(`monaco: copied ${tag} to public/monaco/vs`);
}
