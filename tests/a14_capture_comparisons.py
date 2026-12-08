"""Capture genuine redacted before screenshots and implemented after screenshots.
Never publish automatically. Inspect all candidates for residual identifying text or imagery."""
import base64
import csv
import io
import json
import re
import urllib.request
import urllib.parse
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "a14-comparison-candidates"
OUT.mkdir(exist_ok=True)
lead_csv = "https://raw.githubusercontent.com/1oldguyinaz-glitch/Master-Promt/main/axis-omni-commerce/data/leads/2026-09-29-recovery-candidates-1829.csv"
with urllib.request.urlopen(lead_csv, timeout=25) as response:
    rows = list(csv.DictReader(io.StringIO(response.read().decode("utf-8-sig"))))
sources = {}
for key, lead_id in {"restaurant":"axis-20261011-056","plumbing":"axis-20261008-022"}.items():
    row = next(r for r in rows if r["lead_id"] == lead_id)
    sources[key] = (row["source"], row["business_name"])
# Prior tree-service audit subject, not asserted to be in the recovered CSV.
sources["restaurant"] = ("https://pinoyshki.com/", sources["restaurant"][1])
sources["tree"] = ("https://pacifictreeservices.com/", "Pacific Tree Services")
def emit(key, kind, data):
    (OUT / f"{key}-{kind}.jpg").write_bytes(data)
    encoded = base64.b64encode(data).decode("ascii")
    for i in range(0, len(encoded), 5000):
        print(f"A14_IMAGE {key} {kind} {i//5000:04d} {encoded[i:i+5000]}", flush=True)

with sync_playwright() as p:
    browser = p.chromium.launch()
    for key, (url, brand) in sources.items():
        try:
            page = browser.new_page(viewport={"width":1440,"height":960},device_scale_factor=1)
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(2500)
            if page.locator("body").inner_text().strip() == "":
                raise RuntimeError("Empty source page")
            # Mask text ranges rather than fabricate an older site. Header logos and
            # contact/map/social components are masked. Images must be reviewed for embedded marks.
            mask_count = page.evaluate(r"""([brand,host]) => {
              const esc=x=>x.replace(/[.*+?^$(){}|[\]\\]/g,'\\$&');
              const unique=brand.split(/\s+/)[0];
              const pattern=esc(brand.replace(/\s+LLC$/i,""))+'|\\b'+esc(unique)+'\\b|'+esc(host)+'|pinoyshki|pinoysky|piroshki on 3rd|alywonkakes|pacific tree|independent plumbing';
              const name=new RegExp(pattern,'gi');
              const contact=/(?:\+?1[\s.-]*)?\(?\d{3}\)?[\s.-]*\d{3}[\s.-]*\d{4}|\b[\w.%+-]+@[\w.-]+\.[a-z]{2,}\b|\b\d{2,6}\s+[\w\s.]{2,40}\b(?:St(?:reet)?|Ave(?:nue)?|Rd|Road|Dr(?:ive)?|Blvd|Way|Ln|Lane|Ct|Court)\b|\bhttps?:\/\/[^\s]+|\bwww\.[^\s]+|\bWA\s+\d{5}/gi;
              const rects=[];
              const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
              let node; while((node=walker.nextNode())){
                if(node.parentElement.closest('script,style,noscript'))continue;
                const s=node.nodeValue||"";
                for(const m of [...s.matchAll(name),...s.matchAll(contact),...s.matchAll(/\bLIC(?:ENSE)?\s*#?\s*[A-Z]{3,}[A-Z0-9*]+\b/gi)]){
                  const r=document.createRange();r.setStart(node,m.index);r.setEnd(node,m.index+m[0].length);
                  for(const rect of r.getClientRects())if(rect.width&&rect.height)rects.push(rect);
                }
              }
              for(const el of document.querySelectorAll('img,svg,iframe,a[href^="tel:"],a[href^="mailto:"]')){
                const sig=[el.getAttribute('alt'),el.getAttribute('src'),el.getAttribute('class'),el.getAttribute('id'),el.getAttribute('aria-label')].join(' ');
                if(/logo|map|social/i.test(sig)||(el.closest("header,nav")&&new RegExp(pattern,"i").test(sig))||el.tagName==='IFRAME'||el.matches('a[href^="tel:"],a[href^="mailto:"]')){
                   const r=el.getBoundingClientRect();if(r.width&&r.height)rects.push(r);
                }
              }
              for(const r of rects){
                const mask=document.createElement('div');
                Object.assign(mask.style,{position:'absolute',left:(r.left+scrollX-2)+'px',top:(r.top+scrollY-2)+'px',width:(r.width+4)+'px',height:(r.height+4)+'px',background:'#242424',zIndex:'2147483647',pointerEvents:'none'});
                document.body.append(mask);
              }
              return rects.length;
            }""", [brand, urllib.parse.urlparse(url).hostname or ""])
            before = page.screenshot(type="jpeg",quality=83,animations="disabled")
            emit(key,"before",before)
            page.close()
            print(f"A14_CAPTURE {key} before masks={mask_count}",flush=True)
            page = browser.new_page(viewport={"width":1440,"height":960},device_scale_factor=1)
            page.goto("http://127.0.0.1:8765/redesigns.html#"+key,wait_until="domcontentloaded")
            page.locator("h1").wait_for()
            page.evaluate("async()=>{document.querySelectorAll('img').forEach(x=>x.loading='eager');await Promise.race([Promise.all([...document.images].map(x=>x.decode().catch(()=>{}))),new Promise(r=>setTimeout(r,12000))])}")
            assert page.locator("h1").inner_text().strip()
            after=page.screenshot(type="jpeg",quality=83,animations="disabled")
            emit(key,"after",after)
            page.close()
            print(f"A14_CAPTURE {key} after",flush=True)
        except Exception as exc:
            print(f"A14_CAPTURE_FAILED {key} {type(exc).__name__}",flush=True)
    browser.close()
