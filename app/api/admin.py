import csv
import io
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.database import get_db
from app.core.deps import require_system_admin
from app.core.json_utils import json_loads
from app.core.models import (
    ArbitrationPrepOutput,
    ArbitrationPrepRun,
    AuditEvent,
    ContractReviewOutput,
    ContractReviewRun,
    DraftRun,
    LitigationPrepOutput,
    LitigationPrepRun,
    MediationPrepOutput,
    MediationPrepRun,
    NegotiationPrepOutput,
    NegotiationPrepRun,
    SessionToken,
    TranslationRun,
    User,
    Workspace,
    WorkspaceMember,
    utcnow,
)
from app.core.security import hash_password
from app.core.validation import normalize_email, validate_choice

router = APIRouter(prefix="/admin", tags=["admin"])


class AdminUserIn(BaseModel):
    username: str = Field(min_length=3, max_length=100)
    display_name: str = Field(min_length=1)
    password: str = Field(min_length=8)
    email: str | None = None
    is_system_admin: bool = False
    is_active: bool = True
    workspace_id: str | None = None
    workspace_role: str = "member"


class AdminUserUpdateIn(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=100)
    display_name: str | None = Field(default=None, min_length=1)
    email: str | None = None
    is_system_admin: bool | None = None
    is_active: bool | None = None
    must_change_credentials: bool | None = None


class PasswordResetIn(BaseModel):
    password: str = Field(min_length=8)
    must_change_credentials: bool = False


class MembershipIn(BaseModel):
    workspace_id: str
    role: str = "member"


def _normalize_username(value: str) -> str:
    return value.strip().lower()


def _validate_role(role: str) -> str:
    return validate_choice(role, {"admin", "member"}, "workspace role")


def _format_user(user: User, memberships: list[WorkspaceMember] | None = None, workspaces: dict[str, Workspace] | None = None) -> dict:
    workspaces = workspaces or {}
    return {
        "id": user.id,
        "username": user.username or user.email,
        "email": user.email,
        "display_name": user.display_name,
        "is_active": user.is_active,
        "is_system_admin": user.is_system_admin,
        "must_change_credentials": user.must_change_credentials,
        "created_at": user.created_at.isoformat(),
        "updated_at": user.updated_at.isoformat(),
        "memberships": [
            {
                "id": membership.id,
                "workspace_id": membership.workspace_id,
                "workspace_name": workspaces.get(membership.workspace_id).name if workspaces.get(membership.workspace_id) else membership.workspace_id,
                "role": membership.role,
                "created_at": membership.created_at.isoformat(),
            }
            for membership in (memberships or [])
        ],
    }


def _activity_category(action: str) -> str:
    if action.startswith("contract_review"):
        return "contract_review"
    return action.split(".", 1)[0] if action else "activity"


def _activity_summary(event: AuditEvent) -> str:
    labels = {
        "auth.login": "User signed in",
        "auth.logout": "User signed out",
        "chat.create": "Chat created",
        "chat.message.create": "Chat message sent",
        "draft.run.create": "Draft generated",
        "contract_review_standalone.run": "Contract review run",
        "translation.run.create": "Translation run",
        "document.register": "Document registered",
        "admin.activity.export": "Activity export downloaded",
    }
    return labels.get(event.action, event.action.replace("_", " ").replace(".", " ").title())


def _format_activity_event(event: AuditEvent, actor: User | None = None, workspace: Workspace | None = None) -> dict:
    return {
        "id": event.id,
        "created_at": event.created_at.isoformat(),
        "user_id": event.user_id,
        "user": {
            "id": actor.id,
            "display_name": actor.display_name,
            "email": actor.email,
            "username": actor.username,
        } if actor else None,
        "workspace_id": event.workspace_id,
        "workspace": {
            "id": workspace.id,
            "name": workspace.name,
            "slug": workspace.slug,
        } if workspace else None,
        "category": _activity_category(event.action),
        "action": event.action,
        "resource_type": event.resource_type,
        "resource_id": event.resource_id,
        "summary": _activity_summary(event),
        "metadata": json_loads(event.metadata_json, {}),
    }


def _usage_number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _usage_int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _usage_model(provider: str | None, model: str | None, usage: dict) -> tuple[str | None, str | None]:
    providers = usage.get("providers") if isinstance(usage.get("providers"), list) else []
    models = usage.get("models") if isinstance(usage.get("models"), list) else []
    return (providers[0] if providers else provider, models[0] if models else model)


def _format_consumption_row(
    *,
    run_id: str,
    workflow: str,
    title: str,
    status_value: str,
    created_at,
    completed_at,
    actor: User | None,
    workspace: Workspace | None,
    provider: str | None,
    model: str | None,
    usage: dict,
    exact_cost: bool,
) -> dict:
    cost = _usage_number(usage.get("cost"))
    prompt_tokens = _usage_int(usage.get("prompt_tokens"))
    completion_tokens = _usage_int(usage.get("completion_tokens"))
    total_tokens = _usage_int(usage.get("total_tokens")) or prompt_tokens + completion_tokens
    resolved_provider, resolved_model = _usage_model(provider, model, usage)
    return {
        "id": f"{workflow}:{run_id}",
        "run_id": run_id,
        "workflow": workflow,
        "title": title,
        "status": status_value,
        "provider": resolved_provider,
        "model": resolved_model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "cost": cost,
        "currency": usage.get("currency") or "USD",
        "exact_cost": bool(exact_cost and cost is not None),
        "usage_source": "provider" if exact_cost and cost is not None else ("estimated_tokens" if total_tokens else "untracked"),
        "calls": _usage_int(usage.get("calls")),
        "created_at": created_at.isoformat() if created_at else None,
        "completed_at": completed_at.isoformat() if completed_at else None,
        "user": {
            "id": actor.id,
            "display_name": actor.display_name,
            "email": actor.email,
            "username": actor.username,
        } if actor else None,
        "workspace": {
            "id": workspace.id,
            "name": workspace.name,
            "slug": workspace.slug,
        } if workspace else None,
    }


def _append_output_usage_rows(
    db: Session,
    rows: list[dict],
    *,
    run_model,
    output_model,
    workflow: str,
    user_id: str | None,
    workspace_id: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
) -> None:
    query = (
        select(run_model, output_model, User, Workspace)
        .join(output_model, output_model.run_id == run_model.id)
        .outerjoin(User, User.id == run_model.created_by_user_id)
        .outerjoin(Workspace, Workspace.id == run_model.workspace_id)
    )
    if user_id:
        query = query.where(run_model.created_by_user_id == user_id)
    if workspace_id:
        query = query.where(run_model.workspace_id == workspace_id)
    if date_from:
        query = query.where(run_model.created_at >= date_from)
    if date_to:
        query = query.where(run_model.created_at <= date_to)
    for run, output, actor, workspace_row in db.execute(query).all():
        metadata = json_loads(output.metadata_json, {})
        usage = metadata.get("usage") if isinstance(metadata.get("usage"), dict) else {}
        rows.append(
            _format_consumption_row(
                run_id=run.id,
                workflow=workflow,
                title=run.title,
                status_value=run.status,
                created_at=run.created_at,
                completed_at=run.completed_at,
                actor=actor,
                workspace=workspace_row,
                provider=metadata.get("provider"),
                model=metadata.get("model"),
                usage=usage,
                exact_cost=bool(usage.get("has_cost")),
            )
        )


def _matches_consumption_search(row: dict, search: str | None) -> bool:
    if not search:
        return True
    term = search.strip().lower()
    haystack = " ".join(
        str(value or "")
        for value in [
            row.get("workflow"),
            row.get("title"),
            row.get("provider"),
            row.get("model"),
            row.get("status"),
            row.get("user", {}).get("display_name") if row.get("user") else "",
            row.get("user", {}).get("email") if row.get("user") else "",
            row.get("workspace", {}).get("name") if row.get("workspace") else "",
        ]
    ).lower()
    return term in haystack


def _activity_query(
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    category: str | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: str | None = None,
):
    query = (
        select(AuditEvent, User, Workspace)
        .outerjoin(User, User.id == AuditEvent.user_id)
        .outerjoin(Workspace, Workspace.id == AuditEvent.workspace_id)
    )
    if user_id:
        query = query.where(AuditEvent.user_id == user_id)
    if workspace_id:
        query = query.where(AuditEvent.workspace_id == workspace_id)
    if category:
        query = query.where(or_(AuditEvent.action.like(f"{category}.%"), AuditEvent.action.like(f"{category}_%")))
    if action:
        query = query.where(AuditEvent.action == action)
    if resource_type:
        query = query.where(AuditEvent.resource_type == resource_type)
    if date_from:
        query = query.where(AuditEvent.created_at >= date_from)
    if date_to:
        query = query.where(AuditEvent.created_at <= date_to)
    if search:
        term = f"%{search.strip()}%"
        query = query.where(
            or_(
                AuditEvent.action.like(term),
                AuditEvent.resource_type.like(term),
                AuditEvent.resource_id.like(term),
                User.email.like(term),
                User.display_name.like(term),
                User.username.like(term),
                Workspace.name.like(term),
            )
        )
    return query


def _user_lookup(db: Session, user_id: str) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


def _ensure_unique_identity(db: Session, username: str, email: str, user_id: str | None = None) -> None:
    conditions = [
        User.username == username,
        User.email == username,
        User.email == email,
        User.username == email,
    ]
    query = select(User).where(or_(*conditions))
    if user_id:
        query = query.where(User.id != user_id)
    existing = db.execute(
        query
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username or email already exists")


def _ensure_not_last_admin(db: Session, user: User) -> None:
    if not user.is_system_admin:
        return
    admin_count = db.execute(select(func.count(User.id)).where(User.is_system_admin == True, User.is_active == True)).scalar_one()
    if admin_count <= 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot remove the last active system admin")


@router.get("/workspaces")
async def list_admin_workspaces(
    _admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    rows = db.execute(select(Workspace).where(Workspace.deleted_at.is_(None)).order_by(Workspace.name)).scalars().all()
    return {
        "items": [
            {"id": workspace.id, "name": workspace.name, "slug": workspace.slug}
            for workspace in rows
        ]
    }


@router.get("/activity")
async def list_activity(
    user_id: str | None = None,
    workspace_id: str | None = None,
    category: str | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    _admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    base = _activity_query(
        user_id=user_id,
        workspace_id=workspace_id,
        category=category,
        action=action,
        resource_type=resource_type,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(
        base.order_by(AuditEvent.created_at.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    return {
        "items": [_format_activity_event(event, actor, workspace) for event, actor, workspace in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/activity/export.csv")
async def export_activity_csv(
    user_id: str | None = None,
    workspace_id: str | None = None,
    category: str | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: str | None = None,
    admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    base = _activity_query(
        user_id=user_id,
        workspace_id=workspace_id,
        category=category,
        action=action,
        resource_type=resource_type,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )
    rows = db.execute(base.order_by(AuditEvent.created_at.desc()).limit(10000)).all()
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=[
            "created_at",
            "user_email",
            "user_display_name",
            "workspace",
            "category",
            "action",
            "resource_type",
            "resource_id",
            "summary",
            "metadata_json",
        ],
    )
    writer.writeheader()
    for event, actor, workspace in rows:
        writer.writerow(
            {
                "created_at": event.created_at.isoformat(),
                "user_email": actor.email if actor else "",
                "user_display_name": actor.display_name if actor else "",
                "workspace": workspace.name if workspace else "",
                "category": _activity_category(event.action),
                "action": event.action,
                "resource_type": event.resource_type,
                "resource_id": event.resource_id or "",
                "summary": _activity_summary(event),
                "metadata_json": event.metadata_json,
            }
        )
    record_audit_event(
        db,
        action="admin.activity.export",
        resource_type="audit_event",
        user_id=admin.id,
        metadata={"row_count": len(rows), "format": "csv"},
    )
    db.commit()
    return Response(
        output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="activity-log.csv"'},
    )


@router.get("/ai-consumption")
async def list_ai_consumption(
    user_id: str | None = None,
    workspace_id: str | None = None,
    workflow: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    _admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    rows: list[dict] = []

    if workflow in (None, "", "mediation_prep"):
        query = (
            select(MediationPrepRun, MediationPrepOutput, User, Workspace)
            .join(MediationPrepOutput, MediationPrepOutput.run_id == MediationPrepRun.id)
            .outerjoin(User, User.id == MediationPrepRun.created_by_user_id)
            .outerjoin(Workspace, Workspace.id == MediationPrepRun.workspace_id)
        )
        if user_id:
            query = query.where(MediationPrepRun.created_by_user_id == user_id)
        if workspace_id:
            query = query.where(MediationPrepRun.workspace_id == workspace_id)
        if date_from:
            query = query.where(MediationPrepRun.created_at >= date_from)
        if date_to:
            query = query.where(MediationPrepRun.created_at <= date_to)
        for run, output, actor, workspace_row in db.execute(query).all():
            metadata = json_loads(output.metadata_json, {})
            usage = metadata.get("usage") if isinstance(metadata.get("usage"), dict) else {}
            rows.append(
                _format_consumption_row(
                    run_id=run.id,
                    workflow="mediation_prep",
                    title=run.title,
                    status_value=run.status,
                    created_at=run.created_at,
                    completed_at=run.completed_at,
                    actor=actor,
                    workspace=workspace_row,
                    provider=metadata.get("provider"),
                    model=metadata.get("model"),
                    usage=usage,
                    exact_cost=bool(usage.get("has_cost")),
                )
            )

    if workflow in (None, "", "arbitration_prep"):
        _append_output_usage_rows(
            db,
            rows,
            run_model=ArbitrationPrepRun,
            output_model=ArbitrationPrepOutput,
            workflow="arbitration_prep",
            user_id=user_id,
            workspace_id=workspace_id,
            date_from=date_from,
            date_to=date_to,
        )

    if workflow in (None, "", "litigation_prep"):
        _append_output_usage_rows(
            db,
            rows,
            run_model=LitigationPrepRun,
            output_model=LitigationPrepOutput,
            workflow="litigation_prep",
            user_id=user_id,
            workspace_id=workspace_id,
            date_from=date_from,
            date_to=date_to,
        )

    if workflow in (None, "", "negotiation_prep"):
        _append_output_usage_rows(
            db,
            rows,
            run_model=NegotiationPrepRun,
            output_model=NegotiationPrepOutput,
            workflow="negotiation_prep",
            user_id=user_id,
            workspace_id=workspace_id,
            date_from=date_from,
            date_to=date_to,
        )

    if workflow in (None, "", "contract_review"):
        _append_output_usage_rows(
            db,
            rows,
            run_model=ContractReviewRun,
            output_model=ContractReviewOutput,
            workflow="contract_review",
            user_id=user_id,
            workspace_id=workspace_id,
            date_from=date_from,
            date_to=date_to,
        )

    if workflow in (None, "", "draft"):
        query = (
            select(DraftRun, User, Workspace)
            .outerjoin(User, User.id == DraftRun.created_by_user_id)
            .outerjoin(Workspace, Workspace.id == DraftRun.workspace_id)
        )
        if user_id:
            query = query.where(DraftRun.created_by_user_id == user_id)
        if workspace_id:
            query = query.where(DraftRun.workspace_id == workspace_id)
        if date_from:
            query = query.where(DraftRun.created_at >= date_from)
        if date_to:
            query = query.where(DraftRun.created_at <= date_to)
        for run, actor, workspace_row in db.execute(query).all():
            config = json_loads(run.config_json, {})
            usage = config.get("usage") if isinstance(config.get("usage"), dict) and config.get("usage") else {}
            if not usage:
                usage = config.get("token_usage") if isinstance(config.get("token_usage"), dict) else {}
            if not run.provider and not run.model and not usage:
                continue
            rows.append(
                _format_consumption_row(
                    run_id=run.id,
                    workflow="draft",
                    title=run.title,
                    status_value=run.status,
                    created_at=run.created_at,
                    completed_at=run.completed_at,
                    actor=actor,
                    workspace=workspace_row,
                    provider=run.provider,
                    model=run.model,
                    usage=usage,
                    exact_cost=bool(usage.get("has_cost")),
                )
            )

    if workflow in (None, "", "translation"):
        query = (
            select(TranslationRun, User, Workspace)
            .outerjoin(User, User.id == TranslationRun.created_by_user_id)
            .outerjoin(Workspace, Workspace.id == TranslationRun.workspace_id)
        )
        if user_id:
            query = query.where(TranslationRun.created_by_user_id == user_id)
        if workspace_id:
            query = query.where(TranslationRun.workspace_id == workspace_id)
        if date_from:
            query = query.where(TranslationRun.created_at >= date_from)
        if date_to:
            query = query.where(TranslationRun.created_at <= date_to)
        for run, actor, workspace_row in db.execute(query).all():
            quality_check = json_loads(run.quality_check_json, {})
            usage = quality_check.get("usage") if isinstance(quality_check.get("usage"), dict) else {}
            if not run.provider and not run.model and not usage:
                continue
            rows.append(
                _format_consumption_row(
                    run_id=run.id,
                    workflow="translation",
                    title=f"{run.source_language} to {run.target_language}",
                    status_value=run.status,
                    created_at=run.created_at,
                    completed_at=run.completed_at,
                    actor=actor,
                    workspace=workspace_row,
                    provider=run.provider,
                    model=run.model,
                    usage=usage,
                    exact_cost=bool(usage.get("has_cost")),
                )
            )

    rows = [row for row in rows if _matches_consumption_search(row, search)]
    rows.sort(key=lambda row: row.get("created_at") or "", reverse=True)
    total = len(rows)
    start = (page - 1) * page_size
    items = rows[start:start + page_size]
    known_cost = sum(float(row["cost"] or 0) for row in rows if row.get("exact_cost"))
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": {
            "known_cost": round(known_cost, 8),
            "currency": "USD",
            "total_tokens": sum(_usage_int(row.get("total_tokens")) for row in rows),
            "exact_cost_rows": sum(1 for row in rows if row.get("exact_cost")),
            "estimated_or_untracked_rows": sum(1 for row in rows if not row.get("exact_cost")),
        },
    }


@router.get("/users")
async def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    _admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    total = db.execute(select(func.count(User.id))).scalar_one()
    users = db.execute(
        select(User)
        .order_by(User.display_name, User.username)
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).scalars().all()
    user_ids = [user.id for user in users]
    memberships = []
    workspaces = {}
    if user_ids:
        memberships = db.execute(select(WorkspaceMember).where(WorkspaceMember.user_id.in_(user_ids))).scalars().all()
        workspace_ids = {membership.workspace_id for membership in memberships}
        if workspace_ids:
            workspaces = {
                workspace.id: workspace
                for workspace in db.execute(select(Workspace).where(Workspace.id.in_(workspace_ids))).scalars().all()
            }
    by_user: dict[str, list[WorkspaceMember]] = {}
    for membership in memberships:
        by_user.setdefault(membership.user_id, []).append(membership)
    return {
        "items": [_format_user(user, by_user.get(user.id, []), workspaces) for user in users],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(
    body: AdminUserIn,
    admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    username = _normalize_username(body.username)
    email = normalize_email(body.email) if body.email else username
    _ensure_unique_identity(db, username, email)
    user = User(
        id=str(uuid.uuid4()),
        username=username,
        email=email,
        display_name=body.display_name.strip(),
        password_hash=hash_password(body.password),
        is_active=body.is_active,
        is_system_admin=body.is_system_admin,
        must_change_credentials=False,
    )
    db.add(user)
    db.flush()
    if body.workspace_id:
        workspace = db.get(Workspace, body.workspace_id)
        if not workspace or workspace.deleted_at:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
        db.add(WorkspaceMember(id=str(uuid.uuid4()), workspace_id=workspace.id, user_id=user.id, role=_validate_role(body.workspace_role)))
    record_audit_event(db, action="admin.user.create", resource_type="user", resource_id=user.id, user_id=admin.id)
    db.commit()
    return _format_user(user)


@router.put("/users/{user_id}")
async def update_user(
    user_id: str,
    body: AdminUserUpdateIn,
    admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    user = _user_lookup(db, user_id)
    if body.is_active is False or body.is_system_admin is False:
        _ensure_not_last_admin(db, user)
    if body.username is not None:
        username = _normalize_username(body.username)
        email = normalize_email(body.email) if body.email is not None else user.email
        _ensure_unique_identity(db, username, email, user.id)
        user.username = username
    if body.email is not None:
        email = normalize_email(body.email or user.username or "")
        _ensure_unique_identity(db, user.username or email, email, user.id)
        user.email = email
    if body.display_name is not None:
        user.display_name = body.display_name.strip()
    if body.is_system_admin is not None:
        user.is_system_admin = body.is_system_admin
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.must_change_credentials is not None:
        user.must_change_credentials = body.must_change_credentials
    user.updated_at = utcnow()
    record_audit_event(db, action="admin.user.update", resource_type="user", resource_id=user.id, user_id=admin.id)
    db.commit()
    return _format_user(user)


@router.post("/users/{user_id}/reset-password")
async def reset_user_password(
    user_id: str,
    body: PasswordResetIn,
    admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    user = _user_lookup(db, user_id)
    user.password_hash = hash_password(body.password)
    user.must_change_credentials = body.must_change_credentials
    user.updated_at = utcnow()
    db.query(SessionToken).filter(SessionToken.user_id == user.id).update({SessionToken.revoked_at: func.now()})
    record_audit_event(db, action="admin.user.reset_password", resource_type="user", resource_id=user.id, user_id=admin.id)
    db.commit()
    return {"ok": True, "user": _format_user(user)}


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: str,
    admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    user = _user_lookup(db, user_id)
    if user.id == admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete your own user")
    _ensure_not_last_admin(db, user)
    db.delete(user)
    record_audit_event(db, action="admin.user.delete", resource_type="user", resource_id=user.id, user_id=admin.id)
    db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/memberships", status_code=status.HTTP_201_CREATED)
async def add_user_membership(
    user_id: str,
    body: MembershipIn,
    admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    user = _user_lookup(db, user_id)
    workspace = db.get(Workspace, body.workspace_id)
    if not workspace or workspace.deleted_at:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    existing = db.execute(
        select(WorkspaceMember).where(WorkspaceMember.user_id == user.id, WorkspaceMember.workspace_id == workspace.id)
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User is already a workspace member")
    membership = WorkspaceMember(id=str(uuid.uuid4()), workspace_id=workspace.id, user_id=user.id, role=_validate_role(body.role))
    db.add(membership)
    record_audit_event(db, action="admin.user.membership.add", resource_type="workspace_member", resource_id=membership.id, user_id=admin.id, workspace_id=workspace.id, metadata={"member_user_id": user.id})
    db.commit()
    return {"ok": True}


@router.delete("/users/{user_id}/memberships/{workspace_id}")
async def remove_user_membership(
    user_id: str,
    workspace_id: str,
    admin: User = Depends(require_system_admin),
    db: Session = Depends(get_db),
):
    membership = db.execute(
        select(WorkspaceMember).where(WorkspaceMember.user_id == user_id, WorkspaceMember.workspace_id == workspace_id)
    ).scalar_one_or_none()
    if not membership:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace membership not found")
    membership_id = membership.id
    db.delete(membership)
    record_audit_event(db, action="admin.user.membership.remove", resource_type="workspace_member", resource_id=membership_id, user_id=admin.id, workspace_id=workspace_id, metadata={"member_user_id": user_id})
    db.commit()
    return {"ok": True}
