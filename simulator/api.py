"""Interface HTTP para uma única instância do simulador."""
import os
from contextlib import asynccontextmanager
from hmac import compare_digest
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from simulator.core.run_manager import RunManager


class ActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str = Field(min_length=1, max_length=128)
    flow_id: str = Field(min_length=1, max_length=128)
    answer: Any = Field(...)


def create_app(manager: RunManager, *, action_token=None):
    """Expõe apenas operações de participante sobre o gerenciador do terminal."""
    action_token = action_token or os.environ.get("SOC_ACTION_TOKEN")
    if not action_token:
        raise RuntimeError("Configure SOC_ACTION_TOKEN.")
    bearer = HTTPBearer(auto_error=False)

    def authorize(token):
        def check(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
            if credentials is None or not compare_digest(
                credentials.credentials.encode(), token.encode()
            ):
                raise HTTPException(401, "Credencial inválida.", headers={"WWW-Authenticate": "Bearer"})
        return check

    participant = authorize(action_token)

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            manager.stop()
            await run_in_threadpool(manager.wait)

    app = FastAPI(title="SOC Lab API", lifespan=lifespan, docs_url=None,
                  redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/run/status", dependencies=[Depends(participant)])
    def status():
        return manager.get_public_status()

    @app.post("/run/action", dependencies=[Depends(participant)])
    def action(request: ActionRequest):
        try:
            result = manager.submit_result(request.run_id, request.flow_id, request.answer)
        except Exception as exc:
            raise HTTPException(500, "Não foi possível avaliar a ação.") from exc
        # Não divulga o identificador do próximo fluxo nem critérios internos.
        return {key: result[key] for key in ("accepted", "action", "reason") if key in result}

    return app
