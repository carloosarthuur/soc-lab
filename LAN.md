# Acesso direto ao SOC-Lab pela rede local (HTTP)

O modo LAN opcional adiciona uma publicação de porta do Kibana no IPv4 indicado, mantendo também as portas locais. Não há NGINX, HTTPS ou certificados. Elasticsearch, APIs e painel administrativo continuam no loopback. O modo padrão continua somente local.

Antes de iniciar: encerre o administrador e as Runs. Utilize uma rede autorizada, restrinja o acesso às portas TCP 5601 até 5600+N à rede dos participantes e use credenciais temporárias exclusivas da oficina. HTTP não criptografa senhas ou sessões; não utilize credenciais pessoais, a conta elastic ou dados reais na rede dos participantes. Não exponha o serviço à internet. Em Linux, Docker pode contornar regras do UFW; use regras de firewall adequadas ao Docker (https://docs.docker.com/engine/network/packet-filtering-firewalls/). Não desative o firewall. WSL2 pode exigir configuração adicional no Windows. O script não altera o firewall.

```bash
# Somente valida se o IPv4 está disponível no host:
bash setup.sh --teams 2 --lan --bind 192.168.1.100 --check
# Provisiona localmente e ativa a publicação HTTP:
bash setup.sh --teams 2 --lan --bind 192.168.1.100
```

Substitua o IP pelo do servidor. O setup usa as credenciais existentes; o modo LAN altera apenas o Kibana na fase de publicação, espera cada instância responder e tenta restaurar o modo local em caso de falha. Não remove volumes, logs ou históricos.

As equipes acessam `http://IP:5601`, `http://IP:5602` etc. Teste o login e Discover a partir de um computador autorizado, a recusa de credenciais cruzadas e a indisponibilidade externa das portas 9200/9201, 8000/8001 e 8080. Verifique também a restrição da rede pelo firewall. Inicie o administrador normalmente depois do setup.

Para voltar ao modo exclusivamente local nas mesmas equipes:

```bash
bash setup.sh --teams 2
```
