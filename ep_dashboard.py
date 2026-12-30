#!/usr/bin/env python3
"""Electrophysiology tracker. Run: python ep_dashboard.py  (Python 3.9+, no installs)
Writes ep_dashboard.html next to this file."""
import json, os, re, time, datetime as dt, urllib.request, urllib.parse
from pathlib import Path

EMAIL = os.environ.get("EMAIL") or "you@yourcompany.com"   # SEC asks for a contact address
DAYS = 730                      # how far back to look

# name -> pattern matched against sponsor / FDA applicant names
COMPANIES = {
    "Boston Scientific": r"boston scientific|farapulse",
    "Abbott": r"abbott|st\.? jude",
    "Medtronic": r"medtronic|affera",
    "J&J / Biosense Webster": r"biosense|johnson (&|and) johnson",
    "Japan Lifeline": r"japan lifeline",
}
# SEC tickers. Add public startups here.
TICKERS = {"BSX": "Boston Scientific", "ABT": "Abbott", "MDT": "Medtronic",
           "JNJ": "J&J / Biosense Webster", "PLSE": "Pulse Biosciences",
           "ADGM": "Adagio Medical"}
TRIAL_QUERY = ('"pulsed field ablation" OR "catheter ablation" OR "cardiac mapping" '
               'OR "cardiac electrophysiology" OR "ablation catheter"')
EP_WORDS = re.compile(r"ablat|electrophysio|mapping|pulsed.field|cryo|diagnostic.*catheter|"
                      r"intracardiac|transseptal|steerable sheath", re.I)

HERE = Path(__file__).parent
SEEN_FILE = HERE / "ep_seen.json"
SINCE = dt.date.today() - dt.timedelta(days=DAYS)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": f"EP tracker {EMAIL}"})
    time.sleep(0.3)  # stay well under rate limits
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

def company(name):
    for label, pattern in COMPANIES.items():
        if re.search(pattern, name or "", re.I):
            return label
    return None

def row(kind, key, date, org, title, detail, url):
    return dict(kind=kind, key=key, date=date, org=company(org) or org,
                tracked=bool(company(org)) or org in TICKERS.values(),
                title=title, detail=detail, url=url)

def trials():
    token = None
    while True:
        q = {"query.term": TRIAL_QUERY, "pageSize": 200, "sort": "LastUpdatePostDate:desc"}
        if token:
            q["pageToken"] = token
        data = get("https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(q))
        for s in data.get("studies", []):
            p = s["protocolSection"]
            status = p["statusModule"]
            date = status.get("lastUpdatePostDateStruct", {}).get("date", "")
            if date < str(SINCE):
                return
            sponsor = p["sponsorCollaboratorsModule"]["leadSponsor"]
            # Industry sponsors only, so unfamiliar startups show up by themselves
            if sponsor.get("class") != "INDUSTRY" and not company(sponsor["name"]):
                continue
            nct = p["identificationModule"]["nctId"]
            phases = ", ".join(p.get("designModule", {}).get("phases", []))
            detail = " | ".join(x for x in [status.get("overallStatus", "").replace("_", " ").lower(),
                                            phases if phases != "NA" else "",
                                            "results posted" if s.get("hasResults") else ""] if x)
            yield row("Trials", f"{nct}:{date}", date, sponsor["name"],
                      p["identificationModule"]["briefTitle"], detail,
                      f"https://clinicaltrials.gov/study/{nct}")
        token = data.get("nextPageToken")
        if not token:
            return

def fda(endpoint):
    span = f"[{SINCE:%Y%m%d}+TO+{dt.date.today():%Y%m%d}]"
    for skip in range(0, 10000, 1000):
        url = (f"https://api.fda.gov/device/{endpoint}.json?search=advisory_committee:CV"
               f"+AND+decision_date:{span}&sort=decision_date:desc&limit=1000&skip={skip}")
        results = get(url)["results"]
        for d in results:
            name = " ".join(filter(None, [d.get("device_name"), d.get("trade_name"), d.get("generic_name")]))
            if not EP_WORDS.search(name):
                continue
            title = d.get("device_name") or d.get("trade_name") or d.get("generic_name")
            if endpoint == "510k":
                num = d["k_number"]
                link = f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID={num}"
                detail = f"510(k) {num}"
            else:
                num = d["pma_number"] + (d.get("supplement_number") or "")
                link = f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpma/pma.cfm?id={num}"
                detail = f"PMA {num} | {d.get('supplement_type') or 'original'}"
            yield row("FDA", num, d.get("decision_date", ""), d.get("applicant", ""), title, detail, link)
        if len(results) < 1000:
            return

def filings():
    table = get("https://www.sec.gov/files/company_tickers.json").values()
    ciks = {t["ticker"]: t["cik_str"] for t in table}
    for ticker, name in TICKERS.items():
        if ticker not in ciks:
            print(f"  ticker {ticker} not found at SEC, skipped")
            continue
        f = get(f"https://data.sec.gov/submissions/CIK{ciks[ticker]:010d}.json")["filings"]["recent"]
        for form, date, acc, doc in zip(f["form"], f["filingDate"], f["accessionNumber"], f["primaryDocument"]):
            if form in ("10-K", "10-Q", "8-K", "S-1") and date >= str(SINCE):
                url = f"https://www.sec.gov/Archives/edgar/data/{ciks[ticker]}/{acc.replace('-', '')}/{doc}"
                yield row("SEC filings", acc, date, name, f"{name}: {form}", ticker, url)

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>EP tracker</title>
<style>
:root{color-scheme:light dark;--bg:#f3f6f8;--ink:#10263a;--line:#c5d2dc;--hot:#b0124f}
@media(prefers-color-scheme:dark){:root{--bg:#0f1c28;--ink:#e4edf3;--line:#2c4357;--hot:#ff6f9f}}
body{background:var(--bg);color:var(--ink);font:15px/1.45 "Segoe UI",system-ui,sans-serif;max-width:1100px;margin:auto;padding:24px}
h1{margin:0;border-bottom:3px solid var(--hot);padding-bottom:8px}
nav{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}
select,input,label{font:inherit;padding:6px}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%}
td,th{text-align:left;vertical-align:top;padding:8px;border-bottom:1px solid var(--line)}
a{color:inherit}.new{color:var(--hot);font-weight:700}
td{overflow-wrap:anywhere}
@media(max-width:650px){
body{padding:12px}h1{font-size:1.4rem}
nav>*{flex:1 1 100%;min-height:44px;font-size:16px;box-sizing:border-box}
thead{display:none}table,tbody,tr,td{display:block}
tr{padding:10px 0;border-bottom:1px solid var(--line)}
td{border:0;padding:2px 0}
}
</style>
<h1>Electrophysiology tracker</h1><p id="meta"></p>
<nav><select id="kind" aria-label="Source"></select><select id="org" aria-label="Company"></select>
<input id="q" type="search" placeholder="Search titles" aria-label="Search titles">
<label><input type="checkbox" id="fresh"> New only</label></nav>
<div class="wrap"><table><thead><tr><th>Date<th>Company<th>Item<th>Details</tr></thead><tbody></tbody></table></div>
<script>
const D=__DATA__,$=id=>document.getElementById(id);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function fill(id,all,vals){$(id).innerHTML=`<option value="">${all}</option>`+vals.map(v=>`<option>${esc(v)}</option>`).join('')}
fill('kind','All sources',['Trials','FDA','SEC filings']);
fill('org','All companies',['Tracked companies','Others (startups and more)',...[...new Set(D.rows.map(r=>r.org))].sort()]);
function draw(){
 const k=$('kind').value,o=$('org').value,q=$('q').value.toLowerCase();
 const rows=D.rows.filter(r=>(!k||r.kind==k)&&(!o||(o=='Tracked companies'?r.tracked:o.startsWith('Others')?!r.tracked:r.org==o))
  &&r.title.toLowerCase().includes(q)&&(!$('fresh').checked||r.new));
 $('meta').textContent=`Updated ${D.updated}. ${rows.length} items. ${D.errors}`;
 document.querySelector('tbody').innerHTML=rows.map(r=>`<tr><td>${esc(r.date)}<td>${esc(r.org)}<td>${r.new?'<span class="new">New </span>':''}<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a><td>${esc(r.kind)}: ${esc(r.detail)}`).join('')||'<tr><td colspan="4">Nothing matches. Clear a filter.';
}
document.querySelector('nav').oninput=draw;draw();
</script></html>"""

def main():
    seen = set(json.loads(SEEN_FILE.read_text())) if SEEN_FILE.exists() else set()
    first_run = not seen
    rows, errors = [], []
    for label, source in [("Trials", trials), ("510(k)", lambda: fda("510k")),
                          ("PMA", lambda: fda("pma")), ("SEC", filings)]:
        print("Fetching", label)
        try:
            for r in source():
                rows.append(r)
        except Exception as e:
            print("  failed:", e)
            errors.append(f"{label} failed to load, so it may be incomplete.")
    for r in rows:
        r["new"] = not first_run and r["key"] not in seen
    rows.sort(key=lambda r: r["date"], reverse=True)
    data = json.dumps(dict(rows=rows, updated=str(dt.date.today()), errors=" ".join(errors)))
    out = HERE / "ep_dashboard.html"
    out.write_text(PAGE.replace("__DATA__", data.replace("<", "\\u003c")), encoding="utf-8")
    SEEN_FILE.write_text(json.dumps(sorted(seen | {r["key"] for r in rows})))
    print(f"Done: {len(rows)} items -> {out}")

if __name__ == "__main__":
    main()
