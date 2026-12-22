"""Draws the token-cost-vs-genuine-fix scatter graph (PNG and interactive HTML).

Structured with dedicated renderer classes so rendering can later move cleanly
into infra/ without changing token_cost.py.

Usage:
    python token_chart.py
    python token_chart.py --output-dir others-run --compare results
    python token_chart.py --output-dir others-run --format html
"""
from __future__ import annotations

import argparse
import html
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.ticker import FuncFormatter, NullFormatter  # noqa: E402

from analyze import load_scored_records, resolve_output_dir  # noqa: E402
from token_cost import TokenCostAnalyzer, TokenCostReport  # noqa: E402

COND_STYLE: dict[str, dict[str, str]] = {
    "A_bare": {"short": "A", "label": "A bare (linter message)", "color": "#2f6fdb", "marker": "o", "shape": "circle"},
    "B_behavioral": {"short": "B", "label": "B behavioral", "color": "#d9601a", "marker": "^", "shape": "triangle"},
    "C_control": {"short": "C", "label": "C control", "color": "#0f8f78", "marker": "s", "shape": "rect"},
    "D_bare_plus_line": {"short": "D", "label": "D bare + line", "color": "#7b4bc4", "marker": "D", "shape": "rectRot"},
}
ISO_CANDIDATES = (500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000)


def _style_for(cond: str) -> dict[str, str]:
    return COND_STYLE.get(
        cond,
        {"short": cond[:1].upper(), "label": cond, "color": "#6c757d", "marker": "o", "shape": "circle"},
    )


def _x_bounds(report: TokenCostReport) -> tuple[float, float]:
    xs = [
        cell.mean_tokens_per_run
        for row in report.rows
        for cell in row.cells.values()
        if cell.mean_tokens_per_run > 0
    ]
    if not xs:
        return 100.0, 10000.0
    lo = min(xs) * 0.8
    hi = max(xs) * 1.25
    if lo == hi:
        return lo * 0.5, hi * 2.0
    return lo, hi


def _iso_levels(x_min: float, x_max: float) -> list[int]:
    return [t for t in ISO_CANDIDATES if x_min * 0.05 <= t <= x_max * 20.0 and (x_max / t) * 100 >= 5]


def _fmt_iso_label(level: int) -> str:
    if level >= 1000:
        return f"{level // 1000}k per fix"
    return f"{level} per fix"


def _fmt_token_tick(value: float, _pos=None) -> str:
    if value <= 0:
        return ""
    if value >= 1000:
        k = value / 1000.0
        if abs(k - round(k)) < 1e-6:
            return f"{int(round(k))}k"
        return f"{k:g}k"
    return f"{int(round(value))}"


class MatplotlibTokenChartRenderer:
    """Renders a static log-scale PNG scatter plot with iso-cost curves."""

    def render(self, report: TokenCostReport, out_path: Path) -> None:
        x_min, x_max = _x_bounds(report)
        n_model_rows = math.ceil(len(report.rows) / 3) if report.rows else 0
        fig_h = 6.2 + (0.24 * n_model_rows + 0.35 if n_model_rows else 0.0)
        fig, ax = plt.subplots(figsize=(10, fig_h))
        ax.set_xscale("log")
        ax.set_xlim(x_min, x_max)
        ax.set_ylim(0, 100)
        ax.xaxis.set_major_formatter(FuncFormatter(_fmt_token_tick))
        minor_fmt = FuncFormatter(_fmt_token_tick) if x_max / x_min < 10 else NullFormatter()
        ax.xaxis.set_minor_formatter(minor_fmt)

        self._draw_iso_curves(ax, x_min, x_max)
        self._draw_points(ax, report)

        ax.set_xlabel("Tokens per run (input + cache reads + output, log scale)")
        ax.set_ylabel("Genuine-fix rate (%)")
        ax.set_title("Genuine-fix rate vs. tokens per run", pad=28)
        ax.grid(True, which="major", color="#e9ecf0", linewidth=0.8)
        handles = self._legend_handles(report)
        top_legend = ax.legend(
            handles=handles,
            loc="lower center",
            bbox_to_anchor=(0.5, 1.01),
            ncol=min(len(handles), 5),
            frameon=False,
            fontsize="small",
        )
        ax.add_artist(top_legend)
        self._add_model_legend(ax, report)

        fig.tight_layout()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out_path, dpi=150, bbox_inches="tight")
        plt.close(fig)

    def _add_model_legend(self, ax, report: TokenCostReport) -> None:
        if not report.rows:
            return
        model_handles = [
            Line2D(
                [],
                [],
                linestyle="none",
                label=f"{row.index}: {row.model}"
                + (" (input uncertain)" if row.input_uncertain else ""),
            )
            for row in report.rows
        ]
        ax.legend(
            handles=model_handles,
            loc="upper center",
            bbox_to_anchor=(0.5, -0.15),
            ncol=min(3, len(report.rows)),
            frameon=False,
            handlelength=0,
            handletextpad=0,
            fontsize=8,
            columnspacing=1.8,
            title="Models",
            title_fontsize=8.5,
        )

    def _draw_iso_curves(self, ax, x_min: float, x_max: float) -> None:
        steps = 60
        log_min, log_max = math.log10(x_min), math.log10(x_max)
        xs = [10 ** (log_min + (log_max - log_min) * i / (steps - 1)) for i in range(steps)]
        for level in _iso_levels(x_min, x_max):
            pts = [(x, x / level * 100.0) for x in xs if x / level * 100.0 <= 100.0]
            if len(pts) < 2:
                continue
            ax.plot(
                [p[0] for p in pts],
                [p[1] for p in pts],
                linestyle="--",
                color="#b9c0c9",
                linewidth=1.0,
                zorder=1,
            )
            lx, ly = pts[-1]
            ax.text(
                lx,
                min(ly, 97.0),
                _fmt_iso_label(level),
                fontsize=7.5,
                color="#7a8492",
                ha="right",
                va="bottom",
            )

    def _draw_points(self, ax, report: TokenCostReport) -> None:
        for row in report.rows:
            for cond in report.conditions:
                cell = row.cells.get(cond)
                if cell is None or cell.mean_tokens_per_run <= 0:
                    continue
                style = _style_for(cond)
                face = "white" if row.input_uncertain else style["color"]
                ax.scatter(
                    cell.mean_tokens_per_run,
                    cell.genuine_rate * 100.0,
                    s=64,
                    marker=style["marker"],
                    facecolor=face,
                    edgecolor=style["color"],
                    linewidths=1.6 if row.input_uncertain else 1.0,
                    zorder=3,
                )
                ax.annotate(
                    f"{style['short']}{row.index}",
                    (cell.mean_tokens_per_run, cell.genuine_rate * 100.0),
                    xytext=(5, 4),
                    textcoords="offset points",
                    fontsize=7.5,
                    color="#4b5664",
                )

    def _legend_handles(self, report: TokenCostReport) -> list[Line2D]:
        handles = []
        for cond in report.conditions:
            style = _style_for(cond)
            handles.append(
                Line2D(
                    [0],
                    [0],
                    marker=style["marker"],
                    color="none",
                    markerfacecolor=style["color"],
                    markeredgecolor=style["color"],
                    markersize=7,
                    label=style["label"],
                )
            )
        if any(r.input_uncertain for r in report.rows):
            handles.append(
                Line2D(
                    [0],
                    [0],
                    marker="o",
                    color="none",
                    markerfacecolor="white",
                    markeredgecolor="#7a8492",
                    markeredgewidth=1.6,
                    markersize=7,
                    label="Hollow: input uncertain",
                )
            )
        handles.append(
            Line2D(
                [0],
                [0],
                linestyle="--",
                color="#b9c0c9",
                linewidth=1.2,
                label="Dashed: equal tokens per fix",
            )
        )
        return handles


def _serialize_report_payload(report: TokenCostReport) -> dict:
    x_min, x_max = _x_bounds(report)
    conds = [
        {"key": c, **_style_for(c)}
        for c in report.conditions
    ]
    rows = []
    flagged = []
    for row in report.rows:
        if row.input_uncertain:
            flagged.append(row.index)
        cells = {}
        for cond in report.conditions:
            cell = row.cells.get(cond)
            if cell is None:
                continue
            cells[cond] = {
                "n": cell.n,
                "tok": round(cell.mean_tokens_per_run),
                "out": round(cell.mean_output_tokens),
                "rate": round(cell.genuine_rate * 100.0, 1),
                "tok_fix": round(cell.tokens_per_genuine_fix) if cell.tokens_per_genuine_fix is not None else None,
            }
        rows.append({"id": row.index, "model": row.model, "cells": cells})
    return {
        "conditions": conds,
        "rows": rows,
        "flagged": flagged,
        "x_min": round(x_min),
        "x_max": round(x_max),
        "iso_levels": _iso_levels(x_min, x_max),
    }


_HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Serif:wght@500&display=swap" rel="stylesheet">
<style>
:root{{--bg:#f6f7f9;--paper:#fff;--ink:#18212c;--ink-2:#4b5664;--ink-3:#7a8492;--rule:#dfe3e8;--grid:#e9ecf0;--hl:#fff4d6;color-scheme:light}}
@media (prefers-color-scheme:dark){{:root{{--bg:#12161c;--paper:#191e25;--ink:#e8ecf1;--ink-2:#aab3bf;--ink-3:#808a97;--rule:#2b323c;--grid:#252b34;--hl:#3a3220;color-scheme:dark}}}}
*,*::before,*::after{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:"IBM Plex Sans",system-ui,sans-serif;font-size:16px;line-height:1.55}}
main{{max-width:980px;margin:0 auto;padding:2.5rem 1.25rem 3.5rem}}
h1{{font-family:"IBM Plex Serif",Georgia,serif;font-weight:500;margin:0 0 .4rem}}
.sub{{color:var(--ink-3);margin:0 0 1.4rem;font-size:.92rem}}
.figure{{background:var(--paper);border:1px solid var(--rule);border-radius:10px;padding:1rem 1rem .7rem;margin:0 0 1.5rem}}
.legend{{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem 1rem;font-size:.86rem;color:var(--ink-2);margin:0 0 .6rem}}
.legend button{{font:inherit;color:inherit;background:none;border:1px solid var(--rule);border-radius:6px;padding:.2rem .55rem;cursor:pointer;display:inline-flex;align-items:center;gap:.4rem}}
.legend button:focus-visible{{outline:2px solid #2f6fdb;outline-offset:2px}}
.legend button[aria-pressed="false"]{{opacity:.4}}
.legend-key{{display:inline-flex;align-items:center;gap:.4rem;color:var(--ink-3);font-size:.83rem}}
.swatch{{width:12px;height:12px;flex:0 0 auto;display:block}}
.chartbox{{position:relative;width:100%;height:480px}}
.model-legend{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.25rem 1rem;margin:.7rem 0 .25rem;padding-top:.65rem;border-top:1px solid var(--grid);font-size:.82rem;color:var(--ink-2)}}
.model-item{{padding:.12rem .35rem;border-radius:4px;cursor:default;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.model-item strong{{display:inline-block;min-width:1.45em;color:var(--ink)}}
.model-item:hover,.model-item.on{{background:var(--hl)}}
@media (max-width:640px){{.model-legend{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
.hint{{font-size:.82rem;color:var(--ink-3);margin:.45rem 0 0}}
.tablewrap{{overflow-x:auto;border:1px solid var(--rule);border-radius:10px;background:var(--paper)}}
table{{border-collapse:collapse;width:100%;font-size:.88rem;font-variant-numeric:tabular-nums}}
th,td{{padding:.45rem .6rem;text-align:right;white-space:nowrap;border-bottom:1px solid var(--grid)}}
th{{color:var(--ink-2);font-weight:500}}
td.l,th.l{{text-align:left}}
th.grp{{text-align:center;border-bottom:1px solid var(--rule)}}
.sep{{border-left:1px solid var(--rule)}}
td.best{{font-weight:600}}
tbody tr:hover,tbody tr.on{{background:var(--hl)}}
.note{{color:var(--ink-3);font-size:.78rem;margin-left:.35rem}}
</style>
</head>
<body>
<main>
<h1>{title}</h1>
<p class="sub">Tokens per run = input + cache reads + output (output already includes thoughts). Hollow markers indicate runs flagged for possibly understated input.</p>
<div class="figure">
  <div class="legend" id="legend" role="group" aria-label="Show or hide conditions"></div>
  <div class="chartbox"><canvas id="chart"></canvas></div>
  <div class="model-legend" id="model-legend" aria-label="Models"></div>
  <p class="hint">Click a condition to toggle · Hover a row or model to highlight</p>
</div>
<div class="tablewrap"><table id="tbl"><thead></thead><tbody></tbody></table></div>
</main>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<script>
const DATA={payload_json};
const FLAG=new Set(DATA.flagged);
const nf=new Intl.NumberFormat('en-US');
const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const thead=document.querySelector('#tbl thead');
const tbody=document.querySelector('#tbl tbody');
const r1=document.createElement('tr');
r1.innerHTML='<th class="l" colspan="2"></th>'+['Genuine-fix rate','Tokens per run','Tokens per genuine fix'].map(t=>'<th class="grp sep" colspan="'+DATA.conditions.length+'">'+t+'</th>').join('');
const r2=document.createElement('tr');
r2.innerHTML='<th class="l">#</th><th class="l">Model</th>'+[0,1,2].map(()=>DATA.conditions.map((c,i)=>'<th class="'+(i?'':'sep')+'" style="color:'+c.color+'">'+c.short+'</th>').join('')).join('');
thead.append(r1,r2);
DATA.rows.forEach(row=>{{
  const tr=document.createElement('tr');tr.dataset.id=row.id;
  const fixes=DATA.conditions.map(c=>row.cells[c.key]?.tok_fix).filter(v=>v!=null);
  const best=fixes.length?Math.min(...fixes):null;
  const idTd=document.createElement('td');idTd.className='l';idTd.textContent=row.id;tr.appendChild(idTd);
  const mTd=document.createElement('td');mTd.className='l';mTd.textContent=row.model;
  if(FLAG.has(row.id)){{const s=document.createElement('span');s.className='note';s.textContent='input uncertain';mTd.appendChild(s)}}
  tr.appendChild(mTd);
  const addGroup=(fn)=>DATA.conditions.forEach((c,i)=>{{
    const cell=row.cells[c.key];const td=document.createElement('td');
    td.className=(i?'':'sep')+(fn.isBest&&cell&&cell.tok_fix===best?' best':'');
    td.textContent=cell?fn(cell):'-';tr.appendChild(td)
  }});
  const fRate=c=>c.rate.toFixed(1)+' %';
  const fTok=c=>nf.format(c.tok);
  const fFix=c=>c.tok_fix!=null?nf.format(c.tok_fix):'-';fFix.isBest=true;
  addGroup(fRate);addGroup(fTok);addGroup(fFix);
  tbody.appendChild(tr);
}});
let active=null;
const iso=DATA.iso_levels.map(t=>{{const d=[];for(let x=DATA.x_min;x<=DATA.x_max*1.01;x*=1.04){{const y=x/t*100;if(y<=100)d.push({{x,y}})}}return{{type:'line',data:d,iso:t,borderWidth:1,borderDash:[4,4],pointRadius:0,tension:0}}}});
const condDs=DATA.conditions.map(c=>({{cond:c,pointStyle:c.shape,hoverRadius:9,data:DATA.rows.filter(r=>r.cells[c.key]&&r.cells[c.key].tok>0).map(r=>({{x:r.cells[c.key].tok,y:r.cells[c.key].rate,row:r,c}}))}}));
const labels={{id:'labels',afterDatasetsDraw(ch){{const{{ctx,chartArea:a}}=ch;ctx.save();
  ch.data.datasets.forEach((ds,i)=>{{
    if(ds.iso){{if(!ds.data.length)return;const l=ds.data[ds.data.length-1];
      ctx.font='11px "IBM Plex Sans",sans-serif';ctx.fillStyle=css('--ink-3');ctx.textAlign='right';
      ctx.fillText((ds.iso>=1000?(ds.iso/1000)+'k':ds.iso)+' per fix',Math.min(ch.scales.x.getPixelForValue(l.x),a.right)-3,Math.max(ch.scales.y.getPixelForValue(l.y),a.top+12)-5);return}}
    if(!ch.isDatasetVisible(i))return;
    ch.getDatasetMeta(i).data.forEach((el,j)=>{{const p=ds.data[j];
      ctx.font=(p.row.id===active?'600 11.5px':'500 10px')+' "IBM Plex Sans",sans-serif';
      ctx.fillStyle=(active&&p.row.id!==active)?css('--ink-3')+'55':css('--ink-2');
      ctx.textAlign='left';ctx.fillText(p.c.short+p.row.id,el.x+7,el.y-5)}})
  }});ctx.restore()}}}};
const fmtTick=v=>{{
  if(v>=1000){{const k=v/1000;if(Number.isInteger(k)||[1.5,2.5,7.5].includes(k))return nf.format(k)+'k';return ''}}
  const s=String(Math.round(v));if(/^[1235]0*$/.test(s)||v===250||v===750)return s;return ''
}};
const chart=new Chart(document.getElementById('chart'),{{type:'scatter',data:{{datasets:[...iso,...condDs]}},plugins:[labels],options:{{
  responsive:true,maintainAspectRatio:false,animation:false,layout:{{padding:{{top:12,right:28}}}},
  plugins:{{legend:{{display:false}},tooltip:{{filter:i=>!i.dataset.iso,callbacks:{{
    title:it=>{{const p=it[0].raw;return p.c.short+p.row.id+'  '+p.row.model}},
    label:it=>{{const v=it.raw.row.cells[it.raw.c.key];return['Genuine '+v.rate.toFixed(1)+' %','Tokens/run '+nf.format(v.tok)+' (output '+nf.format(v.out)+')','Tokens/fix '+(v.tok_fix!=null?nf.format(v.tok_fix):'-')]}}
  }}}}}},
  scales:{{x:{{type:'logarithmic',min:DATA.x_min,max:DATA.x_max,title:{{display:true,text:'Tokens per run (log scale)'}},ticks:{{callback:fmtTick}}}},y:{{min:0,max:100,title:{{display:true,text:'Genuine-fix rate (%)'}}}}}}
}}}});
function styleDs(){{chart.data.datasets.forEach(ds=>{{
  if(ds.iso){{ds.borderColor=css('--ink-3')+'66';return}}
  const col=ds.cond.color;
  ds.backgroundColor=ds.data.map(p=>FLAG.has(p.row.id)?css('--paper'):(active&&p.row.id!==active?col+'40':col));
  ds.borderColor=ds.data.map(p=>active&&p.row.id!==active?col+'40':col);
  ds.borderWidth=ds.data.map(p=>FLAG.has(p.row.id)?2:1);
  ds.radius=ds.data.map(p=>p.row.id===active?9:6)
}});chart.update()}}
function shapeSvg(shape,color){{
  let inner='';
  if(shape==='triangle')inner='<polygon points="6,1.2 11,10.5 1,10.5" fill="'+color+'"/>';
  else if(shape==='rect')inner='<rect x="1.5" y="1.5" width="9" height="9" fill="'+color+'"/>';
  else if(shape==='rectRot')inner='<polygon points="6,1 11,6 6,11 1,6" fill="'+color+'"/>';
  else inner='<circle cx="6" cy="6" r="4.5" fill="'+color+'"/>';
  return '<svg class="swatch" viewBox="0 0 12 12" aria-hidden="true">'+inner+'</svg>';
}}
const leg=document.getElementById('legend');
DATA.conditions.forEach((c,idx)=>{{
  const btn=document.createElement('button');btn.type='button';btn.setAttribute('aria-pressed','true');
  btn.innerHTML=shapeSvg(c.shape,c.color)+c.label;
  btn.addEventListener('click',()=>{{const on=btn.getAttribute('aria-pressed')!=='true';btn.setAttribute('aria-pressed',on);chart.setDatasetVisibility(iso.length+idx,on);chart.update()}});
  leg.appendChild(btn);
}});
if(DATA.flagged.length){{
  const h=document.createElement('span');h.className='legend-key';
  h.innerHTML='<svg class="swatch" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="4.3" fill="none" stroke="var(--ink-3)" stroke-width="1.8"/></svg>Hollow: input uncertain';
  leg.appendChild(h);
}}
const dKey=document.createElement('span');dKey.className='legend-key';
dKey.innerHTML='<svg class="swatch" style="width:18px" viewBox="0 0 18 12" aria-hidden="true"><line x1="0" y1="6" x2="18" y2="6" stroke="var(--ink-3)" stroke-width="1.5" stroke-dasharray="4 3"/></svg>Dashed: equal tokens per fix';
leg.appendChild(dKey);
const mLeg=document.getElementById('model-legend');
DATA.rows.forEach(row=>{{
  const item=document.createElement('div');item.className='model-item';item.dataset.id=row.id;
  const num=document.createElement('strong');num.textContent=row.id;item.appendChild(num);
  item.appendChild(document.createTextNode(row.model));
  if(FLAG.has(row.id)){{const s=document.createElement('span');s.className='note';s.textContent='input uncertain';item.appendChild(s)}}
  mLeg.appendChild(item);
}});
function setActive(id){{
  active=id;
  tbody.querySelectorAll('tr').forEach(r=>r.classList.toggle('on',id!=null&&+r.dataset.id===id));
  mLeg.querySelectorAll('.model-item').forEach(el=>el.classList.toggle('on',id!=null&&+el.dataset.id===id));
  styleDs();
}}
tbody.addEventListener('mouseover',e=>{{const tr=e.target.closest('tr');if(tr)setActive(+tr.dataset.id)}});
tbody.addEventListener('mouseleave',()=>setActive(null));
mLeg.addEventListener('mouseover',e=>{{const el=e.target.closest('.model-item');if(el)setActive(+el.dataset.id)}});
mLeg.addEventListener('mouseleave',()=>setActive(null));
styleDs();
</script>
</body>
</html>
"""


class HtmlTokenReportRenderer:
    """Renders an interactive HTML scatter plot and linked summary table."""

    def render(
        self,
        report: TokenCostReport,
        out_path: Path,
        title: str = "Token cost of a fix — prompt-vs-metric-eval",
    ) -> None:
        payload_json = json.dumps(_serialize_report_payload(report))
        content = _HTML_TEMPLATE.format(title=html.escape(title), payload_json=payload_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default="results")
    ap.add_argument(
        "--compare",
        nargs="+",
        default=[],
        help="Additional result directories (e.g. results) to include alongside --output-dir.",
    )
    ap.add_argument("--format", choices=["both", "png", "html"], default="both")
    args = ap.parse_args()

    out_dir = resolve_output_dir(args.output_dir)
    input_dirs = [resolve_output_dir(d) for d in args.compare] + [out_dir]
    records = load_scored_records(input_dirs)
    report = TokenCostAnalyzer().analyze(records)

    if args.format in ("both", "png"):
        png_path = out_dir / "token_chart.png"
        MatplotlibTokenChartRenderer().render(report, png_path)
        print(f"Wrote {png_path}")
    if args.format in ("both", "html"):
        html_path = out_dir / "token_report.html"
        HtmlTokenReportRenderer().render(report, html_path)
        print(f"Wrote {html_path}")


if __name__ == "__main__":
    main()
