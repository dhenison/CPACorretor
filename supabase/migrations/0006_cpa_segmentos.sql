-- =====================================================================
-- CPA Avaliação: turmas de Educação Infantil e Ensino Fundamental I
-- (antes só eram aceitos Ensino Fundamental II e Ensino Médio).
-- As turmas e alunos já cadastrados continuam iguais.
-- =====================================================================

alter table cpa.classes drop constraint if exists classes_segment_check;
alter table cpa.classes add constraint classes_segment_check
  check (segment in ('Educação Infantil', 'Ensino Fundamental I', 'Ensino Fundamental II', 'Ensino Médio'));
