"""Painel local de administração; nunca montado nas APIs das equipes."""
import secrets
import socket
from pathlib import Path
from threading import Lock

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, StrictBool, StrictStr


class StartRequest(BaseModel):
    scenario: StrictStr


class ConfirmRequest(BaseModel):
    confirmed: StrictBool


def create_admin_app(admin, scenarios, port=8080):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    csrf = secrets.token_urlsafe(32)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    guard = Lock()
    page = Path(__file__).with_name('admin_panel.html').read_text(encoding='utf-8')

    @app.middleware('http')
    async def protect(request: Request, call_next):
        # Bloqueia DNS rebinding, origens externas e comandos sem token da página.
        host = request.headers.get('host', '')
        origin = request.headers.get('origin')
        if host not in hosts or (origin is not None and origin != f'http://{host}'):
            return JSONResponse({'detail': 'Origem não permitida.'}, status_code=403)
        if request.method not in ('GET', 'HEAD'):
            if origin != f'http://{host}' or not secrets.compare_digest(
                request.headers.get('x-admin-csrf', '').encode('utf-8'), csrf.encode('ascii')
            ):
                return JSONResponse({'detail': 'Comando não autorizado.'}, status_code=403)
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = (
            "default-src 'none'; script-src 'self' 'unsafe-inline'; "
            "style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    def snapshot():
        return {'teams': admin.status(), 'restartable': sorted(admin.restartable),
                'cleanup_pending': admin.pending_cleanup(),
                'scenarios': [{'id': key, 'name': s.name} for key, s in scenarios.items()]}

    def perform(operation):
        with guard:
            try:
                operation()
            except (ValueError, RuntimeError, OSError) as error:
                raise HTTPException(409, str(error)) from error
            return snapshot()

    @app.get('/', response_class=HTMLResponse)
    def index():
        return page.replace('__ADMIN_CSRF__', csrf)

    @app.get('/admin/status')
    def status():
        with guard:
            return snapshot()

    @app.post('/admin/start')
    def start(body: StartRequest):
        scenario = scenarios.get(body.scenario)
        if scenario is None:
            raise HTTPException(400, 'Cenário inválido.')
        return perform(lambda: admin.start_round(scenario))

    @app.post('/admin/stop')
    def stop(body: ConfirmRequest):
        if not body.confirmed:
            raise HTTPException(400, 'Confirmação necessária.')
        return perform(admin.stop_all)

    @app.post('/admin/restart/{team}')
    def restart(team: str, body: ConfirmRequest):
        if not body.confirmed:
            raise HTTPException(400, 'Confirmação necessária.')
        if team not in admin.teams:
            raise HTTPException(404, 'Equipe não encontrada.')
        return perform(lambda: admin.restart_team(team))

    @app.post('/admin/clear-events')
    def clear_events(body: ConfirmRequest):
        if not body.confirmed:
            raise HTTPException(400, 'Confirmação necessária.')
        with guard:
            try:
                results = admin.clear_events()
            except (ValueError, RuntimeError, OSError) as error:
                raise HTTPException(409, str(error)) from error
            return dict(snapshot(), cleanup_results=results)

    return app


def serve_web(admin, scenarios, port=8080):
    if not 1024 <= port <= 65535:
        raise ValueError('Porta administrativa deve estar entre 1024 e 65535.')
    # Reserva explícita para que conflitos sejam tratados pelo main e pelo ExitStack.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(('127.0.0.1', port))
        app = create_admin_app(admin, scenarios, port)
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port,
                                               workers=1, access_log=False))
        print(f'Painel administrativo: http://localhost:{port} (Ctrl+C para encerrar)')
        server.run(sockets=[sock])
