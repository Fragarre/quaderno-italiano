alter table study_items add column if not exists owner_id text;
update study_items set owner_id = 'legacy-single-user' where owner_id is null;
alter table study_items alter column owner_id set default 'legacy-single-user';
alter table study_items alter column owner_id set not null;
create index if not exists study_items_owner_section_idx on study_items (owner_id, section, italian);
