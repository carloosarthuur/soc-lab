# Acesso dos participantes — primeira fase (local)

Execute o setup com o administrador encerrado e sem Runs ativas. O setup gera e preserva três chaves de criptografia por equipe, cria/atualiza a conta `equipe_XX` e verifica suas permissões no Elasticsearch. As chaves e a senha ficam no `.env` privado da equipe; não compartilhe o arquivo completo. O usuário `elastic` permanece administrativo.

```bash
bash setup.sh --teams 2
```

Para consultar somente a senha de uma equipe no servidor:

```bash
grep '^SOC_PARTICIPANT_PASSWORD=' instances/team-01/.env
```

O perfil permite leitura dos dados `soc-events-*` e leitura de funcionalidades Kibana no espaço default; não concede escrita de eventos ou administração do cluster. O setup prepara o Data View `soc-events-*` com `@timestamp` quando não existe, preservando os objetos e a seleção padrão existentes. Permissões específicas de alertas/deteções serão avaliadas posteriormente. Novas chaves podem invalidar sessões antigas; não altere chaves existentes.

Nesta fase, todas as portas continuam em loopback. Não publique o painel administrativo ou Elasticsearch. As aplicações externas serão hospedadas no servidor e poderão chamar as APIs locais em seus backends, sem expor tokens no JavaScript do navegador. A etapa seguinte configurará acesso LAN com HTTPS e regras de firewall adequadas ao servidor definitivo. Não exponha credenciais por HTTP em rede compartilhada.
