create table if not exists library_profiles (
  owner_id text primary key,
  is_template boolean not null default false,
  initialized_at timestamptz,
  created_at timestamptz not null default now()
);

-- Seed the current largest library as the initial template. The app keeps this
-- pointer aligned with ADMIN_EMAIL on subsequent administrator logins.
with source as (
  select owner_id
  from study_items
  group by owner_id
  order by count(*) desc
  limit 1
)
insert into library_profiles (owner_id, is_template)
select owner_id, true from source
on conflict (owner_id) do update set is_template = true;
