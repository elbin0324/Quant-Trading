"""Turn the standalone, local dashboard into a four-page static review.

Requires Playwright plus an installed Chromium. No network or private data.
"""

import argparse
import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

STYLE = """
@page{size:960px 1358px;margin:0}
html,body{margin:0;width:960px;background:white;font-family:Arial,sans-serif}
body{-webkit-print-color-adjust:exact;print-color-adjust:exact}
.sheet{width:960px;height:1357px;position:relative;break-after:page;padding:34px 42px;overflow:hidden}
.sheet:last-child{break-after:auto}
.sheet>section{margin:16px 0}.sheet .panel{padding:16px;border-radius:11px}
.sheet h1{font-size:34px;line-height:1.17;margin:18px 0 7px}
.sheet .grid{grid-template-columns:1.7fr 1fr}.sheet p{font-size:15px}
.sheet .kpis{grid-template-columns:repeat(4,minmax(0,1fr));margin:17px 0}.sheet .kpis .panel{padding:12px}.sheet .twocol{grid-template-columns:1fr 1fr}.sheet .panel{overflow:visible}.sheet .scroll{overflow:visible}.sheet .n{font-size:24px}
.sheet .read{margin-top:-4px}.sheet .chart{min-height:156px}
.sheet table{font-size:13px;margin:8px 0}.sheet td,.sheet th{padding:7px 8px}
.sheet .note p{font-size:14px}.sheet .foot{position:absolute;bottom:26px;left:42px;right:42px;border-top:1px solid #b5c8c6;padding:12px 0 0}
.sheet .foot,.eyebrow{font-size:12px;letter-spacing:1.2px;text-transform:uppercase;font-weight:bold;color:#305556}
.sheet .eyebrow{border-top:5px solid #0b5960;padding-top:13px}
.sheet .detail p{line-height:1.55}.sheet .detail h2{margin-bottom:6px}
.sheet .detail{margin:18px 0}.sheet .small{font-size:13px}.sheet .bars{padding:3px 0}
.sheet .row{gap:5px}.sheet .kpis .small{font-size:12px}
.sheet .meta{display:flex;justify-content:space-between}
.sheet #ticket{padding:15px}.sheet #ticket .chart svg{height:177px}
"""
LAYOUT = """() => {
 const h=(i,tag,title,sub,inner)=>'<div class="sheet"><div class="eyebrow meta"><span>SPY &nbsp; / &nbsp; RESEARCH 29 &nbsp; / &nbsp; '+tag+'</span><span>18 DEC 2026</span></div><div class="wrap"><h1>'+title+'</h1><p>'+sub+'</p>'+inner+'</div><div class="foot meta"><span>Offline simulation · USD · New York time · No live orders</span><span>0'+i+' / 04</span></div></div>';
 const get=s=>document.querySelector(s).outerHTML;
 const block=(title,text)=>'<div class="detail"><h2>'+title+'</h2><p>'+text+'</p></div>';
 const alert=x=>'<div class="note pad"><p>'+x+'</p></div>';
 const view=(win,id)=>{$('window').value=win;$('strategy').value=id;$('cost').value='normal';tab='performance';show();return get('#kpis')+get('#performance .grid')+get('#annual')};
 let main=view('recent','primary');
 let a=h(1,'Decision','Both models failed the later test','SPY shares · $30,000 per account · January 2025 through December 18, 2026',
 alert('<b>Keep the system in simulation.</b> The primary signal lost $1,313 at standard costs and $2,327 with slower, more expensive fills. The extra failed-break trades deepened the loss.')+main+
 block('The shortfall started with the forecast','The primary account earned just $322 before costs. Commissions, regulatory estimates and slippage consumed $1,636. The model forecast +0.068 times the initial price risk per trade over 90 minutes. Those entries realized −0.020 before costs using the same stop and a 90-minute or 15:59 deadline. The funded positions could stay open longer.')+
 block('How often it traded','Across 489 full sessions, the primary account had 173 idle days, 306 with one to three trades and 10 with more. Its median hold was 70 minutes. The failed-break challenger made 577 trades and lost $1,898. Neither model has a trade quota.')+
 block('Why execution is uncertain','The test uses one-minute SPY bars. Continuous quotes were unavailable. Alternate bars disagreed on 7 of 156 covered stop hits. Rebuilding on those bars lost $1,880. Separate irregular last-price observations produced a $397 gain that became a $319 loss under adverse fills. Data were available on 456 of the 489 later dates.'));
 let b=h(2,'Historical context','Earlier years carried the profits','Primary model · One continuous account · January 2018 through December 18, 2026',view('history','primary')+
 block('Why the two balances differ','The full account includes the years used to design the system. It entered 2025 with $48,987.43 and lost $1,669.75 through December 18, 2026. The separate test started at $30,000. Capital changes position sizes, the daily budget left for a new trade and which orders fit.')+
 block('How to read the benchmark','The comparison holds whole SPY shares through the night, omits dividends and transaction costs and earns no interest on idle cash. It gained $51,462, with a 34.23% drawdown at the daily close. The intraday reference account had an 8.43% close drawdown. Marked drawdown also uses observed opens and fills.'));
 $('window').value='recent';tab='risk';show();
 let c=h(3,'Risk review','Larger exposure magnified the losses','Each row resets to $30,000 in January 2025. Standard and adverse net figures include costs.',
 get('#riskTable')+alert('The 3× challenger ended just $0.69 above the $25,000 research floor. Its last funded trade was on August 8, 2025. A further 1,463 proposals on later dates could not be funded.')+
 block('What happens if the months arrive in a different order?','For each account we sampled three-month blocks from 2025–26 with replacement. Each of 1,000 paths recomputed shares, costs and available capital while retaining the original market signals. The counts describe these paths only. They cannot predict future success.')+
 '<div class="scroll">'+table(['Standard fills','5th percentile','Median end','95th percentile','Lost money','Funding stress'],data().sims.filter(s=>s.scenario==='normal').map(s=>[D.labels[s.name],money(s.q05),money(s.median),money(s.q95),s.loss,s.halt_including_short]))+'</div>'+
 '<p class="small">Funding stress includes a capital or maintenance breach, a cushion under $10 plus later unfunded proposals, or a terminal balance with less than $2 above the floor. The last condition accounts for the minimum commissions on two tickets.</p>'+
 block('Where the risk came from','The stop-out rate remained near 49%. Winners earning more than twice initial risk fell from 12.8% of trades in 2022–24 to 8.6% in the later test. Their reduced contribution accounted for about three quarters of the decline in average risk-adjusted trade results. This comparison is descriptive.')+
 block('What the margin scenarios assume','At 1.8× and 3×, the model assumes 50% and 30% maintenance margin and plans up to 0.9% and 1.5% of equity per position. The wide 3× study raises the loss allowance to 3% and lowers the capital floor to $2,000. Broker permissions, borrow and real liquidation outcomes remain unverified.')+
 block('Why a large backtest balance is misleading','The continuous 3× challenger finished at $155,149. Its maximum marked drawdown was $71,075. With the same rules and a 2025 start, trading effectively stopped within eight months. None of the 24,000 resampled paths touched $1 million after an exit.'));
 tab='trades';show();
 let d=h(4,'Trade review','What the first trade looked like','January 2, 2025 · Primary account · One-minute price bars · Eastern time',
 '<section>'+get('#ticket')+'</section>'+get('#details')+
 block('What the model knew','The entry followed two cost-clearing readings. The annual model used prior years of SPY price action, volume, behavior near levels and volatility context. The daily update used lagged Nasdaq and Russell futures relative to S&P futures. A single strong contrary reading can schedule an exit. The standing stop can trigger inside a minute.')+
 '<p class="small">The two strategies were frozen at Git commit 08569f2 before the later comparison. Earlier projects had inspected these dates. Quotes, exact fill times, continuous one-second prices and intraday dealer inventory are unavailable. The standalone dashboard and ledgers contain the full review.</p>');
 document.body.innerHTML=a+b+c+d;
 return Array.from(document.querySelectorAll('.sheet')).map(sheet=>sheet.querySelector('.foot').getBoundingClientRect().top-sheet.querySelector('.wrap').getBoundingClientRect().bottom)
}"""


def build(src):
    with sync_playwright() as pl:
        browser = pl.chromium.launch(executable_path=shutil.which("chromium"), headless=True)
        page = browser.new_page(viewport=dict(width=960, height=1358))
        page.emulate_media(media='print')
        page.set_content((src / "report.html").read_text())
        page.add_style_tag(content=STYLE)
        spaces = page.evaluate(LAYOUT)
        print("space before footer", spaces)
        if min(spaces) < 6:
            raise RuntimeError("content reached the footer")
        page.pdf(path=src / "review.pdf", print_background=True, prefer_css_page_size=True)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("src", type=Path)
    build(parser.parse_args().src)
