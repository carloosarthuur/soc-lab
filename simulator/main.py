
import time

from simulator.core.run_manager import RunManager
from simulator.scenarios.brute_force import SCENARIO


def main():
    manager = RunManager()

    print("=== SOC LAB ===")
    print("1. Iniciar cenário de força bruta")

    option = input("Escolha uma opção: ")

    if option == "1":
        manager.start(SCENARIO)

        try:
            while manager.get_status() == "running":
                time.sleep(1)

        except KeyboardInterrupt:
            print("\nSolicitando interrupção...")
            manager.stop()

        manager.wait()

        print(f"Estado final: {manager.get_status()}")

    else:
        print("Opção inválida.")


if __name__ == "__main__":
    main()
