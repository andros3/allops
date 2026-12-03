# AllOps Radar

Samoažurirajući blog/dashboard koji **svaki sat** prati nove stvari iz sveta
**DevOps · SecOps · Platform Engineering · SRE · MLOps**.

Povlači kurirane RSS/Atom izvore, filtrira po svežini, rangira, dedupe-uje i
generiše lepu statičku stranicu sa karticama po kategorijama. Deploy ide na
GitHub Pages preko GitHub Actions cron-a.

![kategorije](https://img.shields.io/badge/kategorije-4-6366f1) ![update](https://img.shields.io/badge/update-svaki%20sat-10b981)

---

## Kako radi

```
feeds.yaml   ──►  build.py  ──►  site/index.html  ──►  GitHub Pages
(izvori)         (fetch/rank)    (statički sajt)       (hosting)
                                        ▲
                       GitHub Actions cron: 0 * * * *  (svaki sat)
```

- **`feeds.yaml`** — lista izvora po kategoriji. Ovde dodaješ/brišeš feedove.
- **`build.py`** — motor: fetch → parse → filter → rank → render HTML.
- **`.github/workflows/update.yml`** — satni cron + deploy na Pages.

---

## Lokalni preview

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python build.py
open site/index.html          # macOS
```

---

## Deploy na GitHub Pages (jednom)

1. Napravi GitHub repo i push-uj ovaj folder:
   ```bash
   git init
   git add .
   git commit -m "AllOps Radar"
   git branch -M main
   git remote add origin git@github.com:<korisnik>/<repo>.git
   git push -u origin main
   ```
2. U repo-u: **Settings → Pages → Source = GitHub Actions**.
3. Gotovo. Workflow se pokreće:
   - svaki sat (cron),
   - na svaki push koji menja `feeds.yaml`/`build.py`,
   - ručno preko **Actions → Update AllOps Radar → Run workflow**.

Sajt će biti na `https://<korisnik>.github.io/<repo>/`.

---

## Prilagođavanje

| Šta | Gde |
|-----|-----|
| Dodaj/obriši izvor | `feeds.yaml` → `categories.<kat>.feeds` |
| Nova kategorija | dodaj blok pod `categories:` (label, icon, color, feeds) |
| Koliko sati = "novo" | `feeds.yaml` → `settings.recent_hours` |
| Max stavki po kategoriji | `feeds.yaml` → `settings.max_items_per_category` |
| Naziv/tagline | `feeds.yaml` → `settings.site_title` / `site_tagline` |
| Izgled (CSS) | `build.py` → `TEMPLATE` |
| Učestalost update-a | `.github/workflows/update.yml` → `cron` |

### Rangiranje
Stavke se rangiraju po `score = svežina × (1 + 0.5 × weight)`. Svežija vest i
izvor sa većim `weight` (1–3) idu na vrh. Logika je u `compute_score()`.

---

## Trenutni izvori

- **DevOps · CI/CD · IaC:** Kubernetes, HashiCorp, Docker, GitHub Changelog, GitLab, CNCF, Argo, AWS DevOps, Cloudflare
- **SecOps · Cloud Security:** The Hacker News, BleepingComputer, Krebs, CISA, Project Zero, AWS Security, Sysdig, Snyk, Aqua
- **Platform Eng · SRE:** Google Cloud SRE, Grafana, Backstage, The New Stack, InfoQ, OpenTelemetry, Datadog, Container Solutions
- **MLOps · AI Infra:** Hugging Face, MLflow, W&B, NVIDIA, Chip Huyen, Google AI, AWS ML, Databricks
