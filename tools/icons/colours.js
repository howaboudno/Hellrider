/* Hellrider's themes as the plain colours of the deck's keys -> tools/icons/colours.json
     node tools/icons/colours.js            (needs Playwright; tests/test_preview.py checks the file) */
const fs = require("fs"), path = require("path"), root = path.join(__dirname, "..", "..");
let pw; try { pw = require("playwright"); } catch { pw = require("/opt/node22/lib/node_modules/playwright"); }
const HUES = ["azure", "teal", "indigo", "violet", "magenta", "crimson", "ember", "amber", "moss", "steel"];
(async () => {
  const b = await pw.chromium.launch(), p = await b.newPage();
  await p.setContent(`<style>${["themes.css", "style.css"].map(f => fs.readFileSync(path.join(root, "static", f), "utf8")).join("\n")}</style>`);
  const out = await p.evaluate(COLOURS, HUES);
  fs.writeFileSync(path.join(__dirname, "colours.json"), JSON.stringify(out, null, 1) + "\n"); await b.close();
})();
function COLOURS(hues) {
  const c = document.createElement("canvas").getContext("2d", { willReadFrequently: true }), box = document.body.appendChild(document.createElement("i"));
  const get = v => { box.style.color = v; c.clearRect(0, 0, 1, 1); c.fillStyle = getComputedStyle(box).color; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3); };
  const out = {};
  for (const t of ["styx", "engine", "ichor", "adamantine", "elturel", "midnight", "avernus", "graphite"]) {
    document.documentElement.dataset.theme = t; box.removeAttribute("data-color");
    out[t] = { back: get("var(--p-surf)"), edge: get("var(--p-line)"), text: get("var(--p-text)"), hues: {} };
    for (const h of hues) { box.dataset.color = h; out[t].hues[h] = { on: get("var(--live)"), ink: get("var(--on-live)") }; }
  }
  return out;
}
