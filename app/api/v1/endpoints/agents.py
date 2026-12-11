from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, StringConstraints
from starlette.concurrency import run_in_threadpool

from app.agents.contracts import OrderId
from app.core.security import verify_api_key
from app.utils.pii_masker import mask_pii_data


router = APIRouter()
CurrentUser = Annotated[dict, Depends(verify_api_key)]


class StartRun(BaseModel):
    order_id: OrderId
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ApprovalDecision(BaseModel):
    decision: Literal["approve", "reject"]


def agent_runs(request: Request):
    runs = request.app.state.agent_runs
    if runs is None:
        raise HTTPException(503, "Agent workflows are disabled")
    return runs


@router.post("/runs", status_code=202)
async def start_run(
    request: Request,
    body: StartRun,
    user: CurrentUser,
    idempotency_key: Annotated[UUID | None, Header()] = None,
):
    runs = agent_runs(request)
    prompt = await run_in_threadpool(mask_pii_data, body.prompt)
    run = await runs.start(str(user["_id"]), body.order_id, prompt, idempotency_key)
    if run is None:
        raise HTTPException(409, "Idempotency-Key already used with a different request")
    return run


@router.get("/runs/{run_id}")
async def get_run(request: Request, run_id: UUID, user: CurrentUser):
    run = await agent_runs(request).get(str(user["_id"]), run_id)
    if run is None:
        raise HTTPException(404, "Agent run not found")
    return run


@router.post("/runs/{run_id}/approvals/{approval_id}", status_code=202)
async def decide_approval(
    request: Request, run_id: UUID, approval_id: str, body: ApprovalDecision, user: CurrentUser,
):
    runs = agent_runs(request)
    owner = str(user["_id"])
    run = await runs.decide(owner, run_id, approval_id, body.decision)
    if run is not None:
        return run

    run = await runs.get(owner, run_id)
    if run is None:
        raise HTTPException(404, "Agent run not found")
    if (run["approval"] or {}).get("id") == approval_id and run["decision"] == body.decision:
        return run
    raise HTTPException(409, "Approval is no longer pending for this decision")
