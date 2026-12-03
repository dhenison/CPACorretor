# Painel CPA na nuvem (Supabase + Vercel)

## 1. Banco de dados (Supabase)
As tabelas ficam no schema `cpa` do projeto Supabase. As migrações estão em `supabase/migrations/` (rodar em ordem: 0001, depois 0002).

Depois de aplicar as migrações, cadastre o e-mail do administrador no **SQL Editor** do Supabase:

```sql
insert into cpa.admin_emails (email) values ('seu-email@exemplo.com') on conflict do nothing;
```

Quem se cadastrar com esse e-mail vira administrador: cadastra turmas e alunos e vê as avaliações de todos.

## 2. Publicar o painel (Vercel)
1. Em vercel.com: **Add New → Project** e importe o repositório do GitHub.
2. **Root Directory:** `web_backend` (o Vercel encontra o FastAPI em `app/main.py`).
3. Em **Environment Variables**, cadastre:

| Variável | Onde pegar |
|---|---|
| `CPA_DATABASE_URL` | Supabase → Connect → **Transaction pooler** (porta 6543), com a senha do banco |
| `SUPABASE_URL` | Supabase → Project Settings → API → Project URL |
| `SUPABASE_ANON_KEY` | Supabase → Project Settings → API Keys → chave `anon` (publishable) |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase → Project Settings → API Keys → chave `service_role` (**secreta**) |
| `CPA_SIGNUP_CODE` | Um código que você inventa e passa só para os professores (ex.: uma palavra + números) |

4. Clique em **Deploy**. O endereço gerado (ex.: `https://cpa-corretor.vercel.app`) é o que os professores abrem no computador ou no celular.

> Nunca coloque essas chaves em arquivos do repositório. Elas ficam só nas variáveis da Vercel.

## 3. Primeiro acesso
1. Você (administrador) entra no endereço, clica em **Primeiro acesso** e cadastra nome, e-mail, senha e o código da escola.
2. Cadastre as turmas e os alunos (menu Turmas / Alunos — importação em lote disponível).
3. Os professores fazem o próprio primeiro acesso com o código da escola e já encontram as turmas e os alunos.

## Uso sem internet
O painel continua funcionando no computador da escola com `Iniciar CPA Gabarito.bat` (banco local). A sincronização automática entre o banco local e a nuvem é a próxima etapa.
