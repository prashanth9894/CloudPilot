"""Phase 11 deterministic capacity and cost recommendations (no paid AI service)."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix="/api/v1", tags=["Recommendations"])

RULES_VERSION = "2026-12-v1"
PRICING_INR_PER_HOUR = {
    (0.25, 512): 1.25,
    (0.5, 1024): 2.50,
    (1.0, 2048): 5.00,
    (2.0, 4096): 10.00,
}
TIERS: list[tuple[float, int]] = [(0.25, 512), (0.5, 1024), (1.0, 2048), (2.0, 4096)]


class RecommendationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workload: Literal["static", "api", "ssr", "worker", "custom"]
    monthly_hours: int = Field(default=720, ge=1, le=744)
    budget_inr: float = Field(default=1000, ge=0, le=1_000_000, allow_inf_nan=False)
    region: str = Field(default="ap-south-1", min_length=2, max_length=32)
    observed_cpu_pct: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    observed_memory_pct: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)


class RecommendationResponse(BaseModel):
    rules_version: str
    workload: str
    region: str
    cpu: float
    memory_mib: int
    estimated_hours: int
    hourly_inr: float
    estimated_cost_inr: float
    over_budget: bool
    rationale: str
    assumptions: list[str]
    warnings: list[str]


def compute_recommendation(body: RecommendationRequest) -> RecommendationResponse:
    base_index = {
        "static": 0,
        "api": 0,
        "ssr": 1,
        "worker": 1,
        "custom": 1,
    }[body.workload]
    warnings: list[str] = []
    rationale_parts = [f"Base tier for '{body.workload}' workload."]

    if body.observed_cpu_pct is None or body.observed_memory_pct is None:
        warnings.append("Missing telemetry; recommendation uses baseline defaults only.")
    else:
        if body.observed_cpu_pct >= 75 or body.observed_memory_pct >= 80:
            if base_index < len(TIERS) - 1:
                base_index += 1
                rationale_parts.append("Scaled up one tier due to high observed utilization.")
            else:
                warnings.append("Already at maximum local planning tier despite high utilization.")
        elif body.observed_cpu_pct <= 20 and body.observed_memory_pct <= 35 and base_index > 0:
            base_index -= 1
            rationale_parts.append("Scaled down one tier due to low observed utilization.")
        else:
            rationale_parts.append("Observed utilization fits within the selected tier.")

    cpu, memory_mib = TIERS[base_index]
    hourly = PRICING_INR_PER_HOUR[(cpu, memory_mib)]
    cost = round(hourly * body.monthly_hours, 2)
    over_budget = cost > body.budget_inr
    if over_budget:
        warnings.append(f"Estimated INR {cost:.2f} exceeds budget INR {body.budget_inr:.2f}.")
    return RecommendationResponse(
        rules_version=RULES_VERSION,
        workload=body.workload,
        region=body.region,
        cpu=cpu,
        memory_mib=memory_mib,
        estimated_hours=body.monthly_hours,
        hourly_inr=hourly,
        estimated_cost_inr=cost,
        over_budget=over_budget,
        rationale=" ".join(rationale_parts),
        assumptions=[
            "Planning estimate only; not a live AWS quote.",
            f"Uses static tier pricing table ({RULES_VERSION}) in {body.region}.",
            "Excludes NAT, load balancer, data transfer, storage, and tax.",
        ],
        warnings=warnings,
    )


@router.post("/recommend", response_model=RecommendationResponse)
def recommend(body: RecommendationRequest) -> RecommendationResponse:
    return compute_recommendation(body)
