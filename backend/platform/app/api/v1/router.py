from fastapi import APIRouter

from app.api.v1.endpoints import (
    analysis,
    auth,
    comparison,
    coverage,
    exports,
    gaps,
    health,
    integrations,
    jira,
    jobs,
    projects,
    repositories,
    requirements,
    sources,
    test_cases,
    traceability,
    training,
)

router = APIRouter()
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(projects.router)
router.include_router(sources.router)
router.include_router(jobs.router)
router.include_router(repositories.router)
router.include_router(analysis.router)
router.include_router(requirements.router)
router.include_router(jira.router)
router.include_router(comparison.router)
router.include_router(test_cases.router)
router.include_router(traceability.router)
router.include_router(coverage.router)
router.include_router(exports.router)
router.include_router(gaps.router)
router.include_router(training.router)
router.include_router(integrations.router)
