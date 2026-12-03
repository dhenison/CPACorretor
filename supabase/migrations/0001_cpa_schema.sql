-- =====================================================================
-- CPA Gabarito: banco na nuvem (Supabase / Postgres), schema "cpa"
-- * Professores: cadastro próprio (nome, e-mail, senha) via Supabase Auth.
-- * Turmas e alunos: cadastrados pelo administrador (mesma escola, todos os professores veem).
-- * Avaliações, gabaritos, correções e notas subjetivas: de cada professor.
-- * Pronto para sincronizar com o banco local (offline): ids UUID gerados no aparelho,
--   updated_at automático e exclusão lógica (deleted_at).
-- =====================================================================

create schema if not exists cpa;
revoke all on schema cpa from public, anon;
grant usage on schema cpa to authenticated, service_role;

-- ---------- Função utilitária: updated_at automático ----------
create or replace function cpa.touch_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.updated_at := now();
  return new;
end $$;

-- ---------- Professores ----------
create table cpa.teachers (
  id          uuid primary key references auth.users(id) on delete cascade,
  full_name   text not null check (char_length(full_name) between 2 and 80),
  email       text not null,
  role        text not null default 'professor' check (role in ('admin', 'professor')),
  active      boolean not null default true,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
comment on table cpa.teachers is 'Professores do CPA (perfil ligado ao login do Supabase Auth).';

-- E-mails que entram como administrador (gerenciam turmas e alunos).
create table cpa.admin_emails (
  email text primary key check (email = lower(email))
);

-- ---------- Turmas e alunos (gerenciados pelo administrador) ----------
create table cpa.classes (
  id          uuid primary key default gen_random_uuid(),
  segment     text not null check (segment in ('Ensino Fundamental II', 'Ensino Médio')),
  name        text not null check (char_length(name) between 1 and 60),
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  deleted_at  timestamptz
);
create unique index classes_name_active on cpa.classes (lower(name)) where deleted_at is null;

create table cpa.students (
  id            uuid primary key default gen_random_uuid(),
  class_id      uuid not null references cpa.classes(id),
  student_code  text not null check (char_length(student_code) between 1 and 30),
  full_name     text not null check (char_length(full_name) between 2 and 120),
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  deleted_at    timestamptz
);
create unique index students_code_active on cpa.students (student_code) where deleted_at is null;
create index students_class on cpa.students (class_id);

-- ---------- Avaliações (de cada professor) ----------
create table cpa.exams (
  id                 uuid primary key default gen_random_uuid(),
  teacher_id         uuid not null references cpa.teachers(id),
  class_id           uuid not null references cpa.classes(id),
  title              text not null check (char_length(title) between 2 and 100),
  teacher_name       text not null,
  subject            text not null,
  exam_date          date not null,
  question_count     int  not null check (question_count between 1 and 60),
  total_points       numeric(7,2) not null check (total_points > 0),
  subjective_count   int  not null default 0 check (subjective_count between 0 and 30),
  subjective_points  numeric(7,2) not null default 0 check (subjective_points >= 0),
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  deleted_at         timestamptz
);
create index exams_teacher on cpa.exams (teacher_id);
create index exams_class on cpa.exams (class_id);

create table cpa.exam_questions (
  exam_id          uuid not null references cpa.exams(id) on delete cascade,
  question_number  int  not null check (question_number between 1 and 60),
  correct_option   char(1) not null check (correct_option in ('A','B','C','D','E')),
  points           numeric(7,2) not null check (points >= 0),
  primary key (exam_id, question_number)
);

-- ---------- Correções (cartão lido) e notas subjetivas ----------
create table cpa.graded_exams (
  id             uuid primary key default gen_random_uuid(),
  exam_id        uuid not null references cpa.exams(id) on delete cascade,
  student_id     uuid not null references cpa.students(id),
  teacher_id     uuid not null references cpa.teachers(id),
  answers        jsonb not null,
  correct_count  int not null,
  wrong_count    int not null,
  blank_count    int not null default 0,
  final_score    numeric(7,2) not null,
  source         text not null default 'web',
  graded_at      timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  deleted_at     timestamptz,
  unique (exam_id, student_id)
);
create index graded_teacher on cpa.graded_exams (teacher_id);
create index graded_student on cpa.graded_exams (student_id);

create table cpa.subjective_scores (
  exam_id     uuid not null references cpa.exams(id) on delete cascade,
  student_id  uuid not null references cpa.students(id),
  teacher_id  uuid not null references cpa.teachers(id),
  score       numeric(7,2) not null check (score >= 0),
  updated_at  timestamptz not null default now(),
  deleted_at  timestamptz,
  primary key (exam_id, student_id)
);
create index subjective_teacher on cpa.subjective_scores (teacher_id);
create index subjective_student on cpa.subjective_scores (student_id);

-- ---------- updated_at automático ----------
create trigger t_teachers   before update on cpa.teachers          for each row execute function cpa.touch_updated_at();
create trigger t_classes    before update on cpa.classes           for each row execute function cpa.touch_updated_at();
create trigger t_students   before update on cpa.students          for each row execute function cpa.touch_updated_at();
create trigger t_exams      before update on cpa.exams             for each row execute function cpa.touch_updated_at();
create trigger t_graded     before update on cpa.graded_exams      for each row execute function cpa.touch_updated_at();
create trigger t_subjective before update on cpa.subjective_scores for each row execute function cpa.touch_updated_at();

-- ---------- Papéis ----------
create or replace function cpa.is_admin() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from cpa.teachers t
                 where t.id = (select auth.uid()) and t.role = 'admin' and t.active);
$$;

create or replace function cpa.is_teacher() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from cpa.teachers t where t.id = (select auth.uid()) and t.active);
$$;

-- Primeiro acesso: o professor (já logado) cria o próprio perfil. Vira admin se o e-mail estiver em admin_emails.
create or replace function cpa.register_me(p_full_name text) returns cpa.teachers
language plpgsql security definer set search_path = '' as $$
declare
  v_uid   uuid := auth.uid();
  v_email text;
  v_row   cpa.teachers;
begin
  if v_uid is null then raise exception 'Faça login primeiro.'; end if;
  select lower(u.email) into v_email from auth.users u where u.id = v_uid;
  insert into cpa.teachers (id, full_name, email, role)
  values (v_uid, btrim(p_full_name), v_email,
          case when exists (select 1 from cpa.admin_emails a where a.email = v_email) then 'admin' else 'professor' end)
  on conflict (id) do update set full_name = excluded.full_name
  returning * into v_row;
  return v_row;
end $$;

revoke all on function cpa.register_me(text) from public, anon;
revoke all on function cpa.is_admin() from public, anon;
revoke all on function cpa.is_teacher() from public, anon;
revoke all on function cpa.touch_updated_at() from public, anon;
grant execute on function cpa.register_me(text) to authenticated;
grant execute on function cpa.is_admin(), cpa.is_teacher() to authenticated;

-- ---------- Segurança (RLS) ----------
alter table cpa.teachers          enable row level security;
alter table cpa.admin_emails      enable row level security;
alter table cpa.classes           enable row level security;
alter table cpa.students          enable row level security;
alter table cpa.exams             enable row level security;
alter table cpa.exam_questions    enable row level security;
alter table cpa.graded_exams      enable row level security;
alter table cpa.subjective_scores enable row level security;

grant select, insert, update, delete on all tables in schema cpa to authenticated;
grant all on all tables in schema cpa to service_role;

-- Professores: cada um vê/edita o próprio perfil; admin vê todos e muda papéis.
create policy teachers_select on cpa.teachers for select to authenticated
  using (id = (select auth.uid()) or (select cpa.is_admin()));
create policy teachers_update on cpa.teachers for update to authenticated
  using (id = (select auth.uid()) or (select cpa.is_admin()))
  with check ((select cpa.is_admin()) or (id = (select auth.uid()) and role = 'professor'));

create policy admin_emails_admin on cpa.admin_emails for all to authenticated
  using ((select cpa.is_admin())) with check ((select cpa.is_admin()));

-- Turmas e alunos: todos os professores leem; só o admin cadastra/edita.
create policy classes_read  on cpa.classes for select to authenticated using ((select cpa.is_teacher()));
create policy classes_write on cpa.classes for all    to authenticated
  using ((select cpa.is_admin())) with check ((select cpa.is_admin()));
create policy students_read  on cpa.students for select to authenticated using ((select cpa.is_teacher()));
create policy students_write on cpa.students for all    to authenticated
  using ((select cpa.is_admin())) with check ((select cpa.is_admin()));

-- Avaliações: o professor dono faz tudo; o admin pode ver todas.
create policy exams_owner on cpa.exams for all to authenticated
  using (teacher_id = (select auth.uid())) with check (teacher_id = (select auth.uid()));
create policy exams_admin_read on cpa.exams for select to authenticated using ((select cpa.is_admin()));

create policy questions_owner on cpa.exam_questions for all to authenticated
  using (exists (select 1 from cpa.exams e where e.id = exam_id and e.teacher_id = (select auth.uid())))
  with check (exists (select 1 from cpa.exams e where e.id = exam_id and e.teacher_id = (select auth.uid())));
create policy questions_admin_read on cpa.exam_questions for select to authenticated using ((select cpa.is_admin()));

create policy graded_owner on cpa.graded_exams for all to authenticated
  using (teacher_id = (select auth.uid()))
  with check (teacher_id = (select auth.uid())
              and exists (select 1 from cpa.exams e where e.id = exam_id and e.teacher_id = (select auth.uid())));
create policy graded_admin_read on cpa.graded_exams for select to authenticated using ((select cpa.is_admin()));

create policy subjective_owner on cpa.subjective_scores for all to authenticated
  using (teacher_id = (select auth.uid()))
  with check (teacher_id = (select auth.uid())
              and exists (select 1 from cpa.exams e where e.id = exam_id and e.teacher_id = (select auth.uid())));
create policy subjective_admin_read on cpa.subjective_scores for select to authenticated using ((select cpa.is_admin()));

-- Administrador inicial: quem se cadastrar com este e-mail vira admin (turmas e alunos).
-- Cadastre o e-mail do administrador no SQL Editor do Supabase (não fica no GitHub):
--   insert into cpa.admin_emails (email) values ('seu-email@exemplo.com') on conflict do nothing;
