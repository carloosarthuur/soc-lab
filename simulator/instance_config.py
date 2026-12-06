"""Configuração de uma equipe, sem modificar o ambiente global do processo."""
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
from pathlib import Path
import re

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class InstanceConfig:
    directory: Path
    port: int
    token: str | None

    @classmethod
    def load(cls, team="01", *, legacy=False, root=ROOT):
        root = Path(root).resolve()
        if not re.fullmatch(r"(?:0?[1-9]|[1-9][0-9])", str(team)):
            raise ValueError("Equipe deve estar entre 01 e 99.")
        n = int(team)
        directory = root if legacy else root / "instances" / f"team-{n:02d}"
        if not legacy and (directory.parent.is_symlink() or directory.is_symlink()):
            raise ValueError("Diretório de equipe inválido (link simbólico).")
        env_file = directory / ".env"
        if not legacy and (not env_file.is_file() or env_file.is_symlink()):
            raise ValueError(f"Equipe {n:02d} não provisionada. Execute bash setup.sh --teams {n}.")
        values = dotenv_values(env_file, interpolate=False) if env_file.is_file() else {}
        if not legacy:
            expected = {"COMPOSE_PROJECT_NAME": f"soc-lab-instance-{n:02d}",
                        "ELASTIC_PORT": str(9199 + n), "KIBANA_PORT": str(5600 + n),
                        "SOC_API_PORT": str(7999 + n)}
            for key, value in expected.items():
                if values.get(key) != value:
                    raise ValueError(f"Configuração incompatível: {key} da equipe {n:02d}.")
            for subdir in ("events", "runs"):
                path = directory / subdir
                if not path.is_dir() or path.is_symlink():
                    raise ValueError(f"Diretório da equipe inválido: {subdir}.")
        return cls(directory, int(values.get("SOC_API_PORT") or 8000), values.get("SOC_ACTION_TOKEN"))


@contextmanager
def instance_lock(directory):
    """Um processo administrativo por equipe; lock liberado ao encerrar."""
    with (directory / ".simulator.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Já existe um simulador ativo nesta instância.") from error
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
