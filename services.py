from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Iterable
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

TIMEOUT = 20
USER_AGENT = 'Mozilla/5.0 (compatible; JobMatchMVP/1.0; +https://example.com)'


@dataclass
class JobResult:
    title: str
    company: str
    location: str
    work_mode: str
    category: str
    summary: str
    source: str
    source_url: str
    apply_url: str
    posted_at: str
    posted_days_ago: int | None
    age_flag: str
    age_note: str
    personalized_score: int
    match_reasons: list[str]


def _request_json(url: str, params: dict | None = None):
    response = requests.get(url, params=params, timeout=TIMEOUT, headers={'User-Agent': USER_AGENT})
    response.raise_for_status()
    return response.json()


def _request_text(url: str) -> str:
    response = requests.get(url, timeout=TIMEOUT, headers={'User-Agent': USER_AGENT})
    response.raise_for_status()
    return response.text


def _parse_iso_date(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    if not value:
        return None
    try:
        if value.endswith('Z'):
            value = value[:-1] + '+00:00'
        return datetime.fromisoformat(value)
    except ValueError:
        pass
    patterns = [
        '%Y-%m-%d',
        '%Y-%m-%dT%H:%M:%S.%f%z',
        '%Y-%m-%dT%H:%M:%S%z',
        '%Y-%m-%d %H:%M:%S',
    ]
    for pattern in patterns:
        try:
            return datetime.strptime(value, pattern)
        except ValueError:
            continue
    return None


def _days_ago(date_value: str | None) -> int | None:
    dt = _parse_iso_date(date_value)
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    delta = now - dt.astimezone(timezone.utc)
    return max(delta.days, 0)


def _age_flag(days: int | None) -> tuple[str, str]:
    if days is None:
        return 'unknown', 'Source did not expose a reliable posted date.'
    if days < 7:
        return 'green', 'Posted less than 1 week ago.'
    if days <= 21:
        return 'yellow', 'Posted 1 to 3 weeks ago.'
    return 'red', 'Posted more than 3 weeks ago.'


def _guess_work_mode(location: str, description: str = '') -> str:
    text = f'{location} {description}'.lower()
    if 'hybrid' in text:
        return 'Hybrid'
    if 'remote' in text or 'work from home' in text:
        return 'Remote'
    return 'Onsite'


def _normalize_category(input_category: str, title: str, team: str = '', description: str = '') -> str:
    category = (input_category or '').strip()
    if category:
        return category
    haystack = ' '.join([title, team, description]).lower()
    mappings = {
        'Accounting': ['accountant', 'accounting', 'accounts payable', 'accounts receivable', 'audit', 'payroll', 'controller', 'bookkeeper', 'tax'],
        'Finance': ['finance', 'financial analyst', 'fp&a', 'treasury', 'investment', 'budget'],
        'Software Engineering': ['software engineer', 'backend', 'frontend', 'full stack', 'developer', 'python', 'java', 'react'],
        'Data': ['data analyst', 'data scientist', 'analytics', 'business intelligence', 'machine learning'],
        'Marketing': ['marketing', 'brand', 'seo', 'content', 'growth'],
        'Sales': ['sales', 'account executive', 'business development'],
        'Operations': ['operations', 'program manager', 'project manager', 'strategy', 'bizops'],
        'HR / Recruiting': ['recruiter', 'talent', 'human resources', 'people partner'],
    }
    for label, keywords in mappings.items():
        if any(keyword in haystack for keyword in keywords):
            return label
    return 'General'


def _snippet(text: str, length: int = 220) -> str:
    text = re.sub(r'\s+', ' ', text or '').strip()
    if len(text) <= length:
        return text
    return text[: length - 1].rstrip() + '…'


def _safe_list(value: str) -> list[str]:
    return [item.strip().lower() for item in (value or '').split(',') if item.strip()]


def _score_job(job: JobResult, profile: dict, filters: dict) -> tuple[int, list[str]]:
    score = 0
    reasons: list[str] = []
    title_blob = f'{job.title} {job.category} {job.summary} {job.location} {job.company}'.lower()

    target_roles = _safe_list(profile.get('target_roles', ''))
    skills = _safe_list(profile.get('skills', ''))
    industries = _safe_list(profile.get('industries', ''))
    include = _safe_list(profile.get('keywords_include', ''))
    exclude = _safe_list(profile.get('keywords_exclude', ''))
    locations = _safe_list(profile.get('preferred_locations', ''))

    for role in target_roles:
        if role in title_blob:
            score += 25
            reasons.append(f'Matches target role: {role}')
    for skill in skills:
        if skill in title_blob:
            score += 10
            reasons.append(f'Matches skill: {skill}')
    for item in industries:
        if item in title_blob:
            score += 6
            reasons.append(f'Matches industry: {item}')
    for item in include:
        if item in title_blob:
            score += 8
            reasons.append(f'Includes preferred keyword: {item}')
    for item in exclude:
        if item in title_blob:
            score -= 30
            reasons.append(f'Contains excluded keyword: {item}')
    for item in locations:
        if item in title_blob:
            score += 8
            reasons.append(f'Matches preferred location: {item}')

    work_modes = _safe_list(profile.get('work_modes', ''))
    if work_modes and job.work_mode.lower() in work_modes:
        score += 8
        reasons.append(f'Matches preferred work mode: {job.work_mode}')

    if filters.get('query') and filters['query'].lower() in title_blob:
        score += 14
        reasons.append('Matches current search query')
    if filters.get('category') and filters['category'].lower() in job.category.lower():
        score += 12
        reasons.append('Matches selected category')
    if filters.get('location') and filters['location'].lower() in job.location.lower():
        score += 8
        reasons.append('Matches selected location')
    if job.age_flag == 'green':
        score += 8
        reasons.append('Fresh posting')
    elif job.age_flag == 'yellow':
        score += 3
    elif job.age_flag == 'red':
        score -= 5

    unique_reasons = []
    seen = set()
    for reason in reasons:
        if reason not in seen:
            seen.add(reason)
            unique_reasons.append(reason)
    return score, unique_reasons[:5]


def search_greenhouse(board_token: str, company_name: str) -> list[JobResult]:
    url = f'https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs'
    data = _request_json(url)
    results = []
    for job in data.get('jobs', []):
        posted_days = _days_ago(job.get('updated_at'))
        age_flag, age_note = _age_flag(posted_days)
        source_url = job.get('absolute_url', '')
        location = (job.get('location') or {}).get('name', '')
        results.append(
            JobResult(
                title=job.get('title', 'Untitled role'),
                company=company_name,
                location=location,
                work_mode=_guess_work_mode(location),
                category=_normalize_category('', job.get('title', ''), description=''),
                summary='Published via Greenhouse.',
                source='Greenhouse',
                source_url=source_url,
                apply_url=source_url,
                posted_at=job.get('updated_at', ''),
                posted_days_ago=posted_days,
                age_flag=age_flag,
                age_note=age_note + ' Greenhouse commonly exposes update timestamps publicly.',
                personalized_score=0,
                match_reasons=[],
            )
        )
    return results


def search_lever(company_handle: str, company_name: str) -> list[JobResult]:
    url = f'https://api.lever.co/v0/postings/{company_handle}?mode=json'
    jobs = _request_json(url)
    results = []
    for job in jobs:
        created_at = job.get('createdAt')
        posted_iso = datetime.fromtimestamp(created_at / 1000, tz=timezone.utc).isoformat() if created_at else ''
        posted_days = _days_ago(posted_iso)
        age_flag, age_note = _age_flag(posted_days)
        location = (job.get('categories') or {}).get('location', '')
        team = (job.get('categories') or {}).get('team', '')
        description_plain = BeautifulSoup(job.get('descriptionPlain') or '', 'html.parser').get_text(' ', strip=True)
        source_url = job.get('hostedUrl', '')
        results.append(
            JobResult(
                title=job.get('text', 'Untitled role'),
                company=company_name,
                location=location,
                work_mode=_guess_work_mode(location, description_plain),
                category=_normalize_category('', job.get('text', ''), team, description_plain),
                summary=_snippet(description_plain or 'Published via Lever.'),
                source='Lever',
                source_url=source_url,
                apply_url=source_url,
                posted_at=posted_iso,
                posted_days_ago=posted_days,
                age_flag=age_flag,
                age_note=age_note,
                personalized_score=0,
                match_reasons=[],
            )
        )
    return results


def search_adzuna(query: str, location: str = '', results_per_page: int = 15) -> list[JobResult]:
    app_id = os.getenv('ADZUNA_APP_ID')
    app_key = os.getenv('ADZUNA_APP_KEY')
    if not app_id or not app_key or not query.strip():
        return []
    params = {
        'app_id': app_id,
        'app_key': app_key,
        'what': query,
        'results_per_page': results_per_page,
        'content-type': 'application/json',
    }
    if location.strip():
        params['where'] = location
    url = 'https://api.adzuna.com/v1/api/jobs/us/search/1'
    data = _request_json(url, params=params)
    results = []
    for job in data.get('results', []):
        posted_days = _days_ago(job.get('created'))
        age_flag, age_note = _age_flag(posted_days)
        title = job.get('title', 'Untitled role')
        description = job.get('description', '')
        company = (job.get('company') or {}).get('display_name', 'Unknown company')
        location_display = (job.get('location') or {}).get('display_name', '')
        source_url = job.get('redirect_url', '')
        results.append(
            JobResult(
                title=title,
                company=company,
                location=location_display,
                work_mode=_guess_work_mode(location_display, description),
                category=_normalize_category('', title, description=description),
                summary=_snippet(description),
                source='Adzuna',
                source_url=source_url,
                apply_url=source_url,
                posted_at=job.get('created', ''),
                posted_days_ago=posted_days,
                age_flag=age_flag,
                age_note=age_note,
                personalized_score=0,
                match_reasons=[],
            )
        )
    return results


def search_company_site(company_name: str, careers_url: str) -> list[JobResult]:
    try:
        html = _request_text(careers_url)
    except Exception:
        return []

    soup = BeautifulSoup(html, 'html.parser')
    results: list[JobResult] = []

    for script in soup.find_all('script', attrs={'type': 'application/ld+json'}):
        text = script.string or script.get_text() or ''
        if 'JobPosting' not in text:
            continue
        matches = re.findall(r'\{.*?"@type"\s*:\s*"JobPosting".*?\}', text, flags=re.DOTALL)
        for match in matches:
            title_match = re.search(r'"title"\s*:\s*"(.*?)"', match)
            url_match = re.search(r'"url"\s*:\s*"(.*?)"', match)
            date_match = re.search(r'"datePosted"\s*:\s*"(.*?)"', match)
            location_match = re.search(r'"jobLocation".*?"addressLocality"\s*:\s*"(.*?)"', match, flags=re.DOTALL)
            title = title_match.group(1) if title_match else 'Untitled role'
            source_url = url_match.group(1) if url_match else careers_url
            posted_at = date_match.group(1) if date_match else ''
            location = location_match.group(1) if location_match else ''
            posted_days = _days_ago(posted_at)
            age_flag, age_note = _age_flag(posted_days)
            results.append(
                JobResult(
                    title=title,
                    company=company_name,
                    location=location,
                    work_mode=_guess_work_mode(location),
                    category=_normalize_category('', title),
                    summary=f'Found directly on {company_name} careers site.',
                    source='Company Site',
                    source_url=source_url,
                    apply_url=source_url,
                    posted_at=posted_at,
                    posted_days_ago=posted_days,
                    age_flag=age_flag,
                    age_note=age_note,
                    personalized_score=0,
                    match_reasons=[],
                )
            )
    if results:
        return results[:20]

    anchors = soup.select('a[href]')
    patterns = ['job', 'career', 'opening', 'position', 'vacancy', 'apply']
    seen = set()
    for anchor in anchors:
        text = anchor.get_text(' ', strip=True)
        href = anchor.get('href', '')
        combined = f'{text} {href}'.lower()
        if not any(pattern in combined for pattern in patterns):
            continue
        if not text or len(text) < 4:
            continue
        full_url = urljoin(careers_url, href)
        key = (text.lower(), full_url)
        if key in seen:
            continue
        seen.add(key)
        results.append(
            JobResult(
                title=text,
                company=company_name,
                location='',
                work_mode='Unknown',
                category=_normalize_category('', text),
                summary=f'Likely role discovered on {company_name} careers page.',
                source='Company Site',
                source_url=full_url,
                apply_url=full_url,
                posted_at='',
                posted_days_ago=None,
                age_flag='unknown',
                age_note='Company page did not expose a reliable posted date.',
                personalized_score=0,
                match_reasons=[],
            )
        )
        if len(results) >= 20:
            break
    return results


def default_sources() -> Iterable[tuple[str, str, str]]:
    return [
        ('greenhouse', 'openai', 'OpenAI'),
        ('greenhouse', 'airbnb', 'Airbnb'),
        ('greenhouse', 'coinbase', 'Coinbase'),
        ('lever', 'netflix', 'Netflix'),
        ('lever', 'figma', 'Figma'),
    ]


def aggregate_jobs(profile: dict, filters: dict, company_targets: list[dict]) -> list[dict]:
    jobs: list[JobResult] = []

    for source_type, token, company in default_sources():
        try:
            if source_type == 'greenhouse':
                jobs.extend(search_greenhouse(token, company))
            elif source_type == 'lever':
                jobs.extend(search_lever(token, company))
        except Exception:
            continue

    query = (filters.get('query') or '').strip()
    location = (filters.get('location') or '').strip()
    try:
        jobs.extend(search_adzuna(query or profile.get('target_roles', ''), location))
    except Exception:
        pass

    for company_target in company_targets[:10]:
        try:
            jobs.extend(search_company_site(company_target['company_name'], company_target['careers_url']))
        except Exception:
            continue

    filtered: list[JobResult] = []
    selected_mode = (filters.get('work_mode') or '').strip().lower()
    selected_category = (filters.get('category') or '').strip().lower()
    q = query.lower()
    location_q = location.lower()

    for job in jobs:
        haystack = ' '.join([job.title, job.company, job.location, job.category, job.summary]).lower()
        if q and q not in haystack:
            continue
        if selected_category and selected_category not in job.category.lower():
            continue
        if location_q and location_q not in job.location.lower():
            continue
        if selected_mode and selected_mode != 'any' and selected_mode != job.work_mode.lower():
            continue
        filtered.append(job)

    deduped: dict[tuple[str, str, str], JobResult] = {}
    for job in filtered:
        key = (job.company.lower(), job.title.lower(), job.apply_url.lower())
        if key not in deduped:
            deduped[key] = job

    final_jobs = list(deduped.values())
    for job in final_jobs:
        score, reasons = _score_job(job, profile, filters)
        job.personalized_score = score
        job.match_reasons = reasons

    final_jobs.sort(key=lambda item: (item.personalized_score, 0 if item.age_flag == 'green' else 1 if item.age_flag == 'yellow' else 2), reverse=True)
    return [asdict(job) for job in final_jobs[:120]]
