-- Run ONLY if you already set up an earlier version. Adds moderators, read-only channels and invite references.
-- (If your project still has the very first version with a "settings" table, run migrate-invites.sql first.)
alter table profiles drop constraint if exists profiles_role_check;
alter table profiles add constraint profiles_role_check check (role in ('admin','moderator','member'));
alter table profiles add column if not exists invite_code text;
alter table channels add column if not exists read_only boolean not null default false;
alter table invites add column if not exists label text not null default '';
create or replace function is_staff() returns boolean language sql security definer stable set search_path=public as
$$ select exists(select 1 from profiles where id=auth.uid() and role in ('admin','moderator') and not banned) $$;
create or replace function join_community(uname text, invite text) returns void language plpgsql security definer set search_path=public as $$
begin
  update invites set uses=uses+1 where code=invite and uses<max_uses;
  if not found then raise exception 'Invite code is invalid or used up'; end if;
  insert into profiles(id,username,invite_code) values (auth.uid(), lower(uname), invite);
end $$;
drop policy if exists "send messages" on messages;
create policy "send messages" on messages for insert with check (
  is_member() and user_id=auth.uid()
  and (is_staff() or not exists(select 1 from channels c where c.id=channel_id and c.read_only)));
drop policy if exists "delete messages" on messages;
create policy "delete messages" on messages for delete using (is_staff() or (is_member() and user_id=auth.uid()));
drop policy if exists "admin edits channels" on channels;
create policy "admin edits channels" on channels for update using (is_admin()) with check (is_admin());
drop policy if exists "admin edits profiles" on profiles;
create policy "admin edits profiles" on profiles for update using (is_admin()) with check (is_admin());
do $$ begin alter publication supabase_realtime add table profiles; exception when duplicate_object then null; end $$;
