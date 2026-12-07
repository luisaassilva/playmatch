# PlayMatch

Recomendação de jogos de PC por **afinidade de público**: dois jogos são compatíveis quando o mesmo grupo
de jogadores dedica horas aos dois, mesmo que sejam de gêneros diferentes.

Equipe: Luisa e Lucas Giovani · Entrega: 06/12/2026

- **Página:** https://luisaassilva.github.io/playmatch/
- **API:** veja [Publicação](#publicação) (Render, plano gratuito). A documentação interativa fica em `<URL da API>/docs`.
- **Documentos:** [docs/entrega](docs/entrega) (entrega final) e [docs/entregas-anteriores](docs/entregas-anteriores)

> **Estado atual:** o modelo que vem no repositório (`artifacts/current`) foi treinado com uma base
> **sintética** (jogos e jogadores fictícios), para o sistema funcionar de ponta a ponta antes da importação
> do dataset do Kaggle. Depois de rodar o workflow *Importar dataset do Kaggle* e o *Retreino semanal*, a
> API passa a servir o modelo treinado com os dados reais. A seção "Sobre o modelo" da página mostra qual
> base está em uso.

## Como usar a página

1. Digite pelo menos 3 letras do nome de um jogo de que você gostou e escolha-o na lista (até 5 jogos).
2. Clique em **Recomendar**. Aparecem 10 jogos, cada um com a explicação (por exemplo, “40% de quem jogou
   mais de 5 h de A também jogou B”) e o nível de confiança (alta, média ou baixa).
3. Se quiser, filtre por faixa de preço ou peça só jogos de gênero diferente.
4. Marque cada sugestão como útil ou não útil (voto anônimo).
5. Em **Sobre o modelo**, veja a versão, as métricas, o resultado do gate e as limitações.

Na primeira consulta depois de um tempo parada, a API gratuita pode levar até 1 minuto para acordar.

**Modo demonstração:** se a API não responder, a página usa `web/data/playmatch.json` (exportado de
`artifacts/current` com `python -m playmatch.export_web`) e faz a mesma combinação de vizinhos no navegador.
Nesse modo os votos não são registrados. Depois que a API estiver no Render, defina
`PLAYMATCH_LOCAL_FALLBACK = false` em `web/config.js`.

## Arquitetura

```
PIPELINE OFFLINE (GitHub Actions)                                SERVIÇO ONLINE
 1 Fontes ─▶ 2 Coleta + hash ─▶ 3 Limpeza/matriz ─▶ 4 Treino ─▶ 5 Avaliação/gate
   Kaggle CC0   collect_steam.py   data.py            models.py    evaluation.py, gate.py
   Steam API                                                            │ aprovado
                                                                        ▼
 10 Monitoramento ◀─ 9 Usuário ◀─ 8 Página (web/) ◀─ 7 API (api/) ◀─ 6 Registro/Release
    storage.py                     GitHub Pages        FastAPI/Render    registry.py
    └───────────── voto, tempo de resposta e erros voltam para a avaliação (5) ─────────┘
```

| Pasta / arquivo | Conteúdo |
|---|---|
| `playmatch/data.py` | carga do Kaggle, limpeza e matriz usuário × jogo com log(1 + horas) |
| `playmatch/anonymize.py` | hash HMAC-SHA256 com salt secreto para SteamIDs |
| `playmatch/collect_steam.py` | coleta diária incremental, só perfis públicos, com orçamento de chamadas |
| `playmatch/models.py` | item-item com PMI, ALS (`implicit`), TF-IDF e híbrido ponderado |
| `playmatch/recommender.py` | combinação dos vizinhos, filtros, explicação e confiança (usado pela API e pela avaliação) |
| `playmatch/evaluation.py` | divisão temporal + leave-n-out, Precision/Recall/nDCG@10, cobertura, novidade, bootstrap |
| `playmatch/gate.py` | gate de qualidade (RF04, RNF03, RNF06) |
| `playmatch/train.py` | pipeline completo: busca em grade na validação, seleção, teste, gate, artefatos |
| `playmatch/registry.py` | registro e restauração de versões |
| `playmatch/storage.py` | votos e logs (Supabase/PostgreSQL ou SQLite), sem dados pessoais |
| `api/main.py` | API FastAPI: `/games/search`, `/recommend`, `/feedback`, `/model`, `/health` |
| `web/` | página estática (HTML, CSS, JS) |
| `tests/` | testes automatizados (pytest) |
| `.github/workflows/` | CI, coleta diária, retreino semanal, importação do Kaggle, keep-alive, Pages |

## Modelo

- **Item-item com PMI:** `score(A,B) = log(c·N / (n_A·n_B)) · c / (c + shrink)`, em que `c` é o número de
  jogadores com mais de N h nos dois jogos. A normalização evita que jogos muito populares pareçam
  compatíveis com tudo.
- **ALS** (biblioteca `implicit`, CPU): modelo alternativo, comparado na validação.
- **TF-IDF** sobre tags, gêneros e descrição: partida a frio para jogos com poucos jogadores (sempre
  confiança baixa).
- **Híbrido:** `w = n / (n + k)`; o peso do colaborativo cresce com o número de jogadores do jogo.
- **Explicação:** `|U_A ∩ U_B| / |U_A|`, recalculável na base agregada.
- **Confiança:** alta com ≥ 100 jogadores em comum, média com ≥ 20, senão baixa.

Hiperparâmetros (limiar de horas, shrink, k do híbrido) e a escolha entre híbrido com item-item ou ALS
são feitos **só na validação**. O teste é usado uma vez, para as métricas e o gate. Uma versão só é
publicada se o nDCG@10 superar os baselines de popularidade e de tags, não for inferior ao da versão em
produção e se cobertura e novidade superarem as do baseline de popularidade.

## Rodar localmente

```bash
pip install -r requirements-dev.txt

# treinar na base sintética e publicar em artifacts/current
python -m playmatch.train --source sample --publish-local

# API em http://localhost:8000 (docs em /docs)
uvicorn api.main:app --reload

# página em http://localhost:5500 (usa a API local automaticamente)
python -m http.server 5500 -d web

# testes
pytest -q
```

Com o dataset real:

```bash
kaggle datasets download -d antonkozyriev/game-recommendations-on-steam -p data/raw --unzip
python -m playmatch.prepare_kaggle --raw data/raw --out data/kaggle
python -m playmatch.train --source parquet --publish-local
```

Versões: `python -m playmatch.registry list` e `python -m playmatch.registry restore <versao>`.

## Publicação

| Componente | Plataforma | Configuração |
|---|---|---|
| Página | GitHub Pages | automático pelo workflow `pages.yml` a cada push em `web/` |
| API | Render (Free Web Service) | *New → Blueprint* apontando para este repositório (usa `render.yaml`) |
| Banco | Supabase (Free) | copie a connection string para `DATABASE_URL` no Render e nos Secrets |
| Artefatos | GitHub Releases | cada versão aprovada vira a release `model-<versão>` |

Depois do deploy da API, ajuste a URL em `web/config.js` e crie a variável de repositório `API_URL`
(Settings → Secrets and variables → Actions → Variables) para o keep-alive.

**Secrets do repositório** (Settings → Secrets and variables → Actions):

| Secret | Uso |
|---|---|
| `KAGGLE_USERNAME`, `KAGGLE_KEY` | importação única do dataset |
| `STEAM_API_KEY` | coleta diária |
| `STEAM_SEED_IDS` | SteamIDs públicos de partida da coleta, separados por vírgula |
| `PLAYMATCH_SALT` | salt do hash (texto aleatório longo; nunca muda depois de definido) |
| `DATABASE_URL` | PostgreSQL do Supabase |
| `RENDER_DEPLOY_HOOK` | URL do deploy hook do Render, para recarregar a API após um retreino aprovado |

Ordem sugerida: (1) Secrets; (2) Actions → *Importar dataset do Kaggle* → Run; (3) Actions → *Retreino
semanal* → Run; (4) deploy no Render; (5) ajustar `web/config.js`.

## Privacidade e ética

- Só perfis públicos; SteamID vira hash com salt antes de qualquer gravação; dados brutos não são guardados.
- Nenhum atributo pessoal entra no modelo; o voto não grava IP, cookie nem identificador.
- Nenhum modelo de linguagem ou serviço de IA de terceiros.
- Cada sugestão traz explicação e nível de confiança; a seção pública mostra métricas e limitações.

## Pendências conhecidas

- Treinar e publicar o modelo com o dataset real do Kaggle (hoje o repositório traz o modelo sintético).
- Testes de carga (Locust), de interface (Playwright), Lighthouse, golden set e sessões de usabilidade
  previstos no Plano de Testes ainda não estão automatizados neste repositório.
