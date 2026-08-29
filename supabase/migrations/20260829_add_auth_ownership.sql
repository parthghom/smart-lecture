-- Supabase Auth ownership + row-level security
-- Run in the Supabase SQL editor. Review before applying.
--
-- Ownership model: normalized — user_id lives on subjects only; lectures and
-- materials inherit ownership through their parent subject.

-- 1) Add the ownership column to subjects
alter table public.subjects
  add column user_id uuid references auth.users (id) on delete cascade;

-- 2) Existing data: choose ONE of the two options below.
--    (a) Wipe test data (clean slate):
delete from public.subjects;
--    (b) OR backfill to a specific user — replace '<USER-UUID>' with a real
--        id from auth.users, then comment out the delete above:
-- update public.subjects set user_id = '<USER-UUID>';

alter table public.subjects
  alter column user_id set not null;

-- 3) Enable row-level security
alter table public.subjects            enable row level security;
alter table public.lectures            enable row level security;
alter table public.subject_materials   enable row level security;
alter table public.lecture_materials   enable row level security;

-- 4) Policies — subjects: owner-only
create policy subjects_own_select on public.subjects
  for select using (auth.uid() = user_id);
create policy subjects_own_insert on public.subjects
  for insert with check (auth.uid() = user_id);
create policy subjects_own_update on public.subjects
  for update using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy subjects_own_delete on public.subjects
  for delete using (auth.uid() = user_id);

-- 5) Policies — lectures: via parent subject
create policy lectures_own_select on public.lectures for select
  using (exists (select 1 from public.subjects s
                 where s.id = lectures.subject_id and s.user_id = auth.uid()));
create policy lectures_own_insert on public.lectures for insert
  with check (exists (select 1 from public.subjects s
                 where s.id = lectures.subject_id and s.user_id = auth.uid()));
create policy lectures_own_update on public.lectures for update
  using (exists (select 1 from public.subjects s
                 where s.id = lectures.subject_id and s.user_id = auth.uid()));
create policy lectures_own_delete on public.lectures for delete
  using (exists (select 1 from public.subjects s
                 where s.id = lectures.subject_id and s.user_id = auth.uid()));

-- 6) Policies — subject materials: via subject
create policy subject_materials_own on public.subject_materials for all
  using (exists (select 1 from public.subjects s
                 where s.id = subject_materials.subject_id and s.user_id = auth.uid()))
  with check (exists (select 1 from public.subjects s
                 where s.id = subject_materials.subject_id and s.user_id = auth.uid()));

-- 7) Policies — lecture materials: via lecture -> subject
create policy lecture_materials_own on public.lecture_materials for all
  using (exists (select 1 from public.lectures l
                 join public.subjects s on s.id = l.subject_id
                 where l.id = lecture_materials.lecture_id and s.user_id = auth.uid()))
  with check (exists (select 1 from public.lectures l
                 join public.subjects s on s.id = l.subject_id
                 where l.id = lecture_materials.lecture_id and s.user_id = auth.uid()));

-- Storage: `course-materials` stays public-read (existing file_url links keep
-- working); writes are enforced through the authenticated backend.
