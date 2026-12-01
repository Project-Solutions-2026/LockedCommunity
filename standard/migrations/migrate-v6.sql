-- Run ONLY if you already set up an earlier version.
-- It turns the community into read-only channels (only admins and moderators post) plus support tickets.
-- WARNING: this PERMANENTLY DELETES all direct messages and encryption keys. Make a backup first if unsure.
-- (If you never ran migrate-v5.sql, run that first so tickets exist.)
drop policy if exists "send messages" on messages;
drop policy if exists "delete messages" on messages;
drop policy if exists "staff post messages" on messages;
drop policy if exists "staff delete messages" on messages;
create policy "staff post messages" on messages for insert with check (is_staff() and user_id=auth.uid());
create policy "staff delete messages" on messages for delete using (is_staff());
drop table if exists dms cascade;
drop table if exists user_keys cascade;
drop function if exists set_my_keys(text,text,text);
drop policy if exists "admin edits channels" on channels;
alter table profiles drop column if exists public_key;
alter table channels drop column if exists read_only;
