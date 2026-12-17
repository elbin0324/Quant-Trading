"""Combine finished reports into a single private, fully offline research review."""

import json
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("artifacts")
RUNS = ["forecast", "forecast/activity", "participation", "pilot"]
PAGE = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MNQ Research · Prototype review</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#142138;font:15px/1.5 system-ui,-apple-system,sans-serif;font-variant-numeric:tabular-nums}
header{background:#142138;color:white}nav{display:flex;gap:8px;align-items:center;height:60px;max-width:1230px;margin:auto;padding:0 20px;overflow:auto}
nav strong{font-size:16px;white-space:nowrap;margin-right:auto;padding-right:22px;letter-spacing:-.02em}
nav strong:before{content:'◩';color:#91b2ff;margin-right:9px}button,select{cursor:pointer;font:inherit}
nav button{border:0;border-radius:6px;background:transparent;color:#c4cfe3;white-space:nowrap;font-weight:600;padding:7px 12px;font-size:13px}nav button[aria-pressed=true],nav button:hover{background:#354763;color:white}
iframe{display:block;width:100%;border:0;height:calc(100dvh - 60px)}[hidden]{display:none!important}
main{max-width:1160px;margin:auto;padding:44px 22px}
h1,h2,p{margin:0}h1{font-size:clamp(29px,3.5vw,44px);letter-spacing:-.045em;line-height:1.2;margin:10px 0 12px}
.tag{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#2757cf;font-weight:bold}
.intro{color:#51617b;max-width:820px;font-size:16px}
section{border:1px solid #dde4ef;background:white;border-radius:14px;margin-top:24px;box-shadow:0 2px 3px #1232a003}
h2{font-size:20px;letter-spacing:-.03em}section p{color:#53647b;font-size:14px}
.study{display:grid;width:100%;grid-template-columns:1.4fr 1.35fr .6fr .8fr 24px;text-align:left;align-items:center;gap:14px;padding:16px 24px;background:white;border:0;border-top:1px solid #e7ebf2;color:#12223e}
.study:last-child{border-radius:0 0 14px 14px}.study span:nth-child(n+3){text-align:right}
button.study:hover{background:#f5f8ff}.study b{display:block}.study small{font-size:13px;color:#51617b}
.study span:last-child{color:#2457d9;font-size:20px}.heading{color:#50617b;background:#f8fafd;font-size:12px;padding-top:9px;padding-bottom:9px;font-weight:600}
.negative{color:#b93249;font-weight:650}.good{color:#00775e}.pad{padding:21px 24px}
.split{display:grid;grid-template-columns:1.12fr 1fr;gap:22px}
.split p{margin:8px 0 12px}.line{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-top:12px;font-size:14px}
.line.total{padding-top:13px;border-top:1px solid #dde4ef;font-size:16px;font-weight:650}
input{width:100%;margin:12px 0 0;accent-color:#2457d9}label{font-weight:600}
.link{font-size:13px;background:none;border:0;color:#2156d7;font-weight:600;padding:0}footer{margin-top:26px;color:#5b6c84;font-size:13px}
@media(max-width:780px){.split{display:block}main{padding:28px 15px}.study{grid-template-columns:1fr auto 12px;padding:15px;gap:5px;font-size:14px}.study span:nth-child(2){grid-row:2;grid-column:1}.study span:nth-child(3){grid-row:2;grid-column:2;font-size:12px;color:#52657e}.study span:nth-child(3):after{content:' trades'}.heading{display:none}nav strong{display:none}nav{padding:0 8px}.pad{padding:18px 16px}.study small{font-size:12px}nav button{padding:8px;font-size:12px}}
</style>
<header><nav aria-label="Studies"><strong>MNQ Research</strong><button>Review</button><button>Seconds forecast</button><button>Higher activity</button><button>Volume</button><button>Reversal</button></nav></header>
<main>
<div class="tag">Prototype 01 &nbsp; / &nbsp; Simulated results in USD</div>
<h1>Trading costs outweighed the signal.</h1>
<p class="intro">No tested rule qualified for deployment. The three-year forecast stayed flat. Asking it to trade more often produced about six cents per trade before estimated costs of $3.22. The quote-based bot still needs a separate test on actual MNQ bids and asks.</p>
<section id="studies">
<div class="pad"><h2>Historical tests</h2><p>Open a study to inspect its assumptions, charts and trades. The studies overlap and their returns cannot be added.</p></div>
<div class="study heading"><span>Study</span><span>Market data</span><span>Trades</span><span>Net P&amp;L</span><span></span></div>
</section>
<div class="split">
<section class="pad">
<h2>What did frequency cost?</h2>
<p>Keep all 2,303 entries and exits fixed. Change only the simulated spread and slippage. Each tick is worth $0.50 for one MNQ contract.</p>
<div class="line"><label for="ticks">Friction per fill</label><b id="cost"></b></div>
<input id="ticks" type="range" value="2" min="0" max="5" step="0.5">
<div class="line"><span>Price moves before costs</span><b class="good" id="gross"></b></div>
<div class="line"><span>Commission and fees</span><b id="fees"></b></div>
<div class="line"><span>Spread and slippage</span><b id="slip"></b></div>
<div class="line total"><span>Net result</span><b class="negative" aria-live="polite" id="net"></b></div>
</section>
<section class="pad">
<h2>How strong is the evidence?</h2>
<p>The forecast used 2021–22 to learn and 2023–25 to test. The archive covered 725 of 744 full test sessions. It recorded NQ prices about every three seconds. It could not show what a trader would have paid for MNQ.</p>
<p>On the higher-activity trades, the 95% interval for average profit before costs was <b>−$1.03 to +$1.16 per trade</b>. We resampled groups of five sessions to keep nearby trades together.</p>
<p>The model's prediction error was slightly higher than always forecasting zero change. The decision to stay flat also held when we excluded days with long runs of unchanged prices.</p>
<button class="link" onclick="openStudy(1)">Inspect the forecast and calibration →</button>
</section>
</div>
<footer>Research only · One micro contract per simulation · No brokerage orders · Quotes and fills may differ materially in real markets.</footer>
</main>
<iframe title="Interactive study" hidden></iframe>
<script>
const reports=__REPORTS__;
const snapshots=__STATS__;
const menu=[...document.querySelectorAll('nav button')],frame=document.querySelector('iframe');
function openStudy(i){
 menu.forEach((b,k)=>b.setAttribute('aria-pressed',i===k));
 document.querySelector('main').hidden=i>0; frame.hidden=i===0;
 frame.srcdoc=i?reports[i-1]:'';
 window.scrollTo(0,0);
 menu[i].scrollIntoView({block:'nearest',inline:'nearest'});
}
menu.forEach((b,i)=>b.onclick=()=>openStudy(i));
const money=c=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(c/100);
const labels=['NQ · ~3 second snapshots','NQ · ~3 second snapshots','MNQ · 1 minute bars','MNQ · 1 minute bars'];
snapshots.forEach((s,i)=>{
 const button=document.createElement('button');
 button.className='study';
 button.innerHTML='<span><b></b><small></small></span><span><small></small></span><span></span><span></span><span>→</span>';
 const cells=button.children;
 cells[0].firstChild.textContent=s.title;
 cells[0].lastChild.textContent=i===1?'Diagnostic only': i===0?'No qualifying signal':'Rejected';
 cells[1].firstChild.textContent=labels[i];
 cells[2].textContent=s.summary.trades.toLocaleString('en-US');
 cells[3].textContent=money(s.summary.net);
 if(s.summary.net<0) cells[3].className='negative';
 button.onclick=()=>openStudy(i+1);
 document.querySelector('#studies').append(button);
});
const ledger=snapshots[1].diagnostic_costs;
const input=document.querySelector('#ticks');
input.oninput=()=>{
 const drag=Number(input.value)*100*ledger.trades;
 document.querySelector('#cost').textContent=input.value+' ticks';
 document.querySelector('#gross').textContent=money(ledger.before_costs_cents);
 document.querySelector('#fees').textContent=money(-ledger.fees_cents);
 document.querySelector('#slip').textContent=money(-drag);
 document.querySelector('#net').textContent=money(ledger.before_costs_cents-ledger.fees_cents-drag);
};
input.oninput();openStudy(0);
</script>
</html>"""


def inline(data):
    return json.dumps(data, ensure_ascii=True).replace("<", r"\u003c")


reports = [(ROOT / key / "report.html").read_text(encoding="utf-8") for key in RUNS]
snapshots = [json.loads((ROOT / key / "results.json").read_text()) for key in RUNS]
assert [s["summary"]["net"] for s in snapshots] == [0, -727116, -921848, -132698], (
    "This review contains analysis specific to the published prototype. Update the narrative first."
)
page = PAGE.replace("__REPORTS__", inline(reports)).replace("__STATS__", inline(snapshots))
(ROOT / "review.html").write_text(page, encoding="utf-8")
