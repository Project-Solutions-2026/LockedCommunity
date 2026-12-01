-- Upgrade to v8: per-channel "members can post" setting, and 1 open ticket per member.
-- Safe to run once on a database created from an earlier version.
alter table channels add column if not exists writable boolean not null default false;
drop policy if exists "staff post messages" on messages;
drop policy if exists "post messages" on messages;
create policy "post messages" on messages for insert with check (user_id=auth.uid() and (is_staff() or (is_member() and exists(select 1 from channels c where c.id=channel_id and c.writable))));
drop policy if exists "admin edits channels" on channels;
create policy "admin edits channels" on channels for update using (is_admin()) with check (is_admin());
create or replace function open_ticket(subject text, body text) returns bigint language plpgsql security definer set search_path=public as $$
declare tid bigint;
begin
  if not is_member() then raise exception 'Not a member'; end if;
  if (select count(*) from tickets where user_id=auth.uid() and status='open')>=1 then
    raise exception 'You already have an open ticket. Please wait for a reply, or close it, before opening another.'; end if;
  insert into tickets(user_id,subject) values (auth.uid(), left(trim(subject),100)) returning id into tid;
  insert into ticket_messages(ticket_id,user_id,body) values (tid, auth.uid(), body);
  return tid;
end $$;
