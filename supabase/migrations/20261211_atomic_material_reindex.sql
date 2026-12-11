-- ============================================================================
-- Atomic Staged Re-indexing for material_embeddings
--
-- SAFE PROPERTIES
--   * Non-destructive: preserves all existing material_embeddings rows as active.
--   * Adds staging columns (index_run_id, is_active) so failed batch uploads
--     never overwrite or partially delete the currently active index.
--   * Updates match_materials() to query only active chunks (is_active = true).
--   * Adds SECURITY INVOKER activate_material_index() RPC to atomically swap
--     a completed staging run into active status in a single transaction.
-- ============================================================================

-- 1. Add staging columns (existing rows default to active)
alter table public.material_embeddings
  add column if not exists index_run_id text,
  add column if not exists is_active boolean not null default true;

-- 2. Replace table-wide unique constraints with partial unique indexes so
--    active chunks and staged runs can coexist safely without collisions.
alter table public.material_embeddings
  drop constraint if exists unique_subject_chunk,
  drop constraint if exists unique_lecture_chunk;

create unique index if not exists unique_active_subject_chunk
  on public.material_embeddings (subject_material_id, chunk_index)
  where is_active;

create unique index if not exists unique_active_lecture_chunk
  on public.material_embeddings (lecture_material_id, chunk_index)
  where is_active;

create unique index if not exists unique_staged_subject_chunk
  on public.material_embeddings (subject_material_id, index_run_id, chunk_index)
  where not is_active and index_run_id is not null;

create unique index if not exists unique_staged_lecture_chunk
  on public.material_embeddings (lecture_material_id, index_run_id, chunk_index)
  where not is_active and index_run_id is not null;

create index if not exists material_embeddings_run_idx
  on public.material_embeddings (index_run_id)
  where not is_active;

-- 3. Ensure authenticated users can update their own rows (for activation)
drop policy if exists material_embeddings_own_update on public.material_embeddings;
create policy material_embeddings_own_update on public.material_embeddings
  as permissive for update
  to authenticated
  using (
    (subject_material_id is not null and exists (
      select 1 from public.subject_materials sm
      join public.subjects s on s.id = sm.subject_id
      where sm.id = material_embeddings.subject_material_id
        and s.user_id = auth.uid()
    ))
    or
    (lecture_material_id is not null and exists (
      select 1 from public.lecture_materials lm
      join public.lectures l on l.id = lm.lecture_id
      join public.subjects s on s.id = l.subject_id
      where lm.id = material_embeddings.lecture_material_id
        and s.user_id = auth.uid()
    ))
  )
  with check (
    (subject_material_id is not null and exists (
      select 1 from public.subject_materials sm
      join public.subjects s on s.id = sm.subject_id
      where sm.id = material_embeddings.subject_material_id
        and s.user_id = auth.uid()
    ))
    or
    (lecture_material_id is not null and exists (
      select 1 from public.lecture_materials lm
      join public.lectures l on l.id = lm.lecture_id
      join public.subjects s on s.id = l.subject_id
      where lm.id = material_embeddings.lecture_material_id
        and s.user_id = auth.uid()
    ))
  );

revoke update on table public.material_embeddings from authenticated;
grant select, insert, delete on table public.material_embeddings to authenticated;
grant update (is_active) on table public.material_embeddings to authenticated;

-- 4. Update match_materials() to only search active chunks
create or replace function match_materials(
  query_embedding vector(768),
  match_threshold float,
  match_count int,
  filter_subject_id bigint
)
returns table (
  id bigint,
  content text,
  chunk_index integer,
  subject_material_id bigint,
  lecture_material_id bigint,
  page_number integer,
  slide_number integer,
  similarity float
)
language sql stable
as $$
  select
    me.id,
    me.content,
    me.chunk_index,
    me.subject_material_id,
    me.lecture_material_id,
    me.page_number,
    me.slide_number,
    1 - (me.embedding <=> query_embedding) as similarity
  from public.material_embeddings me
  left join public.subject_materials sm on sm.id = me.subject_material_id
  left join public.lecture_materials lm on lm.id = me.lecture_material_id
  left join public.lectures l on l.id = lm.lecture_id
  where me.is_active = true
    and 1 - (me.embedding <=> query_embedding) > match_threshold
    and (
      sm.subject_id = filter_subject_id
      or l.subject_id = filter_subject_id
    )
  order by similarity desc
  limit match_count;
$$;

revoke execute on function public.match_materials(
  vector(768), double precision, integer, bigint
) from public, anon;

grant execute on function public.match_materials(
  vector(768), double precision, integer, bigint
) to authenticated, service_role;

-- 5. Atomic activation RPC (SECURITY INVOKER so RLS applies to caller)
create or replace function public.activate_material_index(
  p_material_type text,
  p_material_id bigint,
  p_index_run_id text
)
returns integer
language plpgsql
as $$
declare
  v_activated_count integer := 0;
begin
  if p_material_type is null or p_material_type not in ('subject', 'lecture') then
    raise exception 'Invalid material_type: %', p_material_type;
  end if;

  if p_material_id is null then
    raise exception 'p_material_id must not be null';
  end if;

  if p_index_run_id is null or length(trim(p_index_run_id)) = 0 then
    raise exception 'p_index_run_id must not be empty';
  end if;

  -- Serialize concurrent activations for the same (material_type, material_id)
  perform pg_advisory_xact_lock(
    hashtextextended('activate_material_index:' || p_material_type || ':' || p_material_id::text, 0)
  );

  if p_material_type = 'subject' then
    if not exists (
      select 1 from public.material_embeddings
      where subject_material_id = p_material_id
        and index_run_id = p_index_run_id
        and is_active = false
    ) then
      raise exception 'No staged chunks found for subject_material_id=% run=%', p_material_id, p_index_run_id;
    end if;

    delete from public.material_embeddings
    where subject_material_id = p_material_id
      and is_active = true;

    update public.material_embeddings
    set is_active = true
    where subject_material_id = p_material_id
      and index_run_id = p_index_run_id
      and is_active = false;
  else
    if not exists (
      select 1 from public.material_embeddings
      where lecture_material_id = p_material_id
        and index_run_id = p_index_run_id
        and is_active = false
    ) then
      raise exception 'No staged chunks found for lecture_material_id=% run=%', p_material_id, p_index_run_id;
    end if;

    delete from public.material_embeddings
    where lecture_material_id = p_material_id
      and is_active = true;

    update public.material_embeddings
    set is_active = true
    where lecture_material_id = p_material_id
      and index_run_id = p_index_run_id
      and is_active = false;
  end if;

  get diagnostics v_activated_count = row_count;
  if v_activated_count <= 0 then
    raise exception 'Activation updated 0 rows for % % run=%', p_material_type, p_material_id, p_index_run_id;
  end if;

  return v_activated_count;
end;
$$;

revoke execute on function public.activate_material_index(
  text, bigint, text
) from public, anon;

grant execute on function public.activate_material_index(
  text, bigint, text
) to authenticated, service_role;
