-- =====================================================================
-- CPA Avaliação: espaçamento das páginas no editor de provas
-- (margens da página 1, espaço depois do cabeçalho e margens das demais).
-- Guardado como JSON em texto; vazio = padrão de 12,7 mm.
-- =====================================================================

alter table cpa.provas add column if not exists spacing text not null default '';
