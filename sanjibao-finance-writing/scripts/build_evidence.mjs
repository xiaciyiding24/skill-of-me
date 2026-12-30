#!/usr/bin/env node
// Rebuild evidence/style_baselines.json and evidence/article_index.csv from corpus.json.
// Usage: node scripts/build_evidence.mjs <corpus.json> [output-dir]
// corpus.json is the working research input (not redistributed: article full texts).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const [corpusArg, outArg] = process.argv.slice(2);
if (!corpusArg) { console.error("usage: node scripts/build_evidence.mjs <corpus.json> [output-dir]"); process.exit(2); }
const here = path.dirname(fileURLToPath(import.meta.url));
const outDir = path.resolve(outArg || path.join(here, "..", "evidence"));
const a = JSON.parse(fs.readFileSync(path.resolve(corpusArg), "utf8"));
const q = (arr, p) => { arr = [...arr].sort((x, y) => x - y); if (!arr.length) return 0; const i = (arr.length - 1) * p, lo = Math.floor(i), hi = Math.ceil(i); return arr[lo] + (arr[hi] - arr[lo]) * (i - lo); };
const round = x => Math.round(x * 10) / 10;
const cjkCount = s => (s.match(/[\u3400-\u9fff]/g) || []).length;
function rec(r) { const b = String(r.bodyClean || ""); const cjk = cjkCount(b); const paras = b.split(/\n+/).map(s => s.trim()).filter(s => s.length >= 25 && /[。！？]/.test(s)); const sents = b.split(/[。！？!?]+/).map(s => s.replace(/\s+/g, "")).filter(s => s.length >= 8); const lines = b.split(/\n+/).map(s => s.trim()).filter(Boolean); const subs = lines.slice(1).filter(s => s.length >= 4 && s.length <= 32 && !/[。；，：:；]$/.test(s) && !/^(?:图片|图源|数据来源|资料来源|注[:：]|制图|记者|本报记者|见习记者|摄)/.test(s) && !/^[0-9%+\-—.,，、 ]+$/.test(s)); return { cjk, paras, sents, subs }; }
const markers = ["记者","数据显示","公告","表示","认为","介绍","透露","受访","业内人士","专家","截至","但","不过","然而","同时","此外","一方面","另一方面","展望","预计","有望","未来","风险","不确定性","挑战","机会"];
function sum(arr) {
  const n = arr.length, recs = arr.map(rec), c = recs.map(x => x.cjk);
  const sents = recs.flatMap(x => x.sents.map(s => s.length));
  const total = c.reduce((s, x) => s + x, 0);
  return { n, median: round(q(c, .5)), p25: round(q(c, .25)), p75: round(q(c, .75)), min: Math.min(...c), max: Math.max(...c), mean: round(total / n), paraMedian: round(q(recs.map(x => x.paras.length), .5)), paraCharsMedian: round(q(recs.map(x => x.cjk / Math.max(1, x.paras.length)), .5)), sentLenMedian: round(q(sents, .5)), sentLenMean: round(sents.reduce((s, x) => s + x, 0) / sents.length), sentOver60Rate: round(100 * sents.filter(x => x > 60).length / sents.length), digitRate: round(100 * arr.reduce((s, x) => s + (x.bodyClean.match(/[0-9]/g) || []).length, 0) / total), pct: arr.filter(x => /%|％/.test(x.bodyClean)).length, quote: arr.filter(x => x.bodyClean.includes("“")).length, questionTitle: arr.filter(x => /[？?]/.test(x.title)).length, exclaimTitle: arr.filter(x => /[！!]/.test(x.title)).length, colonTitle: arr.filter(x => /[：:]/.test(x.title)).length, quotedTitle: arr.filter(x => /[“”]/.test(x.title)).length, numberTitle: arr.filter(x => /\d/.test(x.title)).length, titleLen: round(arr.reduce((s, x) => s + x.title.length, 0) / n), byline: arr.filter(x => /记者/.test((x.body || "").slice(0, 250))).length, subhead: recs.filter(x => x.subs.length > 0).length, subheadMedian: round(q(recs.map(x => x.subs.length), .5)), markers: Object.fromEntries(markers.map(w => [w, round(1000 * arr.reduce((s, x) => s + x.bodyClean.split(w).length - 1, 0) / total)])) };
}
const all = sum(a), by = {}, bycat = {};
for (const o of ["中国证券报", "上海证券报", "中国基金报"]) { const arr = a.filter(x => x.outlet === o); by[o] = sum(arr); bycat[o] = {}; for (const c of [...new Set(arr.map(x => x._cat))]) bycat[o][c] = sum(arr.filter(x => x._cat === c)); }
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, "style_baselines.json"), JSON.stringify({ all, by, bycat }, null, 2), "utf8");
const esc = v => '"' + String(v ?? "").replace(/"/g, '""').replace(/\r?\n/g, " ") + '"';
const cols = ["id","outlet","date","type","selection","signal","title","url","cjk_chars","paragraphs","avg_para_chars","subhead_signal","subhead_count","sentences","median_sentence_chars","sent_over_60_rate","digits","digits_per_100_cjk","title_question_mark","title_exclamation_mark","title_has_number","title_len"];
const rows = a.map(r => { const x = rec(r); const ds = x.sents.map(s => s.length); const digits = (r.bodyClean.match(/[0-9]/g) || []).length; return { id: r.id, outlet: r.outlet, date: r.date, type: r._cat, selection: r.selection, signal: r.signal, title: r.title, url: r.url, cjk_chars: x.cjk, paragraphs: x.paras.length, avg_para_chars: round(x.cjk / Math.max(1, x.paras.length)), subhead_signal: x.subs.length > 0 ? 1 : 0, subhead_count: x.subs.length, sentences: x.sents.length, median_sentence_chars: round(q(ds, .5)), sent_over_60_rate: ds.length ? round(100 * ds.filter(v => v > 60).length / ds.length) : 0, digits, digits_per_100_cjk: x.cjk ? round(100 * digits / x.cjk) : 0, title_question_mark: /[？?]/.test(r.title) ? 1 : 0, title_exclamation_mark: /[！!]/.test(r.title) ? 1 : 0, title_has_number: /\d/.test(r.title) ? 1 : 0, title_len: r.title.length }; });
const csv = "\uFEFF" + cols.join(",") + "\n" + rows.map(r => cols.map(c => esc(r[c])).join(",")).join("\n") + "\n";
fs.writeFileSync(path.join(outDir, "article_index.csv"), csv, "utf8");
console.log("wrote", rows.length, "rows; outlets:", Object.entries(by).map(([k,v]) => k + "=" + v.n).join(", "));
