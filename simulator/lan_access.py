"""Publica somente o Kibana por HTTP, diretamente no IP LAN do host."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[1]


def validate_address(bind):
    addr = ipaddress.IPv4Address(bind)
    if (addr.is_unspecified or addr.is_loopback or addr.is_multicast
            or addr.is_link_local or addr.is_reserved or int(addr) == 0xffffffff):
        raise ValueError('Informe o IPv4 específico da interface LAN.')
    return str(addr)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def wait_ready(bind, port, seconds=300):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            with opener.open(f'http://{bind}:{port}/api/status', timeout=5) as response:
                if json.load(response).get('status', {}).get('overall', {}).get('level') == 'available':
                    return
        except (OSError, ValueError):
            pass
        time.sleep(2)
    raise RuntimeError(f'Kibana HTTP na porta {port} não ficou disponível.')


def compose(team, *args, env=None):
    subprocess.run(['bash', str(ROOT / 'team-compose.sh'), team, *args],
                   cwd=ROOT, env=env, check=True)


def publish(count, bind):
    env = dict(os.environ, SOC_LAN_IP=bind)
    override = ('-f', str(ROOT / 'docker-compose.lan.yml'))
    teams = [f'{n:02d}' for n in range(1, count + 1)]
    # Provisiona credenciais e Data Views no modo local antes da exposição.
    subprocess.run(['bash', str(ROOT / 'setup.sh'), '--teams', str(count)], cwd=ROOT, check=True)
    for team in teams:
        compose(team, *override, 'config', '--quiet', env=env)
    changed = []
    try:
        for team in teams:
            changed.append(team)
            compose(team, *override, 'up', '-d', '--no-deps', 'kibana', env=env)
            wait_ready(bind, 5600 + int(team))
            print(f'[OK] Equipe {team}: http://{bind}:{5600 + int(team)}', flush=True)
    except (Exception, KeyboardInterrupt):
        for team in changed:
            try:
                compose(team, 'up', '-d', '--no-deps', 'kibana')
            except Exception:
                print(f'ATENÇÃO: restauração local da equipe {team} falhou; execute setup local.', flush=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--teams', type=int, required=True, choices=range(1, 100), metavar='N')
    parser.add_argument('--bind', required=True)
    parser.add_argument('--check', action='store_true', help='Valida IP sem alterar containers')
    args = parser.parse_args()
    try:
        bind = validate_address(args.bind)
        with socket.socket() as sock:
            sock.bind((bind, 0))
        if args.check:
            print('[OK] IPv4 local validado; nenhum container alterado.')
            return
        print('ATENÇÃO: HTTP sem criptografia. Use apenas em rede autorizada com credenciais temporárias.', flush=True)
        publish(args.teams, bind)
        print('LAN habilitada. Para voltar ao modo local, execute setup sem --lan.')
    except KeyboardInterrupt:
        parser.exit(130, 'Operação interrompida.\n')
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'ERRO: {exc}\n')


if __name__ == '__main__':
    main()
