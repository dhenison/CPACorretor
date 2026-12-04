-- =====================================================================
-- CPA Avaliação: correção de provas (leitor de gabarito) sem erro de permissão.
-- * O dono da avaliação corrige e vê TODAS as correções dela (mesmo as feitas pelo admin).
-- * O administrador pode corrigir qualquer avaliação (ex.: ajudando um professor).
-- * Professor continua sem acesso às avaliações dos outros professores.
-- =====================================================================

drop policy if exists graded_owner        on cpa.graded_exams;
drop policy if exists graded_admin_read   on cpa.graded_exams;
drop policy if exists graded_admin_delete on cpa.graded_exams;
drop policy if exists graded_exam_owner   on cpa.graded_exams;
drop policy if exists graded_admin_all    on cpa.graded_exams;

create policy graded_exam_owner on cpa.graded_exams for all to authenticated
  using (exists (select 1 from cpa.exams e where e.id = exam_id and e.teacher_id = (select auth.uid())))
  with check (exists (select 1 from cpa.exams e where e.id = exam_id and e.teacher_id = (select auth.uid())));
create policy graded_admin_all on cpa.graded_exams for all to authenticated
  using ((select cpa.is_admin())) with check ((select cpa.is_admin()));

drop policy if exists subjective_owner        on cpa.subjective_scores;
drop policy if exists subjective_admin_read   on cpa.subjective_scores;
drop policy if exists subjective_admin_delete on cpa.subjective_scores;
drop policy if exists subjective_exam_owner   on cpa.subjective_scores;
drop policy if exists subjective_admin_all    on cpa.subjective_scores;

create policy subjective_exam_owner on cpa.subjective_scores for all to authenticated
  using (exists (select 1 from cpa.exams e where e.id = exam_id and e.teacher_id = (select auth.uid())))
  with check (exists (select 1 from cpa.exams e where e.id = exam_id and e.teacher_id = (select auth.uid())));
create policy subjective_admin_all on cpa.subjective_scores for all to authenticated
  using ((select cpa.is_admin())) with check ((select cpa.is_admin()));
