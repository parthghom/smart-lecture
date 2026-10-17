-- Store one teacher voice embedding per subject. The source recording is never
-- stored. Access is limited to the owner of the parent subject.

create table if not exists public.teacher_voice_profiles (
  subject_id bigint primary key
    references public.subjects (id) on delete cascade,
  embedding jsonb not null,
  enrolled_at timestamptz not null default now(),
  constraint teacher_voice_embedding_is_array
    check (jsonb_typeof(embedding) = 'array')
);

comment on table public.teacher_voice_profiles is
  'Subject-scoped teacher voice embeddings; raw enrollment audio is not stored.';

alter table public.teacher_voice_profiles enable row level security;

drop policy if exists teacher_voice_profiles_owner_select
  on public.teacher_voice_profiles;
create policy teacher_voice_profiles_owner_select
  on public.teacher_voice_profiles
  for select to authenticated
  using (
    exists (
      select 1 from public.subjects s
      where s.id = teacher_voice_profiles.subject_id
        and s.user_id = auth.uid()
    )
  );

drop policy if exists teacher_voice_profiles_owner_insert
  on public.teacher_voice_profiles;
create policy teacher_voice_profiles_owner_insert
  on public.teacher_voice_profiles
  for insert to authenticated
  with check (
    exists (
      select 1 from public.subjects s
      where s.id = teacher_voice_profiles.subject_id
        and s.user_id = auth.uid()
    )
  );

drop policy if exists teacher_voice_profiles_owner_update
  on public.teacher_voice_profiles;
create policy teacher_voice_profiles_owner_update
  on public.teacher_voice_profiles
  for update to authenticated
  using (
    exists (
      select 1 from public.subjects s
      where s.id = teacher_voice_profiles.subject_id
        and s.user_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.subjects s
      where s.id = teacher_voice_profiles.subject_id
        and s.user_id = auth.uid()
    )
  );

drop policy if exists teacher_voice_profiles_owner_delete
  on public.teacher_voice_profiles;
create policy teacher_voice_profiles_owner_delete
  on public.teacher_voice_profiles
  for delete to authenticated
  using (
    exists (
      select 1 from public.subjects s
      where s.id = teacher_voice_profiles.subject_id
        and s.user_id = auth.uid()
    )
  );

grant select, insert, update, delete
  on public.teacher_voice_profiles to authenticated;
