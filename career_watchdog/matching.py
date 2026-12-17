"""根据求职画像和岗位信息计算匹配度。"""

from typing import Self

from pydantic import Field, model_validator

from .settings import Input, Settings

WEIGHTS = {
    "role": 30,
    "location": 20,
    "experience": 20,
    "organization": 10,
    "industry": 10,
    "salary": 10,
    "skill": 10,
}
LABELS = dict(zip(WEIGHTS, ["职位", "地点", "经验", "组织", "行业", "薪资", "技能"], strict=True))


class Profile(Input):
    name: str = Field(min_length=1, max_length=60)
    skills: list[str] = []
    experience_months: int | None = Field(default=None, ge=0, le=1200)
    education: str = ""
    projects: list[str] = []
    roles: list[str] = []
    locations: list[str] = []
    organizations: list[str] = []
    industries: list[str] = []
    skill_targets: list[str] = []
    max_required_months: int | None = Field(default=None, ge=0, le=1200)
    min_monthly_cny: int | None = Field(default=None, ge=0, le=100000000)
    exclude_keywords: list[str] = []
    required_dimensions: list[str] = []
    strict_unknown: bool = False
    weights: dict[str, int] = WEIGHTS
    role_aliases: dict[str, list[str]] = {"后端开发": ["后台开发"]}
    evidence: list[str] = []

    @model_validator(mode="after")
    def validate_weights(self) -> Self:
        if (
            set(self.weights) - WEIGHTS.keys()
            or set(self.required_dimensions) - WEIGHTS.keys()
            or any(not 0 <= x <= 1000 for x in self.weights.values())
        ):
            raise ValueError("评分设置无效")
        return self


def hit(terms: list[str], actual: str) -> float | None:
    if not actual:
        return None
    return float(any(t and t.casefold() in actual.casefold() for t in terms))


def evaluate(job: dict, profile: Profile | None, settings: Settings) -> dict:
    p = profile or Profile(name="未设置")
    exp = job["experience"]
    salary = job["salary"]
    roles = [alias for r in p.roles for alias in [r, *p.role_aliases.get(r, [])]]
    place = " / ".join((v.get("province") or "") + v["raw"] for v in job["locations"])
    team = " / ".join(
        filter(None, (job.get(k) for k in ("company", "group", "department", "team")))
    )
    title = " ".join(filter(None, [job["title"], job.get("category")]))
    details = " ".join(
        filter(None, [title, team, place, job.get("responsibilities"), job.get("requirements")])
    )
    exp_match = None
    if exp["state"] == "unlimited":
        exp_match = 1
    elif (
        exp["state"] == "range"
        and exp["min_months"] is not None
        and p.max_required_months is not None
    ):
        exp_match = int(exp["min_months"] <= p.max_required_months)
    salary_match = None
    if (
        p.min_monthly_cny is not None
        and salary["state"] == "range"
        and salary["min_minor"] is not None
        and (salary["period"], salary["currency"], salary["tax_basis"]) == ("month", "CNY", "gross")
    ):
        salary_match = int(salary["min_minor"] >= 100 * p.min_monthly_cny)
    targets = p.skill_targets
    stack = " ".join(job.get("skills", [])) + " " + (job.get("requirements") or "")
    found = [s for s in targets if hit([s], stack.strip())]
    skill_ratio = len(found) / len(targets) if targets and stack.strip() else None
    org_match = any(
        all(hit([part.strip()], team) for part in org.split("/")) for org in p.organizations
    )
    checks = {
        "role": (p.roles, title, hit(roles, title)),
        "location": (p.locations, place, hit(p.locations, place)),
        "experience": (p.max_required_months, " / ".join(exp["raw"]), exp_match),
        "organization": (p.organizations, team, int(org_match) if team else None),
        "industry": (
            p.industries,
            job.get("industry"),
            hit(p.industries, job.get("industry") or ""),
        ),
        "salary": (p.min_monthly_cny, salary.get("raw"), salary_match),
        "skill": (targets, "、".join(found) or "未提及", skill_ratio),
    }
    reasons = [f"排除词 · {x}" for x in p.exclude_keywords if hit([x], details)]
    pending = job["detail_state"] != "complete" or exp["state"] == "conflict"
    total = earned = 0
    rows = []
    for key, (want, actual, value) in checks.items():
        if want is None or want == []:
            continue
        required = key in p.required_dimensions
        if required and value is None:
            pending = True
        if required and (value is None and p.strict_unknown or value is not None and value < 1):
            reasons.append(LABELS[key] + "不符合必选条件")
        weight = p.weights.get(key, WEIGHTS[key])
        points = weight * (value or 0)
        total += weight
        earned += points
        rows.append(
            dict(
                label=LABELS[key],
                want=want,
                actual=actual or "未披露",
                points=round(points, 2),
                weight=weight,
                unknown=value is None,
            )
        )
    score = int(100 * earned / total + 0.5) if total else None
    if score is not None and score < settings.digest_min_score:
        reasons.append("低于推送底线")
    tier = (
        "excluded"
        if reasons
        else "solo"
        if score is not None and score >= settings.solo_min_score and not pending
        else "digest"
    )
    return dict(
        score=score,
        tier=tier,
        rows=rows,
        reasons=reasons,
        pending=pending,
        profile=p.name,
        rule_version=1,
    )


def best_match(job: dict, targets: list[tuple[str, int, Profile]], settings: Settings) -> dict:
    """分别评分，优先选取未排除的最高分，岗位仅通知一次。"""
    if not targets:
        return evaluate(job, None, settings)
    choices = []
    for pid, version, profile in targets:
        result = evaluate(job, profile, settings)
        choices.append(dict(result, profile_id=pid, version=version))
    return max(
        choices,
        key=lambda r: (
            r["tier"] != "excluded",
            r["score"] if r["score"] is not None else -1,
            r["tier"] == "solo",
        ),
    )


def display_match(row: dict, targets: list[tuple[str, int, Profile]], settings: Settings) -> dict:
    """按当前筛选重新计分，仅在岗位和画像版本相同时复用原有分析。"""
    result = best_match(row["payload"], targets, settings)
    prior = row.get("result") or {}
    if (
        prior.get("analysis")
        and row.get("matched_revision") == row["revision"]
        and all(result.get(k) == prior.get(k) for k in ("profile_id", "version"))
    ):
        result["analysis"] = prior["analysis"]
    return result


def union_profile(profiles: list[Profile]) -> Profile | None:
    """合并正向意向和较宽的数值范围，排除词及必选项留给独立评分。"""
    if not profiles:
        return None

    def terms(field: str) -> list[str]:
        return list(dict.fromkeys(t for p in profiles for t in getattr(p, field) if t))

    roles = list(
        dict.fromkeys(
            alias
            for p in profiles
            for role in p.roles
            for alias in [role, *p.role_aliases.get(role, [])]
        )
    )
    return Profile(
        name="本轮意向",
        roles=roles,
        role_aliases={},
        locations=terms("locations"),
        organizations=terms("organizations"),
        industries=terms("industries"),
        skill_targets=list(dict.fromkeys(terms("skill_targets") + terms("skills"))),
        max_required_months=max(
            (p.max_required_months for p in profiles if p.max_required_months is not None),
            default=None,
        ),
        min_monthly_cny=min(
            (p.min_monthly_cny for p in profiles if p.min_monthly_cny is not None), default=None
        ),
    )
