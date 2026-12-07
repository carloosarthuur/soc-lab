"""Controle administrativo local de múltiplas equipes, com terminal ou painel web local."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
import re
import socket
from threading import Thread
import time

import uvicorn

from simulator.api import create_app
from simulator.event_cleanup import clean_team, cleanup_pending
from simulator.core.run_manager import RunManager
from simulator.instance_config import InstanceConfig, ROOT, instance_lock
from simulator.scenarios.brute_force import SCENARIO as BRUTE_FORCE
from simulator.scenarios.interaction_demo import SCENARIO as DIAGNOSTIC

SCENARIOS = {"1": BRUTE_FORCE, "4": DIAGNOSTIC}


@dataclass
class Team:
    number: str
    manager: RunManager
    server: uvicorn.Server
    worker: Thread


def select_teams(count=None, root=ROOT):
    if count is not None:
        if not 1 <= count <= 99:
            raise ValueError("Quantidade de equipes deve estar entre 1 e 99.")
        return [f"{n:02d}" for n in range(1, count + 1)]
    teams = sorted(p.name[5:] for p in (root / "instances").glob("team-*")
                   if re.fullmatch(r"team-(?:0[1-9]|[1-9][0-9])", p.name))
    if not teams:
        raise ValueError("Nenhuma equipe provisionada. Execute o setup primeiro.")
    return teams


class Admin:
    def __init__(self, numbers, root=ROOT):
        self.numbers = numbers
        self.root = root
        self.teams = {}
        self.resources = ExitStack()
        self.restartable = set()

    def __enter__(self):
        try:
            configs = [(n, InstanceConfig.load(n, root=self.root)) for n in self.numbers]
            tokens = [c.token for _, c in configs]
            if any(not t or t == "CHANGE_ME" for t in tokens):
                raise ValueError("Há equipes apenas preparadas. Execute o setup das equipes selecionadas.")
            if len(set(tokens)) != len(tokens):
                raise ValueError("Tokens duplicados entre equipes.")
            # Obter todos os locks e reservar todas as portas antes de iniciar APIs.
            sockets = {}
            for n, config in configs:
                self.resources.enter_context(instance_lock(config.directory))
                sock = self.resources.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("127.0.0.1", config.port))
                sockets[n] = sock
            for n, config in configs:
                manager = RunManager(instance_dir=config.directory)
                app = create_app(manager, action_token=config.token)
                server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=config.port,
                                                       workers=1, log_level="warning", access_log=False))
                worker = Thread(target=server.run, kwargs={"sockets": [sockets[n]]}, name=f"api-{n}")
                worker.start()
                self.teams[n] = Team(n, manager, server, worker)
            deadline = time.monotonic() + 30
            while not all(t.server.started for t in self.teams.values()):
                if time.monotonic() >= deadline or any(not t.worker.is_alive() for t in self.teams.values()):
                    raise RuntimeError("Não foi possível iniciar todas as APIs.")
                time.sleep(0.05)
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(self, *exc):
        self.close()

    def close(self):
        try:
            for team in self.teams.values():
                team.server.should_exit = True
            self.stop_all()
            for team in self.teams.values():
                team.worker.join()
        finally:
            self.resources.close()

    def status(self):
        return {n: dict(t.manager.get_public_status(), api_online=t.worker.is_alive() and t.server.started)
                for n, t in self.teams.items()}

    def pending_cleanup(self):
        return [n for n in self.teams if cleanup_pending(self.root, n).exists()]

    def require_clean_state(self):
        if self.pending_cleanup():
            raise RuntimeError("Limpeza pendente. Repita a limpeza antes de iniciar ou reiniciar Runs.")

    def clear_events(self):
        if any(t.manager.get_status() == "running" for t in self.teams.values()):
            raise RuntimeError("Encerre todas as Runs antes de limpar os eventos.")
        for t in self.teams.values():
            t.manager.wait()
        self.restartable.clear()
        # Mark all teams before the first destructive operation; persist on failure.
        for n in self.teams:
            cleanup_pending(self.root, n).touch(mode=0o600)
        results = {}
        for n in self.teams:
            try:
                deleted = clean_team(self.root, n)
                cleanup_pending(self.root, n).unlink()
                results[n] = {"ok": True, "deleted": deleted}
            except (RuntimeError, OSError, ValueError) as error:
                results[n] = {"ok": False, "error": str(error)}
        return results

    def start_round(self, scenario):
        self.require_clean_state()
        # Não iniciar parcialmente uma rodada se já houver uma Run em execução.
        for n, t in self.teams.items():
            if not t.worker.is_alive() or not t.server.started:
                raise RuntimeError(f"API da equipe {n} indisponível.")
            if t.manager.get_status() == "running":
                raise RuntimeError(f"Equipe {n} já está em execução.")
            t.manager.wait()
        errors = {}
        with ThreadPoolExecutor(max_workers=len(self.teams)) as pool:
            futures = {n: pool.submit(t.manager.start, scenario) for n, t in self.teams.items()}
            for n, future in futures.items():
                try:
                    future.result()
                except Exception as error:
                    errors[n] = str(error)
        if errors:
            self.stop_all()
            raise RuntimeError(f"Rodada interrompida por falha de início: {errors}")
        self.scenario = scenario
        self.restartable = set(self.teams)

    def stop_all(self):
        for t in self.teams.values():
            if t.manager.get_status() == "running":
                t.manager.stop()
        for t in self.teams.values():
            t.manager.wait()
        self.restartable.clear()

    def restart_team(self, number):
        self.require_clean_state()
        if number not in self.restartable:
            raise ValueError("Nenhuma rodada disponível para reiniciar esta equipe.")
        t = self.teams[number]
        if not t.worker.is_alive() or not t.server.started:
            raise RuntimeError("API indisponível; verifique a infraestrutura.")
        if t.manager.get_status() == "running":
            t.manager.stop()
        t.manager.wait()
        t.manager.start(self.scenario)


def menu(admin):
    while True:
        print("\n=== SOC LAB — CONTROLE CENTRAL ===")
        print("1. Iniciar rodada em todas as equipes")
        print("2. Consultar estado das equipes")
        print("3. Interromper todas as Runs")
        print("4. Reiniciar Run de uma equipe (problema técnico)")
        print("5. Limpar eventos de todas as equipes")
        print("0. Sair")
        option = input("Escolha: ").strip()
        try:
            if option == "0":
                return
            if option == "1":
                for key, scenario in SCENARIOS.items():
                    print(f"{key}. {scenario.name}")
                scenario = SCENARIOS.get(input("Cenário: ").strip())
                if scenario is None:
                    raise ValueError("Cenário inválido.")
                admin.start_round(scenario)
                print("Rodada iniciada em todas as equipes.")
            elif option == "2":
                for n, s in admin.status().items():
                    print(f"Equipe {n} | API={'online' if s['api_online'] else 'offline'} | "
                          f"Run={s['status']} | ID={s['run_id'] or '-'} | fluxo={s['flow_id'] or '-'}")
            elif option == "3":
                admin.stop_all()
                print("Runs interrompidas; APIs permanecem ativas.")
            elif option == "4":
                number = input("Equipe (ex.: 01): ").strip().zfill(2)
                if input("Confirma reinício técnico? Digite SIM: ").strip() == "SIM":
                    admin.restart_team(number)
                    print(f"Nova Run iniciada na equipe {number}.")
            elif option == "5":
                if input("Apagar definitivamente os eventos? Digite SIM: ").strip() == "SIM":
                    for n, result in admin.clear_events().items():
                        print(f"Equipe {n}: {result}")
            else:
                print("Opção inválida.")
        except (ValueError, RuntimeError, OSError) as error:
            print(f"ERRO: {error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teams", type=int, help="Seleciona equipes 01 até N; omitido: todas as provisionadas")
    parser.add_argument("--web", action="store_true", help="Abre o painel administrativo local")
    parser.add_argument("--web-port", type=int, default=8080, help="Porta do painel (padrão: 8080)")
    args = parser.parse_args()
    try:
        with Admin(select_teams(args.teams)) as admin:
            print(f"APIs iniciadas: {', '.join(admin.teams)}. Infraestrutura Docker deve estar ativa.")
            if args.web:
                from simulator.admin_web import serve_web
                serve_web(admin, SCENARIOS, args.web_port)
            else:
                menu(admin)
    except (KeyboardInterrupt, EOFError):
        print("\nControle administrativo encerrado.")
    except (ValueError, RuntimeError, OSError) as error:
        parser.exit(1, f"ERRO: {error}\n")


if __name__ == "__main__":
    main()
