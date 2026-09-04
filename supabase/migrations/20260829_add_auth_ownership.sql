-- ============================================================================
-- Safe, idempotent replacement for 20260829_add_auth_ownership.sql
--
-- WHY THIS FILE EXISTS
--   The original 20260829_add_auth_ownership.sql must NOT be run against a
--   database that already holds real user data. It contains:
--
--     line 12:  delete from public.subjects;            -- DESTRUCTIVE
--     line 19:  alter column user_id set not null;      -- fails if any row is unowned
--
--   and it is not re-runnable (bare `add column` / `create policy` error on a
--   second run). This file fixes all three problems.
--
-- GUARANTEES
--   * Contains NO delete, truncate, drop table, or drop column.
--   * Never invents an owner for an existing subject.
--   * Safe to run repeatedly (idempotent).
--   * Does not use service_role and does not bypass RLS.
--
-- ORDER OF OPERATIONS
--   1. Run STEP 1 (schema) and STEP 2 (RLS + policies). Both are safe.
--   2. Run the INSPECTION block below.
--   3. Assign owners manually for any unowned subjects (STEP 3).
--   4. Only then run STEP 4 to enforce NOT NULL.
-- ============================================================================


-- ============================================================================
-- STEP 1 — Ownership column (safe, idempotent)
-- ============================================================================
-- Added as NULLABLE on purpose. `set not null` is deferred to STEP 4 so that
-- this script can never fail part-way, and so no row is ever deleted to satisfy
-- the constraint.

alter table public.subjects
  add column if not exists user_id uuid references auth.users (id) on delete cascade;

-- Helpful for auditing ownership in the dashboard / SQL editor.
comment on column public.subjects.user_id is
  'Owner of this subject. Lectures and materials inherit ownership through it.';


-- ============================================================================
-- STEP 2 — Row-level security (safe, idempotent)
-- ============================================================================
-- Note on behaviour: once RLS is enabled, a table with NO matching policy
-- denies access rather than allowing it. Unowned subjects (user_id IS NULL)
-- therefore become invisible to every user immediately — they are hidden, never
-- deleted, and reappear for the correct owner as soon as STEP 3 assigns them.

alter table public.subjects          enable row level security;
alter table public.lectures          enable row level security;
alter table public.subject_materials enable row level security;
alter table public.lecture_materials enable row level security;

-- Drop-then-create keeps this block re-runnable. Only this project's own
-- policies are touched.

-- ---- subjects: owner-only --------------------------------------------------
drop policy if exists subjects_own_select on public.subjects;
create policy subjects_own_select on public.subjects
  for select using (auth.uid() = user_id);

drop policy if exists subjects_own_insert on public.subjects;
create policy subjects_own_insert on public.subjects
  for insert with check (auth.uid() = user_id);

drop policy if exists subjects_own_update on public.subjects;
create policy subjects_own_update on public.subjects
  for update using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists subjects_own_delete on public.subjects;
create policy subjects_own_delete on public.subjects
  for delete using (auth.uid() = user_id);

-- ---- lectures: via parent subject ------------------------------------------
drop policy if exists lectures_own_select on public.lectures;
create policy lectures_own_select on public.lectures
  for select using (
    exists (select 1 from public.subjects s
            where s.id = lectures.subject_id and s.user_id = auth.uid())
  );

drop policy if exists lectures_own_insert on public.lectures;
create policy lectures_own_insert on public.lectures
  for insert with check (
    exists (select 1 from public.subjects s
            where s.id = lectures.subject_id and s.user_id = auth.uid())
  );

drop policy if exists lectures_own_update on public.lectures;
create policy lectures_own_update on public.lectures
  for update using (
    exists (select 1 from public.subjects s
            where s.id = lectures.subject_id and s.user_id = auth.uid())
  ) with check (
    exists (select 1 from public.subjects s
            where s.id = lectures.subject_id and s.user_id = auth.uid())
  );

drop policy if exists lectures_own_delete on public.lectures;
create policy lectures_own_delete on public.lectures
  for delete using (
    exists (select 1 from public.subjects s
            where s.id = lectures.subject_id and s.user_id = auth.uid())
  );

-- ---- subject materials: via subject ----------------------------------------
drop policy if exists subject_materials_own on public.subject_materials;
create policy subject_materials_own on public.subject_materials
  for all using (
    exists (select 1 from public.subjects s
            where s.id = subject_materials.subject_id and s.user_id = auth.uid())
  ) with check (
    exists (select 1 from public.subjects s
            where s.id = subject_materials.subject_id and s.user_id = auth.uid())
  );

-- ---- lecture materials: via lecture -> subject ------------------------------
drop policy if exists lecture_materials_own on public.lecture_materials;
create policy lecture_materials_own on public.lecture_materials
  for all using (
    exists (select 1 from public.lectures l
            join public.subjects s on s.id = l.subject_id
            where l.id = lecture_materials.lecture_id and s.user_id = auth.uid())
  ) with check (
    exists (select 1 from public.lectures l
            join public.subjects s on s.id = l.subject_id
            where l.id = lecture_materials.lecture_id and s.user_id = auth.uid())
  );


-- ============================================================================
-- STEP 3 — INSPECTION (read-only). Run this BEFORE assigning any owner.
-- ============================================================================
-- Nothing below modifies data. It reports exactly which rows need a decision.

-- 3a. Subjects that currently have no owner.
--     Each of these needs a deliberate human decision — this script will not
--     guess an owner for them.
--
-- select s.id            as subject_id,
--        s.name          as subject_name,
--        s.user_id       as current_user_id,
--        s.created_at,
--        (select count(*) from public.lectures l where l.subject_id = s.id) as lecture_count,
--        'unowned — requires manual assignment' as action_required
-- from public.subjects s
-- where s.user_id is null
-- order by s.id;

-- 3b. Candidate owners. Cross-reference 3a against this list by email and by
--     created_at, and decide which user owns which subject.
--
-- select u.id, u.email, u.created_at,
--        (select string_agg(p.provider, ', ')
--         from auth.identities p where p.user_id = u.id) as providers
-- from auth.users u
-- order by u.created_at;

-- 3c. Assign ownership EXPLICITLY, one subject at a time, only once 3a and 3b
--     have been reviewed. Repeat per row — never a blanket update.
--
-- update public.subjects
--    set user_id = '<USER-UUID>'
--  where id = <SUBJECT-ID>
--    and user_id is null;

-- 3d. Confirm nothing unowned remains. Must return 0 before running STEP 4.
--
-- select count(*) as remaining_unowned
-- from public.subjects
-- where user_id is null;


-- ============================================================================
-- STEP 4 — Enforce NOT NULL. Run ONLY after 3d returns 0.
-- ============================================================================
-- Guarded so it cannot fail the script and cannot delete anything.

do $$
declare
  unowned integer;
begin
  select count(*) into unowned from public.subjects where user_id is null;
  if unowned = 0 then
    alter table public.subjects alter column user_id set not null;
    raise notice 'subjects.user_id is now NOT NULL.';
  else
    raise warning
      'Skipped NOT NULL: % subject(s) still have no owner. Complete STEP 3 first.',
      unowned;
  end if;
end $$;


-- ============================================================================
-- VERIFICATION (read-only) — run after applying to confirm the live state.
-- ============================================================================
-- select relname, relrowsecurity, relforcerowsecurity
-- from pg_class
-- where relname in ('subjects','lectures','subject_materials','lecture_materials');
--
-- select tablename, policyname, cmd, qual, with_check
-- from pg_policies
-- where tablename in ('subjects','lectures','subject_materials','lecture_materials')
-- order by tablename, policyname;
--
-- select column_name, data_type, is_nullable
-- from information_schema.columns
-- where table_schema = 'public' and table_name = 'subjects' and column_name = 'user_id';

-- Storage: `course-materials` remains public-read (existing file_url links keep
-- working); writes continue to be enforced through the authenticated backend.
-- Changing storage policies is out of scope for this migration.
