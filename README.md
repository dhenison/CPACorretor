# CPA Gabarito & Correção OMR

Sistema de gabaritos e correção automática de provas do **Colégio Prof. Afonso** (Tucumã – PA).

| Parte | Pasta | O que faz |
|---|---|---|
| Painel web | `web_backend/` | FastAPI + SQLite (local) ou Supabase (nuvem). Turmas, alunos, gabarito (objetivas e subjetivas), impressão dos cartões-resposta em PDF, correção pela câmera, notas em .XLSX e .PDF. |
| App Android | `android/` | Kotlin. Lê o cartão pela câmera (OMR + QR Code), salva a nota e sincroniza com o painel pelo Wi-Fi ou por arquivo .JSON. |
| Documentos | `docs/` | Modelo da folha-resposta e manual de uso local. |

## Rodar o painel no computador (Windows)
1. Instale o Python 3.11 ou mais novo (marque "Add Python to PATH").
2. Na pasta `web_backend`: `pip install -r requirements.txt`
3. Dê dois cliques em **Iniciar CPA Gabarito.bat** (ou rode `python run.py` dentro de `web_backend`).
4. Abra `http://127.0.0.1:8000` e entre com o seu nome e o PIN mostrado na janela.

O banco `cpa_gabarito.db` é criado sozinho em `web_backend/` e **não vai para o GitHub** (fica no `.gitignore`).

## APK do app Android (sem instalar nada)
O GitHub compila o APK automaticamente (aba **Actions**, workflow "App Android (APK)"):
- **A cada envio para a `main`**: o APK fica em *Actions → execução → Artifacts*.
- **Nova versão para os professores**: crie uma tag `v4.1` (ou uma Release com essa tag). O APK é publicado em **Releases**.

### Chave de assinatura (uma vez só)
Para que as atualizações instalem por cima da versão anterior, todo APK precisa ser assinado com a **mesma chave**.
Cadastre em *Settings → Secrets and variables → Actions → New repository secret*:

| Secret | Valor |
|---|---|
| `CPA_KEYSTORE_BASE64` | conteúdo do arquivo `keystore_base64.txt` |
| `CPA_KEYSTORE_PASSWORD` | senha do keystore |
| `CPA_KEY_ALIAS` | `cpa-gabarito` |
| `CPA_KEY_PASSWORD` | senha da chave |

Esses valores estão na pasta de chaves que **não** faz parte do repositório. Guarde uma cópia de segurança: sem a chave não é possível publicar atualizações do mesmo app.

## Testes
- Painel: `cd web_backend && pip install -r requirements-dev.txt && python -m pytest tests -q`
- App: `cd android && ./gradlew testDebugUnitTest`

Os dois rodam sozinhos no GitHub Actions a cada envio.

## Versão na nuvem (Supabase + Vercel)
O mesmo painel funciona de dois jeitos:
- **No computador da escola (sem internet):** banco local SQLite, entrada com nome + PIN.
- **Na nuvem:** cada professor faz o **primeiro acesso** (nome, e-mail, senha e o código da escola) e depois entra com e-mail e senha. Cada professor vê só as suas avaliações e notas. **Turmas e alunos** são cadastrados apenas pelo administrador.

Passo a passo completo em [`docs/NUVEM_SUPABASE_VERCEL.md`](docs/NUVEM_SUPABASE_VERCEL.md).

## Leitor Local (correção por arquivos no computador)
A pasta [`leitor_local/`](leitor_local/LEIA-ME.txt) tem a aplicação de correção em lote: o professor
conecta ao sistema web, baixa gabaritos, turmas e alunos, lê os PDFs escaneados dos cartões-resposta
neste computador, confere folha por folha e só então envia as notas objetivas para *Provas Corrigidas*.
Duplo clique em `leitor_local/Leitor CPA.bat` (instala sozinho na primeira vez).
Testes: `cd leitor_local && python -m pytest tests -q`.

## Próximas etapas
Sincronizar o banco local com a nuvem quando houver internet, login do app Android na nuvem e aviso de atualização no app.

## Créditos
O app Android parte do projeto open source *Leitor de Gabaritos* (`android/README.md`), adaptado para o CPA.
