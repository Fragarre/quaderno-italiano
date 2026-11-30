create table if not exists study_items (
  id uuid primary key default gen_random_uuid(),
  owner_id text not null default 'legacy-single-user',
  section text not null check (section in ('Grammatica','Verbi','Vocabolario','Espressioni')),
  italian text not null,
  translation text,
  note text,
  conjugations jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists study_items_section_italian_idx on study_items (section, italian);
create index if not exists study_items_owner_section_idx on study_items (owner_id, section, italian);

create table if not exists library_profiles (
  owner_id text primary key,
  is_template boolean not null default false,
  initialized_at timestamptz,
  created_at timestamptz not null default now()
);
