#!/usr/bin/env python3
"""
AllOps Radar — build skripta.

Povlači sve RSS/Atom izvore definisane u feeds.yaml, filtrira ih po vremenu,
dedupe-uje, rangira i generiše statički site/index.html.

Pokreće se lokalno (`python build.py`) ili iz GitHub Actions cron-a svaki sat.
"""

from __future__ import annotations

import html
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlparse

import feedparser
import yaml

ROOT = Path(__file__).parent
OUT_DIR = ROOT / "site"
FEEDS_FILE = ROOT / "feeds.yaml"


# ----------------------------------------------------------------------------
#  Model podataka
# ----------------------------------------------------------------------------
@dataclass
class Item:
    title: str
    link: str
    source: str
    category: str
    published: datetime | None
    summary: str
    weight: int = 1
    score: float = 0.0


@dataclass
class CategoryResult:
    key: str
    label: str
    icon: str
    color: str
    items: list[Item] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------------
#  Pomoćne funkcije
# ----------------------------------------------------------------------------
def load_config() -> dict:
    with open(FEEDS_FILE, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def parse_date(entry) -> datetime | None:
    """Izvuci datum objave iz feed entry-ja, vrati timezone-aware UTC datetime."""
    for key in ("published_parsed", "updated_parsed"):
        val = entry.get(key)
        if val:
            try:
                return datetime(*val[:6], tzinfo=timezone.utc)
            except (ValueError, TypeError):
                continue
    return None


def clean_summary(raw: str, limit: int = 240) -> str:
    """Skini HTML tagove i skrati na razuman opis."""
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "…"
    return text


def domain_of(url: str) -> str:
    try:
        return urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


def compute_score(item: Item, now: datetime) -> float:
    """Rangiranje: svežije + veći weight = viši score."""
    if item.published:
        age_hours = max((now - item.published).total_seconds() / 3600.0, 0.0)
    else:
        age_hours = 72.0  # bez datuma = gurni nadole
    # eksponencijalno opadanje po starosti, pojačano weight-om izvora
    recency = 1.0 / (1.0 + age_hours / 12.0)
    return recency * (1.0 + 0.5 * item.weight)


# ----------------------------------------------------------------------------
#  Fetch & parse
# ----------------------------------------------------------------------------
def fetch_category(key: str, cat: dict, now: datetime) -> CategoryResult:
    result = CategoryResult(
        key=key,
        label=cat.get("label", key),
        icon=cat.get("icon", "📰"),
        color=cat.get("color", "#6366f1"),
    )
    seen_links: set[str] = set()
    seen_titles: set[str] = set()

    for feed in cat.get("feeds", []):
        name = feed.get("name", "?")
        url = feed.get("url", "")
        weight = int(feed.get("weight", 1))
        try:
            parsed = feedparser.parse(
                url,
                request_headers={"User-Agent": "AllOpsRadar/1.0 (+github pages)"},
            )
        except Exception as e:  # noqa: BLE001
            result.errors.append(f"{name}: {e}")
            continue

        if parsed.bozo and not parsed.entries:
            result.errors.append(f"{name}: no entries ({parsed.get('bozo_exception', '')})")
            continue

        for entry in parsed.entries:
            link = (entry.get("link") or "").strip()
            title = (entry.get("title") or "").strip()
            if not link or not title:
                continue
            norm_title = re.sub(r"\W+", "", title.lower())
            if link in seen_links or norm_title in seen_titles:
                continue
            seen_links.add(link)
            seen_titles.add(norm_title)

            summary = clean_summary(
                entry.get("summary") or entry.get("description") or ""
            )
            item = Item(
                title=title,
                link=link,
                source=name,
                category=key,
                published=parse_date(entry),
                summary=summary,
                weight=weight,
            )
            item.score = compute_score(item, now)
            result.items.append(item)

    result.items.sort(key=lambda it: it.score, reverse=True)
    return result


# ----------------------------------------------------------------------------
#  Render
# ----------------------------------------------------------------------------
def human_age(published: datetime | None, now: datetime) -> str:
    if not published:
        return "—"
    delta = now - published
    secs = delta.total_seconds()
    if secs < 3600:
        return f"pre {int(secs // 60)} min"
    if secs < 86400:
        return f"pre {int(secs // 3600)} h"
    return f"pre {int(secs // 86400)} d"


def render_html(cats: list[CategoryResult], cfg: dict, now: datetime) -> str:
    s = cfg.get("settings", {})
    title = s.get("site_title", "AllOps Radar")
    tagline = s.get("site_tagline", "")
    recent_hours = int(s.get("recent_hours", 24))
    max_items = int(s.get("max_items_per_category", 25))
    recent_cut = now - timedelta(hours=recent_hours)

    total_items = sum(len(c.items) for c in cats)
    new_items = sum(
        1 for c in cats for it in c.items if it.published and it.published >= recent_cut
    )
    updated_str = now.strftime("%Y-%m-%d %H:%M UTC")

    # --- nav / sekcije ---
    nav_links = "\n".join(
        f'<a href="#{c.key}" class="nav-pill" style="--c:{c.color}">'
        f'{c.icon} {html.escape(c.label)}<span class="count">{len(c.items[:max_items])}</span></a>'
        for c in cats
    )

    sections = []
    for c in cats:
        cards = []
        for it in c.items[:max_items]:
            is_new = it.published and it.published >= recent_cut
            new_badge = '<span class="new">NEW</span>' if is_new else ""
            age = human_age(it.published, now)
            summary = html.escape(it.summary) if it.summary else ""
            cards.append(f"""
            <article class="card" data-new="{str(bool(is_new)).lower()}">
              <div class="card-top">
                <span class="src">{html.escape(it.source)}</span>
                <span class="age">{age}</span>
              </div>
              <h3><a href="{html.escape(it.link)}" target="_blank" rel="noopener">{html.escape(it.title)}</a></h3>
              {f'<p class="sum">{summary}</p>' if summary else ''}
              <div class="card-foot">{new_badge}<span class="dom">{html.escape(domain_of(it.link))}</span></div>
            </article>""")

        err_note = ""
        if c.errors:
            err_note = (
                f'<p class="errnote">⚠ {len(c.errors)} izvor(a) trenutno nedostupno</p>'
            )

        sections.append(f"""
        <section id="{c.key}" class="cat" style="--c:{c.color}">
          <div class="cat-head">
            <h2>{c.icon} {html.escape(c.label)}</h2>
            <span class="cat-count">{len(c.items[:max_items])} stavki</span>
          </div>
          {err_note}
          <div class="grid">{''.join(cards) if cards else '<p class="empty">Nema stavki trenutno.</p>'}</div>
        </section>""")

    return TEMPLATE.format(
        title=html.escape(title),
        tagline=html.escape(tagline),
        updated=updated_str,
        total=total_items,
        new_count=new_items,
        cat_count=len(cats),
        nav=nav_links,
        sections="\n".join(sections),
        year=now.year,
    )


# ----------------------------------------------------------------------------
#  HTML/CSS template
# ----------------------------------------------------------------------------
TEMPLATE = """<!DOCTYPE html>
<html lang="sr" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{tagline}">
<style>
  :root {{
    --bg: #0b0e14; --bg2: #121725; --card: #161c2b; --card-h: #1c2436;
    --fg: #e6e9ef; --mut: #8b93a7; --line: #232b3d; --accent: #6366f1;
  }}
  html[data-theme="light"] {{
    --bg: #f6f7fb; --bg2: #fff; --card: #fff; --card-h: #f0f2f8;
    --fg: #1a1f2e; --mut: #5b6478; --line: #e3e7f0; --accent: #6366f1;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--bg); color: var(--fg);
    font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  a {{ color: inherit; }}
  header {{
    position: sticky; top: 0; z-index: 20;
    background: color-mix(in srgb, var(--bg) 88%, transparent);
    backdrop-filter: blur(14px);
    border-bottom: 1px solid var(--line); padding: 14px 20px;
  }}
  .bar {{ max-width: 1200px; margin: 0 auto; display: flex; align-items: center;
         gap: 16px; flex-wrap: wrap; }}
  .brand {{ display: flex; align-items: baseline; gap: 10px; }}
  .brand h1 {{ font-size: 20px; margin: 0; font-weight: 700; letter-spacing: -.3px; }}
  .brand .dot {{ width: 9px; height: 9px; border-radius: 50%; background: #10b981;
                box-shadow: 0 0 0 0 #10b98188; animation: pulse 2s infinite; display:inline-block; }}
  @keyframes pulse {{ 0%{{box-shadow:0 0 0 0 #10b98188}} 70%{{box-shadow:0 0 0 8px #10b98100}} 100%{{box-shadow:0 0 0 0 #10b98100}} }}
  .tag {{ color: var(--mut); font-size: 13px; }}
  .stats {{ margin-left: auto; display: flex; gap: 18px; align-items: center; font-size: 13px; }}
  .stats b {{ color: var(--fg); font-size: 16px; }}
  .stats .s {{ display:flex; flex-direction:column; line-height:1.2; }}
  .stats .s span {{ color: var(--mut); font-size: 11px; text-transform: uppercase; letter-spacing: .5px; }}
  .theme-btn {{ background: var(--card); border: 1px solid var(--line); color: var(--fg);
              width: 34px; height: 34px; border-radius: 9px; cursor: pointer; font-size: 15px; }}
  nav {{ max-width: 1200px; margin: 14px auto 0; display: flex; gap: 10px; flex-wrap: wrap; }}
  .nav-pill {{ display: inline-flex; align-items: center; gap: 8px; text-decoration: none;
             background: var(--card); border: 1px solid var(--line); padding: 7px 13px;
             border-radius: 999px; font-size: 13px; font-weight: 500; transition: .15s;
             border-left: 3px solid var(--c); }}
  .nav-pill:hover {{ background: var(--card-h); transform: translateY(-1px); }}
  .nav-pill .count {{ background: var(--c); color: #fff; border-radius: 999px;
                    padding: 1px 8px; font-size: 11px; font-weight: 600; }}
  main {{ max-width: 1200px; margin: 0 auto; padding: 28px 20px 60px; }}
  .cat {{ margin-bottom: 44px; scroll-margin-top: 150px; }}
  .cat-head {{ display: flex; align-items: center; gap: 14px; margin-bottom: 4px;
             padding-bottom: 10px; border-bottom: 2px solid var(--c); }}
  .cat-head h2 {{ font-size: 19px; margin: 0; font-weight: 700; }}
  .cat-count {{ color: var(--mut); font-size: 13px; }}
  .errnote {{ color: #f59e0b; font-size: 12px; margin: 6px 0 0; }}
  .grid {{ display: grid; gap: 14px; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
          margin-top: 16px; }}
  .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px;
          padding: 16px; display: flex; flex-direction: column; gap: 9px; transition: .15s;
          position: relative; overflow: hidden; }}
  .card::before {{ content:""; position:absolute; left:0; top:0; bottom:0; width:3px; background:var(--c); opacity:.0; transition:.15s; }}
  .card:hover {{ background: var(--card-h); transform: translateY(-2px);
               box-shadow: 0 8px 24px rgba(0,0,0,.25); }}
  .card:hover::before {{ opacity: 1; }}
  .card-top {{ display: flex; justify-content: space-between; align-items: center;
             font-size: 12px; color: var(--mut); }}
  .src {{ font-weight: 600; color: var(--c); }}
  .card h3 {{ margin: 0; font-size: 15px; line-height: 1.4; font-weight: 600; }}
  .card h3 a {{ text-decoration: none; }}
  .card h3 a:hover {{ text-decoration: underline; }}
  .sum {{ margin: 0; color: var(--mut); font-size: 13px; line-height: 1.5; }}
  .card-foot {{ display: flex; align-items: center; gap: 8px; margin-top: auto; padding-top: 4px; }}
  .new {{ background: #10b981; color: #fff; font-size: 10px; font-weight: 700;
         padding: 2px 7px; border-radius: 5px; letter-spacing: .5px; }}
  .dom {{ color: var(--mut); font-size: 11px; }}
  .empty {{ color: var(--mut); font-style: italic; }}
  footer {{ max-width: 1200px; margin: 0 auto; padding: 24px 20px 50px;
           color: var(--mut); font-size: 12px; border-top: 1px solid var(--line);
           display: flex; justify-content: space-between; flex-wrap: wrap; gap: 10px; }}
  .filter-row {{ max-width:1200px; margin: 18px auto 0; display:flex; gap:10px; align-items:center; }}
  .filter-row label {{ font-size:13px; color:var(--mut); display:flex; align-items:center; gap:7px; cursor:pointer; }}
  @media (max-width: 640px) {{
    .stats {{ width: 100%; margin-left: 0; justify-content: space-around; }}
    .grid {{ grid-template-columns: 1fr; }}
  }}
</style>
</head>
<body>
<header>
  <div class="bar">
    <div class="brand">
      <span class="dot"></span>
      <h1>{title}</h1>
      <span class="tag">{tagline}</span>
    </div>
    <div class="stats">
      <div class="s"><b>{total}</b><span>stavki</span></div>
      <div class="s"><b>{new_count}</b><span>novo (24h)</span></div>
      <div class="s"><b>{cat_count}</b><span>kategorija</span></div>
      <button class="theme-btn" onclick="toggleTheme()" title="Tema">◐</button>
    </div>
  </div>
  <nav>{nav}</nav>
  <div class="filter-row">
    <label><input type="checkbox" id="onlyNew" onchange="filterNew()"> Prikaži samo novo (24h)</label>
  </div>
</header>
<main>
{sections}
</main>
<footer>
  <span>⟳ Automatski ažurirano svaki sat · poslednji build: <b>{updated}</b></span>
  <span>AllOps Radar · {year} · generisano iz feeds.yaml</span>
</footer>
<script>
  function toggleTheme() {{
    const h = document.documentElement;
    const next = h.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    h.setAttribute('data-theme', next);
    try {{ localStorage.setItem('allops-theme', next); }} catch(e) {{}}
  }}
  (function() {{
    try {{
      const saved = localStorage.getItem('allops-theme');
      if (saved) document.documentElement.setAttribute('data-theme', saved);
    }} catch(e) {{}}
  }})();
  function filterNew() {{
    const on = document.getElementById('onlyNew').checked;
    document.querySelectorAll('.card').forEach(c => {{
      c.style.display = (on && c.dataset.new !== 'true') ? 'none' : '';
    }});
  }}
</script>
</body>
</html>"""


# ----------------------------------------------------------------------------
#  Main
# ----------------------------------------------------------------------------
def main() -> int:
    cfg = load_config()
    now = datetime.now(timezone.utc)

    cats: list[CategoryResult] = []
    for key, cat in cfg.get("categories", {}).items():
        print(f"→ Fetching category: {key} ...", flush=True)
        result = fetch_category(key, cat, now)
        print(f"  {len(result.items)} items, {len(result.errors)} errors", flush=True)
        for err in result.errors:
            print(f"    ⚠ {err}", flush=True)
        cats.append(result)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    html_out = render_html(cats, cfg, now)
    (OUT_DIR / "index.html").write_text(html_out, encoding="utf-8")
    # .nojekyll da GitHub Pages ne dira fajlove
    (OUT_DIR / ".nojekyll").write_text("", encoding="utf-8")

    total = sum(len(c.items) for c in cats)
    print(f"\n✓ Built site/index.html with {total} items across {len(cats)} categories.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
