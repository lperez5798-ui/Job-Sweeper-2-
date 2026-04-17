from __future__ import annotations

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .db import ensure_db, get_conn
from .services import aggregate_jobs

app = FastAPI(title='JobMatch MVP')
app.mount('/static', StaticFiles(directory='app/static'), name='static')
templates = Jinja2Templates(directory='app/templates')


@app.on_event('startup')
def startup() -> None:
    ensure_db()


def get_profile() -> dict:
    with get_conn() as conn:
        row = conn.execute('SELECT * FROM profile WHERE id = 1').fetchone()
        return dict(row) if row else {}


def get_applications() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute('SELECT * FROM applications ORDER BY created_at DESC').fetchall()
        return [dict(row) for row in rows]


def get_company_targets() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute('SELECT * FROM company_targets ORDER BY created_at DESC').fetchall()
        return [dict(row) for row in rows]


@app.get('/', response_class=HTMLResponse)
def home(
    request: Request,
    query: str = '',
    category: str = '',
    location: str = '',
    work_mode: str = 'any',
):
    profile = get_profile()
    company_targets = get_company_targets()
    filters = {'query': query, 'category': category, 'location': location, 'work_mode': work_mode}
    jobs = aggregate_jobs(profile, filters, company_targets)
    return templates.TemplateResponse(
        'index.html',
        {
            'request': request,
            'profile': profile,
            'jobs': jobs,
            'applications': get_applications(),
            'company_targets': company_targets,
            'filters': filters,
        },
    )


@app.post('/profile')
def save_profile(
    full_name: str = Form(''),
    target_roles: str = Form(''),
    skills: str = Form(''),
    years_experience: str = Form(''),
    preferred_locations: str = Form(''),
    work_modes: str = Form(''),
    industries: str = Form(''),
    salary_target: str = Form(''),
    keywords_include: str = Form(''),
    keywords_exclude: str = Form(''),
):
    with get_conn() as conn:
        conn.execute(
            '''
            UPDATE profile
            SET full_name = ?,
                target_roles = ?,
                skills = ?,
                years_experience = ?,
                preferred_locations = ?,
                work_modes = ?,
                industries = ?,
                salary_target = ?,
                keywords_include = ?,
                keywords_exclude = ?
            WHERE id = 1
            ''',
            (
                full_name,
                target_roles,
                skills,
                years_experience,
                preferred_locations,
                work_modes,
                industries,
                salary_target,
                keywords_include,
                keywords_exclude,
            ),
        )
    return RedirectResponse('/', status_code=303)


@app.post('/company-targets')
def add_company_target(company_name: str = Form(...), careers_url: str = Form(...)):
    with get_conn() as conn:
        conn.execute(
            'INSERT INTO company_targets (company_name, careers_url) VALUES (?, ?)',
            (company_name.strip(), careers_url.strip()),
        )
    return RedirectResponse('/', status_code=303)


@app.post('/applications')
def add_application(
    title: str = Form(...),
    company: str = Form(...),
    location: str = Form(''),
    source: str = Form(''),
    source_url: str = Form(''),
    apply_url: str = Form(''),
    status: str = Form('Interested'),
    notes: str = Form(''),
    applied_on: str = Form(''),
):
    with get_conn() as conn:
        conn.execute(
            '''
            INSERT INTO applications (title, company, location, source, source_url, apply_url, status, notes, applied_on)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (title, company, location, source, source_url, apply_url, status, notes, applied_on),
        )
    return RedirectResponse('/', status_code=303)


@app.post('/applications/{application_id}/status')
def update_application_status(application_id: int, status: str = Form(...)):
    with get_conn() as conn:
        conn.execute('UPDATE applications SET status = ? WHERE id = ?', (status, application_id))
    return RedirectResponse('/', status_code=303)
