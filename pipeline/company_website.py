"""Official company website evidence helpers.

This module does not replace the regulated-source pipeline.  It creates a
transparent ledger of values/pages that came from a company's own website,
CSR/ESG reports, sustainability data centers, or AI-discovered official pages.

The purpose is analyst trust: company self-reported evidence is useful for
community partnerships metrics, but it should be labeled separately from SEC,
EIA, EPA, FERC, IRS, and state PSC data.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Iterable, Optional
from urllib.parse import urlparse

from .models import DataPoint, METRICS


# Official domains used to classify URLs as company-owned.  This list is
# intentionally conservative.  Add domains as new registry companies are used.
OFFICIAL_DOMAINS: dict[str, tuple[str, ...]] = {
    "Con Edison": ("coned.com", "conedison.com", "oru.com"),
    "Duke Energy": ("duke-energy.com",),
    "National Grid USA": ("nationalgrid.com", "nationalgridus.com"),
    "Pacific Gas and Electric": ("pgecorp.com", "pge.com"),
    "Eversource Energy": ("eversource.com",),
    "Southern Company": ("southerncompany.com",),
    "PSEG Long Island": ("pseg.com", "psegliny.com"),
    "PSEG": ("pseg.com",),
    "Exelon": ("exeloncorp.com", "exelonutilities.com"),
    "FirstEnergy": ("firstenergycorp.com", "firstenergy.com"),
    "Central Hudson": ("cenhud.com",),
    "NYSEG": ("nyseg.com", "avangrid.com"),
    "Rochester Gas & Electric": ("rge.com", "avangrid.com"),
    "Orange & Rockland": ("oru.com", "coned.com"),
    "National Grid New England": ("nationalgrid.com", "nationalgridus.com"),
    "United Illuminating": ("uinet.com", "avangrid.com"),
    "Central Maine Power": ("cmpco.com", "avangrid.com"),
    "Unitil": ("unitil.com",),
    "Versant Power": ("versantpower.com",),
    "Long Island Power Authority": ("lipower.org",),
    "New York Power Authority": ("nypa.gov",),
    "PPL": ("pplweb.com", "pplelectric.com"),
    "Rhode Island Energy": ("rienergy.com",),
    "Dominion Energy": ("dominionenergy.com",),
    "American Electric Power": ("aep.com",),
    "Edison International": ("edison.com", "sce.com"),
    "Sempra": ("sempra.com", "sdge.com", "socalgas.com"),
    "Xcel Energy": ("xcelenergy.com",),
    "NextEra Energy": ("nexteraenergy.com", "fpl.com"),
    "Ameren": ("ameren.com",),
    "WEC Energy Group": ("wecenergygroup.com", "we-energies.com"),
    "DTE Energy": ("dteenergy.com",),
    "CMS Energy": ("cmsenergy.com", "consumersenergy.com"),
}


COMPANY_REPORT_SOURCE_TYPES = {
    "Company annual/CSR/sustainability report",
    "Official company website page",
}


@dataclass
class CompanyWebsiteEvidence:
    company: str
    metric: str
    metric_label: str
    value: Optional[float]
    unit: str
    year: Optional[str]
    page_or_report_type: str
    source_url: Optional[str]
    official_domain_match: str
    trust_label: str
    evidence_status: str
    snippet: Optional[str]
    notes: Optional[str]
    ai_feedback_in_flag: Optional[str]
    corroboration_role: str

    def to_dict(self) -> dict:
        return asdict(self)


def _host(url: Optional[str]) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(str(url).split("#", 1)[0])
        return (parsed.netloc or "").lower().removeprefix("www.")
    except Exception:
        return ""


def official_domain_for_company(company: str, url: Optional[str]) -> str:
    """Return the matching official domain, or empty string if not official."""
    host = _host(url)
    if not host:
        return ""
    for domain in OFFICIAL_DOMAINS.get(company, ()):  # exact registry company name
        domain_l = domain.lower().removeprefix("www.")
        if host == domain_l or host.endswith("." + domain_l):
            return domain
    return ""


def is_official_company_url(company: str, url: Optional[str]) -> bool:
    return bool(official_domain_for_company(company, url))


def page_type_for(dp: DataPoint) -> str:
    source_type = (dp.source_type or dp.inferred_source_type() or "").lower()
    source_name = (dp.source_name or "").lower()
    url = (dp.source_url or "").lower()
    if "sustainability" in source_type or "csr" in source_type or "esg" in source_type:
        return "Company ESG/CSR/sustainability report"
    if "annual report" in source_name or "annual-report" in url or "annual_report" in url:
        return "Company annual report / investor report"
    if any(x in url for x in ("sustainability", "esg", "responsibility", "corporate-responsibility")):
        return "Official sustainability / responsibility page"
    if "ai" in source_name or "gemini" in source_name or "claude" in source_name:
        return "AI-discovered official company page"
    return "Official company website page"


def trust_label_for(dp: DataPoint, official_domain: str) -> str:
    source_type = (dp.source_type or dp.inferred_source_type() or "").lower()
    source_name = (dp.source_name or "").lower()
    has_precise_evidence = bool(dp.snippet or dp.page or dp.table)
    if "ai" in source_name or "gemini" in source_name or "claude" in source_name:
        return "⚠️ AI-discovered company page"
    if "csr" in source_type or "sustainability" in source_type or "annual" in source_type:
        return "✅ Company report verified" if has_precise_evidence else "⚠️ Company report, limited snippet"
    if official_domain:
        return "⚠️ Official company website only"
    return "⚠️ Company self-reported source"


def _flag_feedback(flags: Optional[dict], company: str, metric: str) -> Optional[str]:
    if not flags:
        return None
    info = flags.get((company, metric)) or flags.get(f"{company}||{metric}")
    if not info:
        return None
    reason = str(info.get("reason", "")).strip()
    if not reason:
        return None
    return f"{info.get('flag', '').strip()} {reason}".strip()


def collect_company_website_evidence(
    datapoints: Iterable[DataPoint],
    *,
    flags: Optional[dict] = None,
    include_attempted: bool = True,
) -> list[dict]:
    """Build rows for the Official Company Website Data tab/sheet.

    Includes successful values from company reports/official domains and, when
    useful, failed CSR/company-page attempts so analysts can see where a company
    page was tried but did not yield a benchmark value.
    """
    rows: list[CompanyWebsiteEvidence] = []
    seen: set[tuple[str, str, Optional[str], Optional[float]]] = set()

    for dp in datapoints:
        source_type = dp.source_type or dp.inferred_source_type()
        official_domain = official_domain_for_company(dp.company, dp.source_url)
        is_company_report = source_type in COMPANY_REPORT_SOURCE_TYPES or "CSR" in (dp.source_name or "") or "Sustainability" in (dp.source_name or "")
        is_official = bool(official_domain)

        if dp.ok and (is_company_report or is_official):
            key = (dp.company, dp.metric, dp.source_url, dp.value)
            if key in seen:
                continue
            seen.add(key)
            rows.append(CompanyWebsiteEvidence(
                company=dp.company,
                metric=dp.metric,
                metric_label=METRICS.get(dp.metric, {}).get("label", dp.metric),
                value=dp.value,
                unit=dp.unit,
                year=dp.year,
                page_or_report_type=page_type_for(dp),
                source_url=dp.source_url,
                official_domain_match=official_domain,
                trust_label=trust_label_for(dp, official_domain),
                evidence_status=dp.evidence_status(),
                snippet=dp.snippet,
                notes=dp.notes,
                ai_feedback_in_flag=_flag_feedback(flags, dp.company, dp.metric),
                corroboration_role=(
                    "Primary source for this metric" if is_company_report
                    else "Official company corroboration / supporting page"
                ),
            ))
            continue

        if include_attempted and not dp.ok:
            attempted_urls: list[str] = []
            for a in dp.attempts or []:
                if a.url and official_domain_for_company(dp.company, a.url):
                    attempted_urls.append(a.url)
            # CSR failures often put the URL in notes instead of attempts.
            notes = dp.notes or ""
            if "CSR URL:" in notes:
                candidate = notes.split("CSR URL:", 1)[1].split("|", 1)[0].strip()
                if candidate.startswith("http") and official_domain_for_company(dp.company, candidate):
                    attempted_urls.append(candidate)
            for url in dict.fromkeys(attempted_urls):
                key = (dp.company, dp.metric, url, None)
                if key in seen:
                    continue
                seen.add(key)
                rows.append(CompanyWebsiteEvidence(
                    company=dp.company,
                    metric=dp.metric,
                    metric_label=METRICS.get(dp.metric, {}).get("label", dp.metric),
                    value=None,
                    unit=dp.unit,
                    year=dp.year,
                    page_or_report_type="Official company page attempted",
                    source_url=url,
                    official_domain_match=official_domain_for_company(dp.company, url),
                    trust_label="🚩 Official page tried; value not extracted",
                    evidence_status="Missing",
                    snippet=None,
                    notes=(dp.error or {}).get("reason") if dp.error else dp.notes,
                    ai_feedback_in_flag=_flag_feedback(flags, dp.company, dp.metric),
                    corroboration_role="Attempted source / gap-closing lead",
                ))

    # Stable ordering: company, report-derived first, then metric name.
    def _sort_key(row: CompanyWebsiteEvidence):
        trust_rank = 0 if row.trust_label.startswith("✅") else 1 if row.value is not None else 2
        return (row.company, trust_rank, row.metric_label, row.source_url or "")

    return [r.to_dict() for r in sorted(rows, key=_sort_key)]


# One canonical homepage per company for the Official Website benchmark tab.
# Keep this hard-coded so the scraper never needs company-name search to choose
# seed URLs. Additional owned domains remain in OFFICIAL_DOMAINS for validation.
OFFICIAL_COMPANY_WEBSITES: dict[str, str] = {
    company: f"https://www.{domains[0]}"
    for company, domains in OFFICIAL_DOMAINS.items()
    if domains
}


def official_company_website_rows(companies: Iterable[str]) -> list[dict]:
    """Return the hard-coded official website list for selected companies."""
    rows = []
    for company in companies:
        url = OFFICIAL_COMPANY_WEBSITES.get(company)
        domains = OFFICIAL_DOMAINS.get(company, ())
        rows.append({
            "company": company,
            "official_website": url or "",
            "accepted_domains": ", ".join(domains),
            "configured": bool(url),
        })
    return rows


def _clean_text(text: str, limit: int = 25000) -> str:
    import re
    return re.sub(r"\s+", " ", text or "").strip()[:limit]


def _metric_terms(metric_key: str) -> tuple[str, ...]:
    label = METRICS.get(metric_key, {}).get("label", metric_key)
    base = {metric_key.replace("_", " "), str(label).lower()}
    extras = {
        "revenue": {"revenue", "operating revenues", "total revenues"},
        "renewable_pct": {"renewable", "clean energy", "renewable energy"},
        "carbon_emissions": {"scope 1", "greenhouse gas", "ghg", "carbon emissions", "co2e"},
        "community_investment": {"community investment", "community impact", "philanthropy", "charitable giving"},
        "charitable_giving": {"charitable giving", "foundation", "grants"},
        "foundation_grants_paid": {"foundation", "grants paid", "charitable grants"},
        "volunteer_hours": {"volunteer hours", "employee volunteering", "volunteerism"},
        "supplier_diversity": {"supplier diversity", "diverse suppliers", "diverse spend"},
        "customers_served": {"customers", "customer accounts", "served"},
        "customer_satisfaction": {"customer satisfaction", "j.d. power", "jd power"},
        "saidi": {"saidi", "reliability", "outage duration"},
        "saifi": {"saifi", "outage frequency", "interruptions"},
        "caidi": {"caidi", "restoration"},
    }.get(metric_key, set())
    return tuple(sorted(base | extras, key=len, reverse=True))


def _candidate_pages(homepage: str, html: str, metrics: Iterable[str], max_pages: int = 10) -> list[str]:
    from urllib.parse import urljoin, urlparse
    import re
    try:
        from bs4 import BeautifulSoup
    except Exception:
        return [homepage]
    soup = BeautifulSoup(html or "", "html.parser")
    host = urlparse(homepage).netloc.lower().removeprefix("www.")
    terms = {t for m in metrics for t in _metric_terms(m)}
    priority = ("sustainability", "esg", "responsibility", "community", "foundation", "giving", "report", "investor", "annual", "diversity", "environment")
    scored = [(100, homepage)]
    for a in soup.find_all("a", href=True):
        url = urljoin(homepage, a["href"].split("#",1)[0])
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            continue
        link_host = parsed.netloc.lower().removeprefix("www.")
        if link_host != host:
            continue
        blob = f"{a.get_text(' ', strip=True)} {url}".lower()
        score = sum(10 for x in priority if x in blob) + sum(5 for x in terms if x in blob)
        if score:
            scored.append((score, url))
    out=[]
    seen=set()
    for _, url in sorted(scored, reverse=True):
        if url not in seen:
            seen.add(url); out.append(url)
        if len(out) >= max_pages:
            break
    return out


def _extract_metric_evidence(text: str, metric_key: str) -> tuple[Optional[float], str, str]:
    import re
    terms = _metric_terms(metric_key)
    lower = text.lower()
    for term in terms:
        pos = lower.find(term)
        if pos < 0:
            continue
        snippet = text[max(0, pos-220):pos+520]
        nums = re.findall(r"(?<![A-Za-z])(?:\$\s*)?([0-9][0-9,]*(?:\.[0-9]+)?)(?:\s*(billion|million|m|bn|%)?)", snippet, flags=re.I)
        for raw, scale in nums:
            try:
                value = float(raw.replace(',', ''))
            except ValueError:
                continue
            unit = METRICS.get(metric_key, {}).get("unit", "")
            scale_l = (scale or "").lower()
            if unit in {"$B", "M MT CO2e"} and scale_l in {"million", "m"}:
                value = value / 1000.0
            elif unit == "$M" and scale_l in {"billion", "bn"}:
                value = value * 1000.0
            return value, snippet.strip(), term
    return None, "", ""


def _ai_corroborate_website_rows(rows: list[dict], provider: Optional[str]) -> list[dict]:
    """Use the selected AI API as a reviewer only; never invent or overwrite values."""
    if not provider or not rows:
        return rows
    try:
        from .ai_layer import _call_llm, provider_is_configured
        if not provider_is_configured(provider):
            return rows
        sample = [{k: r.get(k) for k in ("company","metric","value","unit","source_url","snippet")} for r in rows[:80]]
        prompt = (
            "Review these values scraped only from official utility company websites. "
            "Return JSON keyed by row_index with {status: confirmed|caution|reject, reason: short}. "
            "Do not invent replacement values. Check whether the snippet supports the exact metric, unit, and value.\n"
            + __import__('json').dumps(sample, indent=2, default=str)
        )
        text = _call_llm(provider, prompt, max_tokens=2000, use_web_search=False)
        import json, re
        cleaned = re.sub(r"^```json\s*|```$", "", text or "", flags=re.MULTILINE).strip()
        data = json.loads(cleaned[cleaned.find('{'):cleaned.rfind('}')+1])
        for idx, r in enumerate(rows[:80]):
            v = data.get(str(idx)) or data.get(idx) or {}
            if isinstance(v, dict):
                r["ai_corroboration_status"] = v.get("status", "")
                r["ai_corroboration_reason"] = str(v.get("reason", ""))[:400]
    except Exception as exc:
        for r in rows:
            r.setdefault("ai_corroboration_status", "not_run")
            r.setdefault("ai_corroboration_reason", f"AI corroboration unavailable: {exc}")
    return rows


def scrape_official_company_websites(
    companies: Iterable[str],
    metrics: Iterable[str],
    *,
    provider: Optional[str] = None,
    timeout: int = 15,
    max_pages_per_company: int = 10,
) -> list[dict]:
    """Scrape only hard-coded official company websites and build a benchmark table.

    This is intentionally separate from the main regulated-source benchmark. It
    starts from OFFICIAL_COMPANY_WEBSITES, follows same-host priority pages,
    extracts candidate metric snippets, and optionally asks the selected AI API
    to corroborate whether the snippet supports each candidate.
    """
    import requests
    try:
        from bs4 import BeautifulSoup
    except Exception:
        BeautifulSoup = None
    session = requests.Session()
    session.headers.update({"User-Agent": "UtilityBenchmarkOfficialWebsiteAudit/1.0"})
    rows: list[dict] = []
    for company in companies:
        homepage = OFFICIAL_COMPANY_WEBSITES.get(company)
        if not homepage:
            for metric in metrics:
                rows.append({"company": company, "metric": metric, "metric_label": METRICS.get(metric, {}).get("label", metric), "value": None, "unit": METRICS.get(metric, {}).get("unit", ""), "source_url": "", "status": "no official website configured", "snippet": ""})
            continue
        try:
            resp = session.get(homepage, timeout=timeout)
            resp.raise_for_status()
            homepage_html = resp.text
        except Exception as exc:
            for metric in metrics:
                rows.append({"company": company, "metric": metric, "metric_label": METRICS.get(metric, {}).get("label", metric), "value": None, "unit": METRICS.get(metric, {}).get("unit", ""), "source_url": homepage, "status": f"homepage fetch failed: {exc}", "snippet": ""})
            continue
        pages = _candidate_pages(homepage, homepage_html, metrics, max_pages=max_pages_per_company)
        page_texts: list[tuple[str,str,str]] = []
        for url in pages:
            try:
                rr = resp if url == homepage else session.get(url, timeout=timeout)
                if rr.status_code >= 400:
                    continue
                html = rr.text
                title = ""
                if BeautifulSoup is not None:
                    soup = BeautifulSoup(html, "html.parser")
                    for tag in soup(["script", "style", "noscript"]):
                        tag.decompose()
                    title = soup.title.get_text(" ", strip=True) if soup.title else ""
                    text = _clean_text(soup.get_text(" ", strip=True))
                else:
                    text = _clean_text(html)
                page_texts.append((url, title, text))
            except Exception:
                continue
        for metric in metrics:
            best = None
            for url, title, text in page_texts:
                value, snippet, term = _extract_metric_evidence(text, metric)
                if value is not None:
                    best = (value, snippet, term, url, title)
                    break
            if best:
                value, snippet, term, url, title = best
                status = "candidate extracted from official website"
            else:
                value, snippet, term, url, title = None, "", "", homepage, ""
                status = "not found on scraped official pages"
            rows.append({
                "company": company,
                "metric": metric,
                "metric_label": METRICS.get(metric, {}).get("label", metric),
                "value": value,
                "unit": METRICS.get(metric, {}).get("unit", ""),
                "official_website": homepage,
                "source_url": url,
                "page_title": title,
                "matched_term": term,
                "status": status,
                "snippet": snippet,
                "ai_corroboration_status": "not_run",
                "ai_corroboration_reason": "",
            })
    return _ai_corroborate_website_rows(rows, provider)
