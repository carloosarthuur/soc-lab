"""Terminal administrativo; a API opcional compartilha o mesmo RunManager."""
import argparse
import time
from threading import Thread

from simulator.core.run_manager import RunManager
from simulator.scenarios.brute_force import SCENARIO
from simulator.scenarios.interaction_demo import SCENARIO as DEMO_SCENARIO


def administrative_menu(manager):
    while True:
        print("\n=== SOC LAB ===")
        print("1. Iniciar cenário de força bruta")
        print("2. Consultar estado da Run")
        print("3. Interromper Run")
        print("4. Iniciar diagnóstico de interação")
        print("0. Sair")
        option = input("Escolha uma opção: ").strip()
        if option == "0":
            return
        if option in ("1", "4"):
            try:
                manager.start(SCENARIO if option == "1" else DEMO_SCENARIO)
            except Exception as error:
                print(f"Não foi possível iniciar: {error}")
        elif option == "2":
            print(manager.get_run_info() or {"status": manager.get_status()})
        elif option == "3":
            manager.stop()
            manager.wait()
            print(f"Estado final: {manager.get_status()}")
        else:
            print("Opção inválida.")


def main():
    from simulator.instance_config import InstanceConfig, instance_lock

    parser = argparse.ArgumentParser()
    parser.add_argument("--api", action="store_true", help="Ativa a API local de participante")
    parser.add_argument("--team", default="01", help="Equipe (01 a 99)")
    parser.add_argument("--legacy", action="store_true", help="Usa dados antigos na raiz")
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    try:
        config = InstanceConfig.load(args.team, legacy=args.legacy)
        args.port = config.port if args.port is None else args.port
        if not 1 <= args.port <= 65535:
            raise ValueError("Porta inválida.")
        if not args.legacy and args.port != config.port:
            raise ValueError("A porta da equipe deve corresponder ao .env.")
        with instance_lock(config.directory):
            run_instance(args, config)
    except (ValueError, OSError) as error:
        parser.exit(1, f"ERRO: {error}\n")


def run_instance(args, config):
    manager = RunManager(instance_dir=None if args.legacy else config.directory)
    server = worker = None
    try:
        if args.api:
            if not config.token or config.token == "CHANGE_ME":
                raise ValueError("Execute o setup da equipe antes de ativar a API.")
            import uvicorn
            from simulator.api import create_app

            app = create_app(manager, action_token=config.token)
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, workers=1))
            worker = Thread(target=server.run, name="soc-api")
            worker.start()
            deadline = time.monotonic() + 10
            while not server.started:
                if not worker.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Não foi possível iniciar a API.")
                time.sleep(0.05)
            print(f"API local: http://127.0.0.1:{args.port}")
        administrative_menu(manager)
    except (KeyboardInterrupt, EOFError):
        print("\nEncerrando SOC Lab...")
    finally:
        if server is not None:
            server.should_exit = True
        manager.stop()
        manager.wait()
        if worker is not None and worker.ident is not None:
            worker.join()


if __name__ == "__main__":
    main()
