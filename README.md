# Usage Limit Watch

A GitHub Action that watches the usage of **your own Claude plan** (the weekly window or the 5-hour window) and acts **once** when it crosses a threshold: it opens an issue, calls a webhook, or just sets an output for your own steps. It runs on GitHub's servers, so your computer can stay off.

*Português abaixo.*

## How it works

- Every run asks Claude Code one tiny question (one word to Haiku, no tools, a one-line system prompt) and reads the `rate_limit_event` that Claude Code itself reports for each usage window.
- Only the unmodified Claude Code CLI ever uses your token, which is the use Anthropic documents for subscription tokens in GitHub Actions.
- When it is within `hot-zone` points of the threshold, the same run checks again a few times, so a fast climb is not missed between schedules.
- Once it acts, it remembers that window (by its reset time) and stays quiet until the window resets.
- By default the percentages stay out of the log, so a public repository shows nothing about your usage.

The easiest way to use it is the template: **[usage-limit-watch-template](https://github.com/ChrnX0/usage-limit-watch-template)**.

## Usage

```yaml
on:
  schedule:
    - cron: '7,37 * * * *'
permissions:
  issues: write
jobs:
  watch:
    runs-on: ubuntu-latest
    steps:
      - uses: ChrnX0/usage-limit-watch@v1.0.0
        with:
          claude-code-oauth-token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
          threshold: '90'
          window: seven_day
          on-threshold: issue
```

Create the token once on your computer with `claude setup-token` (it needs a Pro, Max or other Claude subscription) and save it as the repository secret `CLAUDE_CODE_OAUTH_TOKEN`.

### Inputs

| Input | Default | What it does |
| --- | --- | --- |
| `claude-code-oauth-token` | (required) | Your token from `claude setup-token`. |
| `threshold` | `90` | Percent that triggers the action. |
| `window` | `seven_day` | `seven_day`, `five_hour`, or another window Claude Code reports. |
| `on-threshold` | `issue` | `issue`, `webhook` or `none`. |
| `issue-title`, `issue-body` | see `action.yml` | Placeholders `{percent}`, `{threshold}`, `{window}`, `{resets_at}`. |
| `issue-labels` | | Comma-separated, labels must exist. |
| `webhook-url`, `webhook-token`, `webhook-body` | | POST target, optional bearer token, JSON body (placeholders plus `{title}`). |
| `test-delivery` | `false` | Skip the reading and deliver a test now. |
| `hide-numbers` | `true` | Keep percentages out of the log. |
| `hot-zone`, `rechecks`, `recheck-interval-seconds` | `5`, `5`, `300` | Rechecks close to the threshold. |
| `probe-model` | `haiku` | Model for the one-word probe. |

Outputs: `percent`, `resets-at`, `crossed`, `delivered`.

### Example: wake a Claude Code routine

Give a routine an API trigger at claude.ai/code/routines and pass its fire URL and token:

```yaml
          on-threshold: webhook
          webhook-url: ${{ secrets.ROUTINE_FIRE_URL }}
          webhook-token: ${{ secrets.ROUTINE_FIRE_TOKEN }}
```

Or keep `on-threshold: issue` and give the routine a GitHub trigger on "issue opened" in this repository.

## Costs and limits

- Each reading is one request of about 2 KB to Haiku: a very small share of your plan. The log shows the tokens of each probe.
- Public repositories run Actions for free. In a private repository, a run every 30 minutes uses about 1,500 of the monthly included minutes (an estimate).
- GitHub may delay scheduled runs, and turns off schedules in public repositories after 60 days without activity. The template includes a keep-alive step.
- The token from `claude setup-token` lasts about a year and cannot be scoped down. Keep it in a secret. When it expires, the run fails and GitHub emails you.
- This is an independent project, not made or endorsed by Anthropic. Claude and Claude Code are Anthropic's names, used here only to say what this works with.

---

## Português

Uma GitHub Action que acompanha o uso do **seu próprio plano do Claude** (a janela semanal ou a de 5 horas) e age **uma vez** quando passa de um limite: abre uma issue, chama uma URL ou só marca uma saída para os seus próprios passos. Roda nos servidores do GitHub, com o seu computador desligado.

**Como funciona:** a cada execução, faz uma pergunta mínima ao Claude pelo Claude Code (uma palavra ao Haiku, sem ferramentas) e lê o aviso de limite que o próprio Claude Code emite para cada janela. Só o Claude Code, sem modificação, usa o seu token. Perto do limite, relê algumas vezes na mesma execução. Depois de agir, fica quieta até a janela reiniciar. Por padrão as porcentagens não aparecem no log.

**Para usar:** o jeito mais fácil é o modelo [usage-limit-watch-template](https://github.com/ChrnX0/usage-limit-watch-template). Crie o token uma vez no seu computador com `claude setup-token` e guarde como secret `CLAUDE_CODE_OAUTH_TOKEN` no repositório.

**Custos e limites:** cada leitura é um pedido de uns 2 KB ao Haiku. Em repositório público, o Actions é grátis; em privado, uma execução a cada 30 min usa perto de 1.500 dos minutos mensais incluídos (estimativa). O GitHub pode atrasar execuções agendadas e desliga a agenda de repositórios públicos depois de 60 dias sem atividade; o modelo tem um passo que evita isso. O token dura cerca de um ano. Projeto independente, sem relação com a Anthropic.

## License

MIT
