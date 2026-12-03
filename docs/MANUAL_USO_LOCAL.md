# CPA Gabarito & Correção OMR — Colégio Prof. Afonso (Tucumã/PA)

Arquitetura híbrida (Opção B):

```
Leitor de Gabarito CPA/
├── web_backend/                 Módulo A — servidor FastAPI + SQLite + painel web responsivo
│   ├── run.py                   inicia em 0.0.0.0:8000 e mostra IP do Wi-Fi + PIN
│   ├── requirements.txt
│   ├── cpa_gabarito.db          criado na 1ª execução
│   ├── app/
│   │   ├── omr/layout.py        geometria única do cartão (mm) — espelhada no Kotlin
│   │   ├── omr/reader.py        leitor óptico (marcadores + homografia + bolhas + QR)
│   │   ├── reports/             cartões A4 (reportlab), relatório PDF e planilha XLSX
│   │   ├── routers/             turmas, alunos, avaliações, correção, corrigidas, sistema
│   │   └── services/grading.py  nota exata com Decimal
│   ├── static/                  painel (HTML/CSS/JS puro, Foundra OS + CPA, claro/escuro)
│   └── tests/                   13 testes (leitor com fotos sintéticas + fluxo completo da API)
└── leitor-de-gabaritos-main/    Módulo B — app Android Kotlin (motor OMR original preservado)
    └── app/src/main/java/com/elizeu/gabarito/
        ├── OmrEngine.kt …       motor original (intacto) — usado também pelo leitor CPA
        └── cpa/
            ├── CardLayout.kt    mesma geometria do layout.py
            ├── CpaCardReader.kt leitor do cartão CPA (reusa Bradley + componentes do OmrEngine)
            ├── CardProcessor.kt QR Code (ML Kit) + leitura
            ├── Grading.kt       nota com BigDecimal
            ├── CpaRepository.kt Room + sincronização Wi-Fi + .JSON offline
            ├── data/ net/       Room (SQLite) e cliente HTTP
            └── ui/              Início CPA, Câmera (CameraX), Resultado, Provas Corrigidas
```

## 1. Servidor e painel (computador da secretaria)

```bat
cd "Leitor de Gabarito CPA\web_backend"
python -m pip install -r requirements.txt
python run.py
```

O terminal mostra:

- `http://localhost:8000` — painel neste computador;
- `http://192.168.x.x:8000` — painel no celular (mesmo Wi-Fi);
- **PIN de acesso** (gerado na 1ª vez e salvo em `cpa_config.json`; pode ser fixado com a variável `CPA_PIN`).

Se o celular não abrir, libere o Python no Firewall do Windows (rede privada).

### Fluxo no painel
1. **Turmas** → *Carregar Turmas Padrão CPA* (6º A/B, 7º A/B, 8º A/B, 9º; 1º, 2º, 3º Ano).
2. **Alunos** → cadastro individual ou cole a lista (um nome por linha; `matrícula; nome` também vale).
3. **Gabarito** → turma, nome da avaliação, nº de questões (até 60), nota por questão, botões A–E → **Salvar Gabarito** → **Imprimir Cartões-Resposta** (PDF A4, 1 por aluno, com QR Code). Imprima em **escala 100%**.
4. **Correção** → *Tirar foto do cartão* (no celular abre a câmera traseira) → confira → **Salvar Nota** ou **Corrigir Novamente**.
   A câmera ao vivo (`getUserMedia`) só existe em HTTPS/localhost; pelo IP da rede o botão de foto nativa é usado.
5. **Provas Corrigidas** → avaliação → lista de alunos com notas → **Baixar Planilha (.XLSX)** / **Baixar PDF (.PDF)**. Também importa o `.JSON` de notas exportado pelo app.

Alterar o gabarito depois recalcula automaticamente as notas já salvas.

Testes: `python -m pytest tests` (precisa de `pymupdf` só para os testes: `pip install pymupdf pytest httpx`).

## 2. App Android (Android Studio)

Abra `leitor-de-gabaritos-main` no Android Studio (JDK 17, SDK 34) e rode, ou:

```bat
gradlew :app:testDebugUnitTest :app:assembleDebug
```

Novas dependências: CameraX 1.3.4, ML Kit Barcode 17.3.0, Room 2.6.1 (KSP 1.9.24-1.0.20).

No app:
1. **Servidor** → IP, porta e PIN do terminal → *Salvar e testar* (sincroniza provas e alunos).
2. Toque na prova (ou *Corrigir prova (ler QR Code)*) → fotografe → confira a nota → **Salvar Nota** (vai direto para *Provas Corrigidas* no computador) ou **Corrigir Novamente** (reabre a câmera).
3. Sem Wi-Fi: no painel, *Início → Baixar pacote para o app (.JSON)*; no app, *Importar .JSON*. As notas ficam no celular; depois use *Sincronizar* ou *Exportar notas .JSON* e importe no painel.
4. *Provas Corrigidas* no app compartilha CSV e PDF.
5. O leitor genérico original (folha simples A–D/A–E) continua acessível no fim da tela inicial.

## 3. Cartão-Resposta (compatibilidade óptica)

- 4 marcadores pretos de 10 mm nos cantos (centros em 15/195 mm × 15/282 mm).
- Grade A–E em até 3 blocos (1–10, 11–20, 21–30 como no modelo; até 60 questões com 20 linhas por bloco).
- QR Code `{"exam_id": X, "student_id": Y}` no canto superior direito (também define a orientação da foto).
- O leitor aceita foto inclinada, com perspectiva, sombra, de cabeça para baixo e girada 90°.
- Bolha marcada = miolo ≥ 30% mais escuro que o papel ao redor; duas marcadas = "múltipla" (conta como erro).

`web_backend/app/omr/layout.py` e `cpa/CardLayout.kt` precisam continuar idênticos.
