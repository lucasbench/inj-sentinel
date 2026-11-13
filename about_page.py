"""About page for the dashboard: a short description of Sentinel and its
marketing strategy, on one page at /about.

Static text only. It reads no database, loads no keys and places nothing.
dashboard.py registers it next to the strategy panels.
"""

PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sentinel · About</title>
<style>
    :root {
        --bg: #0b0f14; --panel: #0d1117; --line: #303842;
        --text: #e6edf3; --muted: #8b949e; --soft: #c9d1d9;
        --accent: #5eead4; --accent-2: #3b82f6; --warn: #f0b429;
    }
    * { box-sizing: border-box; }
    body { margin: 0; padding: 30px 16px 60px; background: var(--bg); color: var(--text);
        font-family: Inter, "Segoe UI", Arial, sans-serif; line-height: 1.55; }
    .page { max-width: 1040px; margin: auto; }
    a { color: var(--accent); text-decoration: none; }
    a:hover { text-decoration: underline; }
    .back { font-size: 13px; color: var(--muted); }

    .hero { display: flex; gap: 28px; align-items: center; margin: 22px 0 30px;
        padding: 28px; border: 1px solid var(--line); border-radius: 16px;
        background: linear-gradient(135deg, #14233b 0%, #0d1117 70%); }
    .hero svg { width: 120px; height: 120px; flex: none; }
    .hero h1 { margin: 0 0 6px; font-size: 34px; letter-spacing: 4px; }
    .tagline { color: var(--accent); font-weight: 600; margin-bottom: 12px; }
    .hero p { margin: 0 0 10px; color: var(--soft); max-width: 68ch; }
    .hero p:last-child { margin-bottom: 0; }

    h2 { margin: 34px 0 6px; font-size: 13px; letter-spacing: 2px; color: var(--muted);
        text-transform: uppercase; }
    .lead { margin: 0 0 16px; font-size: 20px; font-weight: 600; max-width: 60ch; }

    .grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
    .grid.three { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    .card { border: 1px solid var(--line); border-radius: 12px; background: var(--panel);
        padding: 18px 20px; }
    .card h3 { margin: 0 0 8px; font-size: 16px; }
    .card p { margin: 0 0 8px; color: var(--soft); font-size: 14px; }
    .card p:last-child { margin-bottom: 0; }
    .card ul { margin: 0; padding-left: 18px; color: var(--soft); font-size: 14px; }
    .card li { margin-bottom: 6px; }
    .card li:last-child { margin-bottom: 0; }
    .label { display: inline-block; margin-bottom: 8px; padding: 2px 9px; border-radius: 999px;
        font-size: 11px; letter-spacing: 1px; font-weight: 700; text-transform: uppercase;
        color: var(--bg); background: var(--accent); }
    .label.later { background: var(--muted); }
    .label.warn { background: var(--warn); }
    .rules { border-color: #5a4a1c; }

    table { width: 100%; border-collapse: collapse; font-size: 14px; }
    th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--line);
        vertical-align: top; }
    th { color: var(--muted); font-size: 12px; letter-spacing: 1px; text-transform: uppercase;
        font-weight: 600; }
    tr:last-child td { border-bottom: none; }
    td { color: var(--soft); }
    td:first-child { color: var(--text); font-weight: 600; white-space: nowrap; }
    .table-wrap { overflow-x: auto; }

    .foot { margin-top: 34px; color: var(--muted); font-size: 12px; }

    @media (max-width: 780px) {
        .grid, .grid.three { grid-template-columns: 1fr; }
        .hero { flex-direction: column; align-items: flex-start; }
        .hero h1 { font-size: 28px; }
        td:first-child { white-space: normal; }
    }
</style>
</head>
<body>
<div class="page">

<a class="back" href="/">&larr; Back to the dashboard</a>

<section class="hero">
    <svg viewBox="0 0 512 512" role="img" aria-label="Sentinel logo">
        <defs>
            <linearGradient id="about-bg" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stop-color="#14233b"/><stop offset="1" stop-color="#090e18"/>
            </linearGradient>
            <linearGradient id="about-edge" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stop-color="#5eead4"/><stop offset="1" stop-color="#3b82f6"/>
            </linearGradient>
        </defs>
        <rect width="512" height="512" rx="116" fill="url(#about-bg)"/>
        <path d="M256 84 L396 134 V250 C396 338 336 400 256 430 C176 400 116 338 116 250 V134 Z"
              fill="#5eead4" fill-opacity="0.06" stroke="url(#about-edge)" stroke-width="22"
              stroke-linejoin="round"/>
        <path d="M170 306 L222 254 L262 288 L318 214" fill="none" stroke="#e6edf3"
              stroke-width="22" stroke-linecap="round" stroke-linejoin="round"/>
        <circle cx="330" cy="198" r="40" fill="none" stroke="#5eead4" stroke-opacity="0.35"
                stroke-width="10"/>
        <circle cx="330" cy="198" r="20" fill="#5eead4"/>
    </svg>
    <div>
        <h1>SENTINEL</h1>
        <div class="tagline">Market watch and strategy testing for Injective</div>
        <p>
            Sentinel watches Injective's perpetual markets around the clock, records what
            happens, and tests trading ideas on paper before any money is involved.
        </p>
        <p>
            Every idea gets written rules that are frozen in advance, realistic costs, and a
            forward record kept from the day the rules are frozen. Ideas that fail are retired
            and stay on the record. Sentinel retired its own first strategy when the review showed no edge
            after costs.
        </p>
        <p>
            Today it runs on one computer, trades no real money, and shows two candidates under
            test: a funding-carry strategy on INJ and a trend strategy on BTC and ETH.
        </p>
    </div>
</section>

<h2>Positioning</h2>
<p class="lead">The trading research tool that tells you when an idea does not work.</p>
<div class="grid">
    <div class="card">
        <h3>What Sentinel is</h3>
        <ul>
            <li>A live monitor for Injective perpetual markets.</li>
            <li>A paper-testing bench with frozen rules and real costs.</li>
            <li>An honest record of what passed and what failed.</li>
        </ul>
    </div>
    <div class="card">
        <h3>What Sentinel is not</h3>
        <ul>
            <li>Not a profit bot. No strategy here has made real money yet.</li>
            <li>Not financial advice or a signal-selling service.</li>
            <li>Not a custodian. It never holds anyone else's funds or keys.</li>
        </ul>
    </div>
</div>

<h2>Who it is for</h2>
<div class="grid three">
    <div class="card">
        <span class="label">First</span>
        <h3>Injective traders who build</h3>
        <p>People already trading Injective perps who script their own tools and want
           clean market data, funding history and a way to test ideas.</p>
    </div>
    <div class="card">
        <span class="label later">Second</span>
        <h3>Funding and carry watchers</h3>
        <p>People who follow funding rates across venues and want to see a hedged carry
           tracked day by day, with costs and risks shown.</p>
    </div>
    <div class="card">
        <span class="label later">Third</span>
        <h3>The Injective ecosystem</h3>
        <p>Developers, community leads and grant reviewers looking for serious,
           transparent tooling built on the chain.</p>
    </div>
</div>

<h2>Message and proof</h2>
<div class="grid">
    <div class="card">
        <h3>Three things to say</h3>
        <ul>
            <li><b>Test before you trust.</b> Rules are frozen before the forward test starts.</li>
            <li><b>Costs included.</b> Spreads, fees and funding are in every result.</li>
            <li><b>Failures published.</b> Retired ideas stay on the record with the reason.</li>
        </ul>
    </div>
    <div class="card">
        <h3>Proof that exists today</h3>
        <ul>
            <li>Six written research reviews, most of them negative results.</li>
            <li>Frozen specs for each candidate, with kill rules and review dates.</li>
            <li>An automated test suite and safety limits on the testnet bot.</li>
            <li>A live dashboard that shows the retired strategy next to the active ones.</li>
        </ul>
    </div>
</div>

<h2>Channels</h2>
<div class="card table-wrap">
<table>
    <tr><th>Channel</th><th>What to publish</th><th>Rhythm</th></tr>
    <tr><td>X (Twitter)</td>
        <td>One chart or finding per post: funding rates, a forward-test update, a retired idea
            and why. Tag Injective accounts when the finding is about the chain.</td>
        <td>3 posts a week</td></tr>
    <tr><td>Injective Discord and forum</td>
        <td>Answer data questions with Sentinel screenshots. Share the weekly update in the
            builders channel. Help first, link second.</td>
        <td>Weekly</td></tr>
    <tr><td>Build-in-public log</td>
        <td>A short written update: what was tested, what failed, what is next. The research
            reviews are ready-made first articles.</td>
        <td>Every 2 weeks</td></tr>
    <tr><td>GitHub</td>
        <td>If the code is opened: a clear README, the frozen specs, and the test suite.
            Developers judge the project here.</td>
        <td>At public beta</td></tr>
    <tr><td>Ecosystem grants</td>
        <td>Apply to Injective ecosystem programs as open market-data and research tooling.</td>
        <td>Once, after beta</td></tr>
</table>
</div>

<h2>Launch plan</h2>
<div class="grid three">
    <div class="card">
        <span class="label">Now</span>
        <h3>Private build</h3>
        <ul>
            <li>Finish the FC3 review on 2026-11-25.</li>
            <li>Settle the name, logo and one-line description.</li>
            <li>Start the build-in-public log with the existing reviews.</li>
            <li>Collect 20 to 30 interested people by hand.</li>
        </ul>
    </div>
    <div class="card">
        <span class="label later">Next</span>
        <h3>Read-only public beta</h3>
        <ul>
            <li>Host a public, read-only dashboard: markets, funding, forward records.</li>
            <li>Invite the waiting list first and ask what they would use weekly.</li>
            <li>Publish a weekly "what Sentinel saw" summary.</li>
        </ul>
    </div>
    <div class="card">
        <span class="label later">Later</span>
        <h3>Paid tier, if earned</h3>
        <ul>
            <li>Only after a strategy has a long real-money record at small size.</li>
            <li>Sell tooling: alerts, data export, custom paper tests.</li>
            <li>Do not sell signals or manage money without legal advice first.</li>
        </ul>
    </div>
</div>

<h2>How to measure it</h2>
<div class="grid">
    <div class="card">
        <h3>First 90 days</h3>
        <ul>
            <li>Waiting list: 100 people, at least half of them active Injective traders.</li>
            <li>Beta: 25 people who open the dashboard in a given week.</li>
            <li>Content: 6 published updates, 2 picked up by Injective community accounts.</li>
            <li>Feedback: 10 conversations with real users, written down.</li>
        </ul>
    </div>
    <div class="card">
        <h3>What matters most</h3>
        <p>Weekly returning users. Followers and impressions are easy to grow and say
           little. One person who checks Sentinel every week is worth more than a thousand
           views.</p>
        <p>These targets are starting guesses. Adjust them after the first month of real
           numbers.</p>
    </div>
</div>

<h2>Rules for every claim</h2>
<div class="card rules">
    <span class="label warn">Non-negotiable</span>
    <ul>
        <li>Never promise or imply profit. Say "paper test" and "testnet" wherever that is the case.</li>
        <li>Show the whole record, including losing periods and retired strategies.</li>
        <li>State sample sizes. The carry backtest covers about 170 days; say so.</li>
        <li>Add "not financial advice" to anything that shows a strategy.</li>
        <li>Before offering signals, execution or anything paid to other people, get legal
            advice for the countries involved. Rules for trading products differ by country.</li>
    </ul>
</div>

<p class="foot">
    Sentinel is an experimental research project. Nothing on this page is financial advice.
    Trading cryptocurrency derivatives involves substantial risk.
</p>

</div>
</body>
</html>
"""


def register(app):
    @app.route("/about")
    def about_page():
        return PAGE
