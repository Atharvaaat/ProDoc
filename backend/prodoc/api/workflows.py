from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import select

from prodoc.api.deps import DB, WS, artifact_out, get_owned
from prodoc.core.ids import new_id
from prodoc.engines.base import EngineError
from prodoc.models import Artifact, Document, ProcessingJob, Workflow, WorkflowExecution
from prodoc.orchestration import workflows as wf
from prodoc.schemas.api import ArtifactOut, ExecuteRequest, ExecutionOut, JobOut, WorkflowIn, WorkflowOut

router = APIRouter(prefix="/api/v1", tags=["workflows"])


def _validate(defn: dict) -> dict:
    try:
        return wf.WorkflowDefinition.model_validate(defn).model_dump(mode="json")
    except ValidationError as e:
        raise HTTPException(422, "; ".join(err["msg"] for err in e.errors())) from None
    except EngineError as e:
        raise HTTPException(422, str(e)) from None


def _execution_out(session, ex: WorkflowExecution) -> ExecutionOut:
    jobs = session.scalars(select(ProcessingJob).where(ProcessingJob.workflow_execution_id == ex.id)
                           .order_by(ProcessingJob.created_at)).all()
    return ExecutionOut(id=ex.id, workflow_id=ex.workflow_id, workflow_version=ex.workflow_version,
                        document_id=ex.document_id, status=wf.execution_status(jobs),
                        jobs=[JobOut.model_validate(j) for j in jobs], created_at=ex.created_at)


@router.get("/workflows/templates")
def templates():
    return [{"id": k, **v} for k, v in wf.TEMPLATES.items()]


@router.post("/workflows", status_code=201, response_model=WorkflowOut)
def create_workflow(body: WorkflowIn, session: DB, ws: WS):
    w = Workflow(id=new_id("wf"), workspace_id=ws.id, name=body.name, description=body.description,
                 definition=_validate(body.definition))
    session.add(w)
    session.commit()
    return w


@router.get("/workflows", response_model=list[WorkflowOut])
def list_workflows(session: DB, ws: WS):
    return session.scalars(select(Workflow).where(Workflow.workspace_id == ws.id)
                           .order_by(Workflow.updated_at.desc())).all()


@router.get("/workflows/{workflow_id}", response_model=WorkflowOut)
def get_workflow(workflow_id: str, session: DB, ws: WS):
    return get_owned(session, Workflow, workflow_id, ws, "workflow")


@router.put("/workflows/{workflow_id}", response_model=WorkflowOut)
def update_workflow(workflow_id: str, body: WorkflowIn, session: DB, ws: WS):
    w = get_owned(session, Workflow, workflow_id, ws, "workflow")
    w.name, w.description, w.definition = body.name, body.description, _validate(body.definition)
    w.version += 1  # executions keep a snapshot of the definition they ran
    session.commit()
    return w


@router.post("/workflows/{workflow_id}/execute", status_code=202, response_model=list[ExecutionOut])
def execute_workflow(workflow_id: str, body: ExecuteRequest, request: Request, session: DB, ws: WS):
    w = get_owned(session, Workflow, workflow_id, ws, "workflow")
    docs = [get_owned(session, Document, d, ws, "document") for d in dict.fromkeys(body.document_ids)]
    try:
        execs = [wf.execute(session, w, d) for d in docs]
    except EngineError as e:
        session.rollback()
        raise HTTPException(422, str(e)) from e
    session.commit()
    request.app.state.notify_runner()
    return [_execution_out(session, ex) for ex in execs]


@router.get("/workflows/{workflow_id}/executions", response_model=list[ExecutionOut])
def list_executions(workflow_id: str, session: DB, ws: WS):
    get_owned(session, Workflow, workflow_id, ws, "workflow")
    exs = session.scalars(select(WorkflowExecution).where(WorkflowExecution.workflow_id == workflow_id)
                          .order_by(WorkflowExecution.created_at.desc()).limit(200)).all()
    return [_execution_out(session, ex) for ex in exs]


@router.get("/executions/{execution_id}", response_model=ExecutionOut)
def get_execution(execution_id: str, session: DB, ws: WS):
    return _execution_out(session, get_owned(session, WorkflowExecution, execution_id, ws, "execution"))


@router.get("/executions/{execution_id}/artifacts", response_model=list[ArtifactOut])
def execution_artifacts(execution_id: str, session: DB, ws: WS):
    get_owned(session, WorkflowExecution, execution_id, ws, "execution")
    q = select(Artifact).join(ProcessingJob, Artifact.job_id == ProcessingJob.id) \
        .where(ProcessingJob.workflow_execution_id == execution_id).order_by(Artifact.created_at)
    return [artifact_out(a) for a in session.scalars(q)]
