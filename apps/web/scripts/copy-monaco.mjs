// Copies the installed monaco-editor AMD build (min/vs) into public/monaco/vs so the editor is
// served from this origin (no CDN; CSP stays `script-src 'self'`). The output is git-ignored and
// regenerated from the lockfile-pinned package; a stamp file makes repeat runs a no-op.
//
// Monaco embeds its icon font (codicon) as a data: URL. The CSP has no font-src, so default-src
// 'self' blocks data: fonts. Instead of loosening the CSP, the copy writes each embedded font to
// a same-origin file under /monaco/vs/fonts/ and points the reference there. Bytes are unchanged.
//
// It also re-checks the reachability assumption behind the documented DOMPurify advisory (see
// docs/engineering/web-dependencies.md): the build must not enable SAFE_FOR_TEMPLATES. If a
// Monaco upgrade changes that, the copy fails and the advisory must be re-assessed.
import { createHash } from "node:crypto";
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, realpathSync, rmSync, statSync, writeFileSync } from "node:fs";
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
const tag = `monaco-editor@${pkg.version}+fonts1`;
const FONT_RE = /data:font\/ttf;base64,([A-Za-z0-9+/=]+)/g;

function walk(dir) {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

function externalizeFonts(root) {
  const fontsDir = join(root, "fonts");
  let rewritten = 0;
  for (const file of walk(root).filter((f) => /\.(css|js)$/.test(f))) {
    const text = readFileSync(file, "utf8");
    if (!text.includes("data:font/ttf;base64,")) continue;
    const next = text.replace(FONT_RE, (_m, b64) => {
      const bytes = Buffer.from(b64, "base64");
      const name = `${createHash("sha256").update(bytes).digest("hex").slice(0, 16)}.ttf`;
      mkdirSync(fontsDir, { recursive: true });
      writeFileSync(join(fontsDir, name), bytes);
      rewritten += 1;
      return `/monaco/vs/fonts/${name}`;
    });
    writeFileSync(file, next);
  }
  const left = walk(root).filter((f) => /\.(css|js)$/.test(f) && readFileSync(f, "utf8").includes("data:font/"));
  if (left.length) throw new Error(`embedded fonts remain in ${left.join(", ")}`);
  return rewritten;
}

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
  const fonts = externalizeFonts(dest);
  writeFileSync(stamp, `${tag}\n`);
  console.log(`monaco: copied ${tag} to public/monaco/vs (${fonts} embedded font reference(s) moved to /monaco/vs/fonts)`);
}
