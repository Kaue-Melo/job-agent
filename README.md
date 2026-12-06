# Job Agent – vagas remotas internacionais de dados

Agente que roda duas vezes por dia (8h e 14h, horário de São Paulo), coleta vagas remotas de BI e análise de dados, filtra as que aceitam candidatos do Brasil, calcula um score de compatibilidade com o meu perfil e envia as melhores por e-mail. A candidatura é feita por mim, e o acompanhamento fica no Google Sheets.

```
Fontes (Himalayas, Jobicy, Remotive, RemoteOK, We Work Remotely + alertas do LinkedIn, Glassdoor e Jobright no Gmail)
  → filtro de título e recência
  → deduplicação contra a planilha
  → elegibilidade (localização, autorização de trabalho, idioma)
  → score 0–100 por regras
  → aba TRIAGEM + e-mail
  → eu me candidato e marco APLICADO → linha vai para a aba MONITOR
```

## Estrutura

| Arquivo | Função |
|---|---|
| `config.yaml` | Perfil, filtros, skills, pesos e limites. Toda personalização é feita aqui. |
| `agent/sources.py` | Coletores das fontes gratuitas |
| `agent/alerts.py` | Vagas dos alertas por e-mail (IMAP) |
| `agent/eligibility.py` | Regras eliminatórias e de revisão |
| `agent/scoring.py` | Score de compatibilidade |
| `agent/priority.py` | Bônus de prioridade (LATAM, contractor, fuso) para ordenar a seleção |
| `agent/sheets.py` | Abas TRIAGEM e MONITOR |
| `agent/notify.py` | E-mail do turno |
| `agent/main.py` | Orquestração |
| `tests/` | Testes do filtro e do score |

## Como o score funciona

| Componente | Peso | Regra |
|---|---|---|
| Hard skills | 40 | Skills obrigatórias citadas na vaga, ponderadas por importância (tenho = 1, parcial = 0,5, não tenho = 0) |
| Senioridade | 20 | Anos exigidos ≤ meus anos = 1; até 2 a mais = 0,5; acima disso = 0; não informado = 0,8 |
| Responsabilidades | 15 | Dashboards, stakeholders, ETL, modelagem, KPIs, automação, qualidade, storytelling |
| Desejáveis | 10 | Skills em linhas/seções "nice to have", "preferred", "a plus" |
| Contexto | 15 | Aceita Brasil/LATAM/mundo explicitamente; contrato PJ/contractor |

**Candidatar** ≥ 75 e elegível · **Revisar** ≥ 55 ou elegibilidade incerta · **Descartar** o resto ou inelegível.

### Prioridade na seleção

Como cada turno sugere no máximo `max_per_run` vagas, a ordem decide quais entram. Dentro de cada classificação, as vagas são ordenadas por **score + bônus de prioridade** (`config.yaml → priority`). O bônus não altera o score de compatibilidade e favorece os tipos de vaga que mais contratam brasileiros:

| Grupo | Bônus | Onde procura |
|---|---|---|
| Empresa de talentos LATAM (BairesDev, Revelo, Strider, Turing…) | 10 | Empresa |
| Aberta a LATAM / Américas / Brasil | 8 | Local e descrição |
| Contractor / EOR (Deel, B2B, pagamento em USD) | 5 | Descrição |
| Fuso das Américas (EST, PST, overlap com os EUA) | 3 | Descrição |

O total é limitado por `max_bonus` (15). Os grupos encontrados aparecem no e-mail (⭐ Prioridade) e no fim da coluna ELEGIBILIDADE da TRIAGEM.

## Configuração (uma vez)

### 1. Google Sheets (service account)
1. Acesse o Google Cloud Console, crie um projeto e ative a **Google Sheets API** e a **Google Drive API**.
2. Em *IAM e administrador → Contas de serviço*, crie uma conta e gere uma chave **JSON**.
3. Compartilhe a planilha com o e-mail da conta de serviço (termina em `iam.gserviceaccount.com`) como **Editor**.
4. O ID da planilha é o trecho entre `/d/` e `/edit` no link.

### 2. Gmail (envio do e-mail)
1. Ative a verificação em duas etapas na conta Google.
2. Gere uma **senha de app** e guarde os 16 caracteres.

### 3. Secrets do GitHub
Em *Settings → Secrets and variables → Actions*, crie:

| Secret | Conteúdo |
|---|---|
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Conteúdo inteiro do arquivo JSON da chave |
| `SHEET_ID` | ID da planilha |
| `GMAIL_ADDRESS` | Seu Gmail |
| `GMAIL_APP_PASSWORD` | Senha de app |
| `STANDARD_ANSWERS` | Respostas padrão de formulário (texto livre) |

Nunca coloque credenciais ou dados pessoais no código: o repositório é público.

### 4. Agendamento (cron-job.org)
O cron do GitHub Actions atrasa horas ou pula execuções, então o workflow só tem `workflow_dispatch` e quem dispara é o [cron-job.org](https://cron-job.org) (gratuito).

1. **Token do GitHub:** *Settings → Developer settings → Fine-grained tokens → Generate new token*.
   - Repository access: *Only select repositories* → `job-agent`
   - Permissions → Repository → **Actions: Read and write** (nada mais)
   - Anote a data de expiração para renovar o token no cron-job.org antes dela.
2. **cron-job.org:** crie um job para cada turno, com fuso *America/Sao_Paulo*:

| Campo | Turno manhã | Turno tarde |
|---|---|---|
| URL | `https://api.github.com/repos/<usuario>/job-agent/actions/workflows/job-agent.yml/dispatches` | igual |
| Agendamento | todo dia, 08:00 | todo dia, 14:00 |
| Método (Advanced) | POST | POST |
| Body | `{"ref":"main","inputs":{"turno":"manha"}}` | `{"ref":"main","inputs":{"turno":"tarde"}}` |

Headers (Advanced → Headers), nos dois jobs:

| Header | Valor |
|---|---|
| `Accept` | `application/vnd.github+json` |
| `Authorization` | `Bearer <token>` |
| `X-GitHub-Api-Version` | `2022-11-28` |
| `Content-Type` | `application/json` |

A resposta esperada é **204**. Use *Test run* para conferir; a execução aparece em *Actions* em segundos. Ative a notificação de falha do cron-job.org para saber se o token expirar.

Para mudar os horários, altere os jobs no cron-job.org e `run.turnos` no `config.yaml`.

### 5. Alertas por e-mail (LinkedIn, Glassdoor, Jobright)
O agente lê por IMAP (só leitura, sem marcar como lido) os alertas que chegam no mesmo Gmail do aviso, com a mesma senha de app. Não precisa de secret novo.

- Os filtros ficam nos próprios sites: crie alertas com **remoto**, local **Latin America / Worldwide / Brazil**, cargos-alvo e frequência **diária**, enviados para esse Gmail.
- Remetentes e padrões de link ficam em `alerts` no `config.yaml`. Se um alerta chegar e não virar vaga, o log mostra o formato dos links do e-mail para ajustar o padrão.
- Os alertas trazem só título, empresa e local, então essas vagas entram como **Revisar** ("Só título") depois dos filtros de título e localização.

### 6. Teste local
```bash
pip install -r requirements.txt
python -m pytest -q
python -m agent.main --dry-run     # coleta e pontua sem escrever nada
```

### 7. Primeira execução real
Em *Actions → job-agent → Run workflow*. A aba TRIAGEM é criada automaticamente.

## Observações
- Sem `schedule` no workflow, a regra do GitHub de desativar agendamentos após 60 dias sem commits não se aplica.
- Volume: as fontes gratuitas trazem poucas vagas júnior/pleno abertas ao Brasil por semana (a Himalayas é a principal; a API pública da Remotive hoje só expõe ~16 vagas). Por isso a janela é de 21 dias e a planilha evita repetição.
- Se uma fonte mudar o formato, ela aparece como `ERRO` no rodapé do e-mail e as demais continuam funcionando.

## Próximas fases
- CV ajustado por vaga e cover letter
- Dashboard de acompanhamento das candidaturas
