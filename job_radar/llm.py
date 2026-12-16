"""Second opinion from an LLM: one batched request rates every shortlisted job against the profile.

Any OpenAI-compatible API works. Without LLM_API_KEY, or if the call fails, the caller
falls back to keyword scores, so the digest still goes out. LLM_PROFILE, when set, replaces
[profile].summary, so details you'd rather not commit can live in a secret.
"""

import asyncio
import json
import logging
import os
import re

import httpx
from pydantic import BaseModel, Field, field_validator

from .config import Config, LlmConfig
from .models import Candidate

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You screen job postings for one candidate.

Candidate:
{profile}

Rate each job's fit from 0 to 10: 8-10 strong match on stack, level and location; 5-7 worth applying; 0-4 skip.
Give 0-2 when the job needs relocation, a location or work permit the candidate lacks, a language they don't speak, \
a main stack outside JavaScript/TypeScript, 4 or more years of experience, or a work format the rules below rule out.
Give at most 4 when the title says Senior, Lead or Staff ("Middle/Senior" is fine), the main backend is Python or Go, \
or the frontend is React Native, Angular or Vue.
Work format: fully remote. Jobs marked "track": "cyprus" or "bridge" are in Cyprus, where the candidate lives: \
on-site or hybrid is fine near their home (see Candidate), anywhere else in Cyprus only fully remote. \
"format", when given, is the work format the board states.
"track": "bridge" marks an entry-level job outside development that the candidate would take for income and \
local work experience while looking for a developer job. The stack and title rules above don't apply to it. \
Rate it on how realistic it is to get without experience in that role (0-3 when it asks for more than 2 years \
of it, a degree they don't have or a licence other than a category B driving licence) and how much of their \
background it uses: IT-adjacent work such as technical support, QA, CRM or tech recruiting first, then compliance, \
legal and office work. Shift work and part-time are fine. Its "reason" names what in their background fits.
"gig": true marks paid-per-task side work such as AI training: rate it on skills alone.
"level" and "years", when given, are the seniority and the years of experience the board states.
"reason": in {language}, at most 15 words, the deciding factor.
Reply with JSON only: {{"jobs": [{{"id": "<id>", "fit": <0-10>, "reason": "<text>"}}]}} with one entry per job."""

# Where postings usually list what they need; the opening lines are mostly about the company.
_REQUIREMENTS = re.compile(
    r"requirements|qualifications|you have|you'll need|you will need|what we.re looking for|must have|skills|"
    r"ideal candidate|your profile|what you(?:.?ll)? bring|who you are|about you\b|"
    r"вимоги|навички|що для нас важливо|очікуємо|очікуван|"  # Ukrainian
    r"требования|навыки|что для нас важно|ожидаем|ожидани|"  # Russian
    r"anforderungen|dein profil|ihr profil|bringst du mit|mitbring|"  # German
    r"απαιτ[ηή]σεις|προσ[οό]ντα",  # Greek, as Cyprus boards write it
    re.IGNORECASE,
)


class Verdict(BaseModel):
    id: str
    fit: int = Field(ge=0, le=10)
    reason: str = ""

    @field_validator("fit", mode="before")
    @classmethod
    def _round(cls, value: object) -> int:
        # Models sometimes answer 7.5 or "8".
        return max(0, min(10, round(float(value))))


class Verdicts(BaseModel):
    jobs: list[Verdict]


def excerpt(text: str, limit: int) -> str:
    """The start of a posting plus its requirements, within `limit` characters."""
    if len(text) <= limit:
        return text
    head = limit // 3
    match = _REQUIREMENTS.search(text, head)
    if not match:
        return text[:limit]
    return f"{text[:head]} … {text[match.start():match.start() + limit - head]}"


def text_per_job(jobs: int, cfg: LlmConfig) -> int:
    """Posting text each job gets: a full request's budget (max_jobs × description_chars) shared among
    the jobs actually sent, so a short shortlist reads more of every posting for the same tokens."""
    shared = cfg.max_jobs * cfg.description_chars // max(jobs, 1)
    return max(cfg.description_chars, min(cfg.max_description_chars, shared))


def _job_entry(job_id: str, cand: Candidate, chars: int) -> dict:
    job = cand.job
    entry: dict = {
        "id": job_id,
        "title": job.title,
        "company": job.company,
        "location": job.location[:120],
        "type": job.employment,
        "salary": job.salary,
    }
    extras = {  # only what the board actually says, to save tokens
        "track": "bridge" if cand.bridge else job.track if job.track != "remote" else None,
        "gig": True if cand.gig else None,
        "format": job.work_mode or None,
        "level": job.level or None,
        "years": job.min_years,
    }
    entry |= {key: value for key, value in extras.items() if value is not None}
    entry["text"] = excerpt(job.description, chars)
    return entry


async def rank(client: httpx.AsyncClient, shortlist: list[Candidate], cfg: Config) -> dict[str, Verdict] | None:
    """Verdicts keyed by job key; None when the LLM is off or failed."""
    api_key = os.environ.get("LLM_API_KEY")
    if not api_key:
        return None
    if not shortlist:
        return {}
    by_id = {f"j{i}": cand for i, cand in enumerate(shortlist, 1)}  # short ids save tokens
    chars = text_per_job(len(by_id), cfg.llm)
    jobs = [_job_entry(job_id, cand, chars) for job_id, cand in by_id.items()]
    profile = os.environ.get("LLM_PROFILE") or cfg.profile.summary
    system = SYSTEM_PROMPT.format(profile=profile.strip(), language=cfg.profile.reason_language)
    body: dict = {
        "model": cfg.llm.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(jobs, ensure_ascii=False)},
        ],
        "response_format": {"type": "json_object"},
        "max_completion_tokens": cfg.llm.max_completion_tokens,
    }
    if cfg.llm.reasoning_effort:
        body["reasoning_effort"] = cfg.llm.reasoning_effort
    try:
        content = await _complete(client, cfg.llm.base_url, api_key, body)
        verdicts = Verdicts.model_validate_json(content)
    except httpx.HTTPStatusError as exc:
        log.warning("LLM ranking skipped: HTTP %s %s", exc.response.status_code, exc.response.text[:300])
        return None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
        log.warning("LLM ranking skipped: %s: %s", type(exc).__name__, str(exc)[:300])
        return None
    return {by_id[v.id].job.key: v for v in verdicts.jobs if v.id in by_id}


async def _complete(client: httpx.AsyncClient, base_url: str, api_key: str, body: dict) -> str:
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}"}
    resp = await client.post(url, json=body, headers=headers, timeout=90)
    if resp.status_code == 429 and (wait := _retry_after(resp)) is not None and wait <= 30:
        log.info("LLM rate-limited, retrying in %.0fs", wait)
        await asyncio.sleep(wait)
        resp = await client.post(url, json=body, headers=headers, timeout=90)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def _retry_after(resp: httpx.Response) -> float | None:
    try:
        return float(resp.headers.get("retry-after", ""))
    except ValueError:
        return None


def apply(
    shortlist: list[Candidate], verdicts: dict[str, Verdict], min_fit: int
) -> tuple[list[Candidate], list[Candidate]]:
    """Attach verdicts and split the shortlist into kept (best first) and dismissed.

    A job that passes on its own gets its keyword fit_bonus (e.g. Stripe, MCP); each warning
    (e.g. a recruiter who rarely replies) takes a point off, which can drop it below min_fit.
    """
    kept: list[Candidate] = []
    dismissed: list[Candidate] = []
    for cand in shortlist:
        verdict = verdicts.get(cand.job.key)
        if verdict:
            fit = verdict.fit + (cand.fit_bonus if verdict.fit >= min_fit else 0) - len(cand.warnings)
            cand.fit, cand.reason = max(0, min(10, fit)), verdict.reason
        if cand.fit is not None and cand.fit < min_fit:
            dismissed.append(cand)
        else:
            kept.append(cand)  # a job the model skipped stays in, ranked last
    kept.sort(key=lambda c: (c.fit if c.fit is not None else -1, c.score), reverse=True)
    return kept, dismissed
