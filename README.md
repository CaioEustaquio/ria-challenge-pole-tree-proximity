# ria-challeng-pole-tree-proximity

## API de detecção de conflito entre vegetação e rede elétrica

API em Python/FastAPI que recebe uma foto de rua e devolve:

- polígonos de **vegetação**, **fio** e **poste** segmentados pelo YOLO11-seg;
- profundidade métrica estimada com **Apple Depth Pro**;
- **distância 3D mínima** estimada entre vegetação e fios;
- **faixa de incerteza** e **risco** conservador (`baixo`, `medio`, `alto` ou `indeterminado`);
- avisos quando falta algum elemento ou quando uma etapa não pôde ser concluída.

> ⚠️ **Segurança:** não se aproxime da rede elétrica nem pode vegetação próxima a ela.
> Esta API é uma ferramenta de apoio à decisão. O resultado não substitui inspeção,
> laudo ou procedimento de segurança por profissional habilitado. A resposta inclui
> sempre o campo `aviso_seguranca`.

## Estado desta versão

- Backend de profundidade implementado: **somente Depth Pro** (`depth_pro`).
- A interface `EstimadorProfundidade` permite adicionar Depth Anything 3 depois. O
  documento original previa os dois backends; este projeto foi reduzido a Depth Pro
  por decisão do usuário. `DEPTH_BACKEND` diferente de `depth_pro` falha no startup.
- Pesos do YOLO usados no desenvolvimento: `best.pt`, classes `pole`, `tree`, `wires`
  (mapeadas para `poste`, `vegetacao`, `fio`). Os pesos **não** são versionados.
- O modelo foi treinado/serializado com **Ultralytics 8.4.226**, versão fixada no
  `pyproject.toml` e no `uv.lock`.
- Valores de risco e erro de profundidade **não têm default**: precisam ser definidos
  no `.env` após validação com a distribuidora/ANEEL e com medições de campo.

## Requisitos

- Python **3.12** gerenciado pelo `uv` (o `uv` baixa o interpretador se necessário).
  Não use o `python` do sistema.
- macOS Apple Silicon para desenvolvimento com **MPS**, ou Linux x86_64 com NVIDIA/CUDA
  para produção.
- `best.pt` (YOLO11-seg customizado) e `checkpoints/depth_pro.pt` (Depth Pro).
- Docker apenas para empacotar/testar a imagem. **Docker no macOS não acessa a GPU/MPS**.

## Instalação no Mac (MPS)

O projeto usa o formato nativo do `uv`: as dependências estão no `pyproject.toml`, o
`uv.lock` garante versões reproduzíveis e o `.python-version` fixa Python 3.12.

```bash
uv sync

cp .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"   # cole em API_KEY
mkdir -p checkpoints
curl -L --fail -o checkpoints/depth_pro.pt \
  https://ml-site.cdn-apple.com/models/depth-pro/depth_pro.pt
```

`uv sync` cria o `.venv` com Python 3.12. Se preferir ativar o ambiente, use
`source .venv/bin/activate`; caso contrário, prefixe os comandos com `uv run`.

Preencha no `.env`, sem valores provisórios:

- `API_KEY`
- `RISCO_LIMIAR_ALTO_M`
- `RISCO_LIMIAR_MEDIO_M`
- `ERRO_RELATIVO_PROFUNDIDADE` (0 < x ≤ 1; calibrar com campo)
- confirme `YOLO_PESOS`, `DEPTH_CHECKPOINT` e `YOLO_CLASSES`

Rode:

```bash
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
curl -s http://127.0.0.1:8000/health
```

Com `DEVICE=auto` a ordem é `cuda > mps > cpu`. No Mac, o Depth Pro roda em **FP32**
em MPS. Se algum operador não existir no backend MPS, a inferência tenta CPU quando
`DEPTH_PERMITIR_FALLBACK_CPU=true` (default) e registra o fallback no log e em `avisos`.
A variável opcional `PYTORCH_ENABLE_MPS_FALLBACK=1` faz o PyTorch cair para CPU em
operadores isolados, mas o dispositivo relatado continua sendo `mps`.

Teste rápido:

```bash
curl -X POST http://127.0.0.1:8000/v1/analisar \
  -H "X-API-Key: $API_KEY" \
  -F "file=@foto.jpg;type=image/jpeg" \
  -F "focal_length_px=2800" \
  -F "latitude=-23.5505" \
  -F "longitude=-46.6333"
```

Documentação interativa: `http://127.0.0.1:8000/docs` (o endpoint de análise aparece
com o esquema de API key).

## Ocorrências

Usuários registram ocorrências com foto, descrição e localização do dispositivo; o
backend guarda tudo em SQLite e analisa a foto em segundo plano.

### Primeiro uso

```bash
uv run python -m scripts.criar_usuario --nome "Maria Silva" --usuario maria.silva
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

O script pede a senha e cria um `ADMIN` (use `--perfil` para outro). Os demais usuários
são cadastrados pelo `ADMIN` na tela **Usuários**. As migrations rodam no startup.

**Sem os pesos dos modelos**, defina `ANALISE_HABILITADA=false`: tudo funciona, menos a
análise. As ocorrências ficam `PENDING` e são processadas quando o backend voltar a
subir com os modelos. As demais variáveis obrigatórias do `.env` continuam exigidas.

### Perfis

| Ação | `USER` | `OPERATOR` | `ADMIN` |
|---|---|---|---|
| Registrar ocorrência | sim | não | sim |
| Ver ocorrências, fotos e análises | só as próprias | todas | todas |
| Alterar status administrativo | não | sim | sim |
| Excluir ocorrência | não | não | sim |
| Listar e cadastrar usuários | não | não | sim |

As permissões são verificadas na API. Ocorrência alheia responde `404` para `USER`.

### Rotas

A sessão fica em cookie `HttpOnly`, válida por `SESSAO_HORAS`. Detalhes em `/docs`.

| Rota | Descrição |
|---|---|
| `POST /v1/auth/login`, `POST /v1/auth/logout`, `GET /v1/auth/eu` | sessão |
| `GET`, `POST /v1/usuarios` | usuários (`ADMIN`) |
| `POST /v1/ocorrencias` | cadastro (`multipart/form-data`) |
| `GET /v1/ocorrencias?status=&antes_de=&limite=` | lista, da mais nova para a mais antiga |
| `GET`, `PATCH`, `DELETE /v1/ocorrencias/{id}` | detalhe, status e exclusão |
| `GET /v1/ocorrencias/{id}/foto`, `/profundidade` | imagens |

### Banco, fotos e análise

- **Migrations:** arquivos `app/migrations/NNNN_nome.sql`, aplicados em ordem e
  registrados em `schema_migrations`. Para evoluir o banco, crie um novo arquivo; não
  edite um já aplicado.
- **Fotos:** ficam em `UPLOADS_DIR`; o banco guarda só o caminho relativo. O EXIF é
  descartado (inclusive GPS), exceto modelo e focal, usados na análise.
- **Fila:** é a própria tabela `ticket_analysis`. Análise interrompida por reinício volta
  para a fila, com até 3 tentativas.
- **Distância:** é gravada, mas a API só a devolve com `DISTANCIA_VALIDADA=true`.
- **Backup:** com o app no ar, use `sqlite3 data/database.db ".backup copia.db"` e copie
  também `UPLOADS_DIR`. Copiar só o `.db` pode perder gravações recentes (modo WAL).

### Hospedagem

1. Monte um **volume ou disco persistente** em `/data`, com escrita para o uid 10001. A
   imagem Docker já aponta `DATABASE_URL` e `UPLOADS_DIR` para lá.
2. Use **uma única instância** e um único worker.
3. Sirva por **HTTPS**: sem ele o navegador não libera a localização e, com
   `AMBIENTE=producao`, o cookie de login não é aceito.
4. Crie o primeiro `ADMIN` no servidor:
   `docker exec -it <container> python -m scripts.criar_usuario --nome ... --usuario ...`

Não há limite de tentativas de login na aplicação; configure-o no proxy.

## Interface web

A aplicação serve uma interface pronta em **`http://127.0.0.1:8000/ui/`** (a raiz `/`
redireciona para ela). Não há build de frontend nem servidor separado: os arquivos
estão em `frontend/` e são servidos pelo próprio FastAPI.

Além das ocorrências, a tela **Análise avulsa** (`#/analise`) usa a API key, não exige
login e não grava nada. Nela é possível:

- enviar JPEG/PNG por seleção ou arrastando para a área de upload;
- preencher focal em pixels e modelo do celular, ambos opcionais;
- ver risco, distância mínima, incerteza, confiança e avisos;
- visualizar os contornos de vegetação, fio e poste desenhados sobre a foto.

A chave **não** é embutida no HTML/JS nem gravada em log. A página apenas a envia no
cabeçalho `X-API-Key` para `/v1/analisar`. Como a interface usa a mesma origem da API,
não é necessário configurar CORS para ela.

## Endpoints

### `GET /health`

Público, sem API key. Retorna `200` quando os modelos estão carregados:

```json
{"status": "ok", "device": "mps", "depth_model": "depth_pro"}
```

Se o startup não tiver concluído, retorna `503` com o corpo de erro padrão.

### `POST /v1/analisar`

`multipart/form-data`, header `X-API-Key` obrigatório.

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `file` | JPEG/PNG | sim | Foto de rua |
| `latitude` | float | não | GPS; validado, não persistido nem logado |
| `longitude` | float | não | GPS; validado, não persistido nem logado |
| `focal_length_px` | float | não | Focal em pixels da imagem **original** |
| `device_model` | string | não | Modelo do celular, usado na tabela opcional de sensor |

Ordem para obter a focal:

1. `focal_length_px` enviado pelo app;
2. EXIF `FocalLengthIn35mmFilm` (convertido pela diagonal do quadro);
3. EXIF `FocalLength` + `SENSOR_WIDTHS` para o `device_model`/modelo do EXIF;
4. estimativa do Depth Pro (`focal_origem: "estimada_pelo_modelo"`).

Exemplo de resposta:

```json
{
  "id_analise": "0d0b9a5e-8f45-4f1a-9f40-0f9d3d7a0a11",
  "risco": "alto",
  "distancia_min_m": 0.84,
  "incerteza_m": 0.31,
  "confianca": 0.63,
  "deteccoes": {
    "vegetacao": [{"poligono": [[120.0, 340.0], [410.0, 350.0]], "score": 0.91}],
    "fio": [{"poligono": [[500.0, 220.0], [900.0, 228.0]], "score": 0.78}],
    "poste": []
  },
  "imagem": {"largura": 1600, "altura": 1200},
  "focal_origem": "estimada_pelo_modelo",
  "modelo_profundidade": "depth_pro",
  "dispositivo": "mps",
  "tempo_ms": {"segmentacao": 180, "profundidade": 2400, "geometria": 90, "total": 2800},
  "avisos": ["focal_exif_35mm_aproximada"],
  "aviso_seguranca": "Não se aproxime da rede elétrica nem pode vegetação próxima a ela. ..."
}
```

Decisões de contrato:

- Polígonos são simplificados com `cv2.approxPolyDP` e estão em pixels da **imagem
  original**, não da imagem redimensionada.
- `distancia_min_m` e `incerteza_m` são `null` quando o risco é `indeterminado`.
- `focal_origem` pode ser `indisponivel`.
- `dispositivo` foi adicionado ao contrato para atender ao requisito de rastrear a
  diferença numérica entre CUDA/MPS/CPU.
- `aviso_seguranca` é fixo e obrigatório.
- `confianca` é uma heurística de detecção (mínimo dos scores relevantes de vegetação
  e fio, penalizado quando a focal foi estimada). **Não é probabilidade calibrada.**
- `avisos` usa códigos estáveis, por exemplo: `vegetacao_ausente`, `fio_ausente`,
  `falha_profundidade`, `profundidade_nao_metrica`, `focal_ausente`,
  `falha_geometria`, `profundidade_fio_corrigida`, `poucos_pontos_para_dispersao`,
  `fallback_cpu_mps`, `poligono_fragmentado`.

### Códigos de erro

Corpo único: `{"erro": "codigo", "mensagem": "..."}`.

| HTTP | `erro` | Quando |
|---|---|---|
| 400 | `imagem_invalida` | arquivo vazio, MIME/formato inválido, imagem corrompida ou minúscula |
| 401 | `nao_autorizado` | `X-API-Key` ausente ou inválida |
| 413 | `arquivo_muito_grande` | excede `MAX_UPLOAD_MB` |
| 422 | `parametros_invalidos` | formulário inválido, GPS/focal fora da faixa |
| 500 | `erro_interno` | erro inesperado |
| 503 | `modelo_indisponivel` | modelos não carregados |

Falhas de inferência durante a análise **não** geram uma distância inventada: a API
responde `200` com `risco: "indeterminado"` e um aviso. O erro completo fica no log
estruturado.

## Pipeline

1. **Imagem:** valida bytes/MIME real com Pillow, aplica rotação EXIF, converte para
   RGB, limita o maior lado a `MAX_IMAGE_SIDE` (default 1280) e preserva os fatores
   de escala para devolver os polígonos em coordenadas originais.
2. **Focal:** app → EXIF → estimativa do modelo, como descrito acima.
3. **Segmentação:** YOLO11-seg, máscaras em resolução de trabalho, polígonos
   simplificados. Classes não mapeadas são ignoradas com aviso.
4. **Profundidade:** Depth Pro em metros, na resolução de trabalho.
5. **Fios finos:** a profundidade dos pixels de fio (pouco confiável) é substituída
   pela mediana de um anel dilatado ao redor do componente, excluindo todos os pixels
   de fio. Estratégias: `mediana_vizinhanca` (default) e `direta`. O gancho
   `interpolar_fixacoes` existe, mas ainda falha com `NotImplementedError`.
6. **3D:** `X=(u-cx)Z/fx`, `Y=(v-cy)Z/fy`, `Z=profundidade`, com centro óptico no
   centro da imagem e `fx=fy=focal_px`. Pixels com profundidade inválida são filtrados.
7. **Distância:** `cKDTree` nos pontos do fio; consulta com os pontos da vegetação;
   percentil 2% das menores distâncias (configurável) para reduzir ruído.
8. **Incerteza:** `sqrt(dispersao² + (ERRO_RELATIVO_PROFUNDIDADE × Z_ref)²)`, em que
   `dispersao` é metade do IQR das distâncias até o percentil de janela (default 10%).
9. **Risco:** usa o limite inferior `d_low = max(0, distancia - incerteza)`:
   `alto` se `d_low < RISCO_LIMIAR_ALTO_M`; `medio` se `d_low < RISCO_LIMIAR_MEDIO_M`;
   `baixo` caso contrário. Limiares exatos pertencem à faixa de menor risco.
   Ausência de vegetação, fio, focal, profundidade ou pontos válidos resulta em
   `indeterminado`.

## Configuração

Tudo é configurado por ambiente/.env. Campos obrigatórios não têm default no código.

| Variável | Default | Observação |
|---|---|---|
| `API_KEY` | — | obrigatória; mínimo 8 caracteres |
| `YOLO_PESOS` | — | obrigatória; caminho do `.pt` |
| `YOLO_CLASSES` | — | obrigatória; JSON `classe -> papel` |
| `DEPTH_CHECKPOINT` | — | obrigatória; caminho do `depth_pro.pt` |
| `RISCO_LIMIAR_ALTO_M` | — | obrigatória; `0 < alto < médio` |
| `RISCO_LIMIAR_MEDIO_M` | — | obrigatória |
| `ERRO_RELATIVO_PROFUNDIDADE` | — | obrigatória; `(0, 1]` |
| `DEPTH_BACKEND` | `depth_pro` | único backend implementado |
| `DEVICE` | `auto` | `auto`, `cuda`, `mps` ou `cpu` |
| `DEPTH_FP16` | `true` | aplicado apenas em CUDA |
| `DEPTH_PERMITIR_FALLBACK_CPU` | `true` | fallback explícito de MPS para CPU |
| `YOLO_CONF` | `0.25` | limiar de confiança |
| `YOLO_IMGSZ` | `1280` | tamanho de inferência |
| `MAX_UPLOAD_MB` | `20` | limite do upload |
| `MAX_IMAGE_SIDE` | `1280` | maior lado da imagem de trabalho |
| `PERCENTIL_DISTANCIA` | `2` | percentil da distância |
| `PERCENTIL_JANELA_DISPERSAO` | `10` | janela de dispersão; maior que o anterior |
| `MIN_PONTOS_GEOMETRIA` | `5` | mínimo de pontos 3D por papel |
| `MAX_PONTOS_POR_PAPEL` | `20000` | subamostragem determinística |
| `PROFUNDIDADE_MIN_M` / `PROFUNDIDADE_MAX_M` | `0.05` / `200` | filtro de profundidade |
| `RAIO_MEDIANA_FIO_PX` | `15` | raio do anel de vizinhança |
| `ESTRATEGIA_PROFUNDIDADE_FIO` | `mediana_vizinhanca` | ou `direta` |
| `SIMPLIFICAR_EPSILON_REL` | `0.002` | epsilon relativo ao perímetro |
| `MIN_AREA_POLIGONO_REL` | `0.00005` | área mínima relativa à imagem |
| `MAX_PONTOS_POLIGONO` | `500` | limite de vértices |
| `MAX_DETECCOES_POR_PAPEL` | `50` | limite de detecções na resposta |
| `CONFIANCA_PENALIDADE_FOCAL_ESTIMADA` | `0.7` | heurística |
| `SENSOR_WIDTHS` | `{}` | JSON opcional device -> largura em mm |
| `AMBIENTE` | `dev` | fora de `dev`, o cookie de sessão exige HTTPS |
| `DATABASE_URL` | `file:./data/database.db` | arquivo SQLite |
| `UPLOADS_DIR` | `./data/uploads` | fotos das ocorrências |
| `SESSAO_HORAS` | `12` | duração do login |
| `ANALISE_HABILITADA` | `true` | `false` sobe sem carregar os modelos |
| `DISTANCIA_VALIDADA` | `false` | `true` exibe a distância nas ocorrências |
| `CORS_ORIGINS` | vazio | lista separada por vírgula; sem CORS se vazio |
| `LOG_LEVEL` / `LOG_JSON` | `INFO` / `true` | logs estruturados |
| `SALVAR_IMAGENS` | `false` | persistência off por padrão |
| `DIR_IMAGENS` | `./dados/imagens` | usado só com persistência |

O startup é **fail-fast**: valida arquivos, classes do YOLO, backend, limiares e
carrega os dois modelos antes de aceitar requisições. Se algo faltar, o processo não
sobe e o log mostra o motivo.

## Logs, privacidade e LGPD

- Logs em JSON com `id_analise`, dispositivo, tempos por etapa, risco, distância e
  avisos. A API key, o GPS e o conteúdo da imagem não são logados.
- As fotos e coordenadas das **ocorrências são persistidas**, pois são o registro em si.
  Defina base legal e prazo de retenção; o `ADMIN` pode excluir registros.
- Na análise avulsa (`/v1/analisar`), imagens **não são persistidas** por padrão. Com `SALVAR_IMAGENS=true`, a cópia é
  gravada **sem EXIF**, mas rostos e placas permanecem visíveis. Isso exige base legal,
  controle de acesso e prazo de retenção definidos pelo operador.
- Não há reconhecimento facial, OCR de placas nem geocodificação nesta versão.

## Testes

```bash
uv run ruff check .
uv run pytest
```

Os testes não exigem pesos reais: a injeção de serviços usa segmentador e estimador
falsos. Cobrem contrato, autenticação, erros, EXIF, escala de coordenadas, geometria
3D conhecida, correção de fio, percentil, incerteza, limites de risco e `indeterminado`.

Validação com pesos reais (depende do checkpoint e das variáveis obrigatórias):

```bash
uv run uvicorn app.main:app --port 8000
curl -s http://127.0.0.1:8000/health
curl -X POST http://127.0.0.1:8000/v1/analisar \
  -H "X-API-Key: $API_KEY" \
  -F "file=@foto.jpg;type=image/jpeg"
```

## Validação com medições de campo

Use um CSV com caminho relativo ao próprio CSV:

```csv
arquivo_imagem,distancia_medida_m
fotos/arvore1.jpg,2.35
fotos/fio2.jpg,0.82
```

Com `API_KEY` exportada no shell (o script não lê o `.env` automaticamente):

```bash
uv run python scripts/validar_campo.py \
  --csv medicoes.csv \
  --api-url http://127.0.0.1:8000 \
  --api-key "$API_KEY" \
  --saida-json resultados.json
```

O relatório mostra erro médio assinado, MAE, RMSE, erro máximo absoluto, p95 do erro
absoluto, erro relativo empírico, cobertura da incerteza, indeterminados e falhas.
Use esses números para calibrar `ERRO_RELATIVO_PROFUNDIDADE` e os limiares de risco.
O script **não** altera a configuração automaticamente.

## Docker (produção Linux x86_64 + CUDA)

Imagem base `python:3.12-slim` com dependências instaladas por `uv sync --frozen`
(Python 3.12) e `torch==2.7.1+cu128`/`torchvision==0.22.1+cu128`. O `uv.lock` tem
duas resoluções condicionadas por plataforma: PyPI no Mac e CUDA 12.8 no Linux
x86_64. Os pesos não entram na imagem. O container usa um único worker para não
duplicar os modelos.

Build a partir do Mac (cross-build amd64):

```bash
docker buildx build --platform linux/amd64 --load -t conflito-vegetacao-api .
```

Execução em host Linux com NVIDIA Container Toolkit:

```bash
docker run --rm --gpus all -p 8000:8000 \
  --env-file .env \
  -e YOLO_PESOS=/modelos/best.pt \
  -e DEPTH_CHECKPOINT=/modelos/depth_pro.pt \
  -v "$PWD/best.pt":/modelos/best.pt:ro \
  -v "$PWD/checkpoints/depth_pro.pt":/modelos/depth_pro.pt:ro \
  -v "$PWD/dados":/dados \
  -e AMBIENTE=producao \
  -v tree2wire-data:/data \
  conflito-vegetacao-api
```

- **Mac não usa GPU dentro do Docker.** Para MPS, rode com
  `uv run uvicorn app.main:app` nativo; use Docker no Mac apenas para validar o
  empacotamento (o container pode rodar em CPU).
- `--env-file .env` sobrescreve os defaults; mantenha as variáveis obrigatórias.
- Se `SALVAR_IMAGENS=true`, monte um volume persistente em `DIR_IMAGENS`.
- A imagem roda como usuário não-root (uid 10001). Garanta leitura dos pesos montados
  e escrita no diretório de imagens.
- Healthcheck usa `/health` via `urllib` e aceita até 180 s de startup.

## Limitações conhecidas e riscos residuais

- **Profundidade monoccular métrica** não tem a precisão de um levantamento. Escala,
  oclusões e superfícies refleitoras/vegetação densa podem errar.
- **Fios finos** são o ponto mais frágil: o YOLO pode não os segmentar e o mapa de
  profundidade é ruidoso neles. A mediana de vizinhança é uma heurística, não medição.
- Sem correção de **distorção de lente**; o ponto principal é assumido no centro da
  imagem.
- Em foto única, um fio atrás da vegetação pode não ser visível. A API não inventa
  distância: retorna `indeterminado` com aviso.
- A classificação de risco é conservadora, mas **não certificada**. Calibre limiares
  com a distribuidora/ANEEL e valide com medições de campo.
- A estratégia de interpolação de fios entre postes ainda é apenas um gancho.
- Diferenças numéricas entre MPS/CUDA/CPU podem mudar a distância. O dispositivo é
  registrado na resposta e no log.

## Licenças

Verifique e valide juridicamente antes de uso comercial:

- **Ultralytics YOLO11**: AGPL-3.0. Uso comercial com código fechado exige licença
  Enterprise da Ultralytics. O checkpoint `best.pt` traz metadados AGPL-3.0.
- **Apple Depth Pro** (código e pesos): Apple Sample Code License. A licença permite
  uso, modificação e redistribuição, mas não concede direitos de patente; revise com
  o jurídico.
- **Depth Anything 3** não faz parte desta build. Se for adicionado, use apenas uma
  variante métrica: `DA3METRIC-LARGE` é Apache-2.0 e exige focal; os modelos
  `DA3NESTED-*` têm licença CC BY-NC 4.0 (não comercial) e os `DA3MONO-*` são
  relativos, impróprios para distância métrica.
- Dependências transitivas (PyTorch, OpenCV, SciPy, etc.) têm suas próprias licenças.

## Estrutura

```
app/
  main.py, fabrica.py, config.py, schemas.py, deps.py, erros.py, logs.py
  banco.py, migrations/*.sql
  repositorios/{usuarios,ocorrencias}.py
  routers/{analisar,health,auth,usuarios,ocorrencias}.py
  services/analise.py, segmentacao.py, geometria.py, risco.py
  services/{usuarios,ocorrencias,armazenamento,processador}.py
  services/profundidade/{base,depth_pro}.py
  utils/device.py, utils/imagem.py
frontend/
  index.html, styles.css, app.js, api.js, ui.js, telas/*.js
scripts/validar_campo.py, scripts/criar_usuario.py
tests/
Dockerfile
pyproject.toml
uv.lock
.python-version
.env.example
```

Adicionar um novo backend de profundidade exige implementar `EstimadorProfundidade`
(profundidade em metros na resolução de entrada), registrar na fábrica e validar no
startup que a variante é métrica. A DA3 relativa deve ser rejeitada explicitamente.
