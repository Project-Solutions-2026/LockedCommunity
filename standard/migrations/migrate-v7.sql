-- Run ONLY if you already set up an earlier version. Lets the admin delegate a ticket to one moderator.
alter table tickets add column if not exists assigned_to uuid references profiles on delete set null;

-- Delegation: the admin can hand a ticket to one moderator, who can then see and answer just that ticket.
create or replace function handles_ticket(tid bigint) returns boolean language sql security definer stable set search_path=public as
$$ select is_support() or exists(select 1 from tickets where id=tid and assigned_to=auth.uid() and is_staff()) $$;

create or replace function guard_ticket_update() returns trigger language plpgsql security definer set search_path=public as $$
begin
  if new.user_id is distinct from old.user_id or new.subject is distinct from old.subject then raise exception 'Tickets cannot be edited'; end if;
  if new.assigned_to is distinct from old.assigned_to then
    if not is_admin() then raise exception 'Only the admin can assign tickets'; end if;
    if new.assigned_to is not null and not exists(select 1 from profiles where id=new.assigned_to and role='moderator' and not banned) then
      raise exception 'Tickets can only be assigned to moderators'; end if;
  end if;
  return new;
end $$;
drop trigger if exists tickets_guard on tickets;
create trigger tickets_guard before update on tickets for each row execute function guard_ticket_update();

-- If someone stops being a moderator, their assigned tickets go back to unassigned.
create or replace function release_tickets() returns trigger language plpgsql security definer set search_path=public as $$
begin
  if old.role='moderator' and new.role<>'moderator' then update tickets set assigned_to=null where assigned_to=new.id; end if;
  return new;
end $$;
drop trigger if exists profiles_release on profiles;
create trigger profiles_release after update of role on profiles for each row execute function release_tickets();
drop policy if exists "read tickets" on tickets;
create policy "read tickets" on tickets for select using (is_member() and (user_id=auth.uid() or is_support() or (assigned_to=auth.uid() and is_staff())));
drop policy if exists "support updates tickets" on tickets;
create policy "support updates tickets" on tickets for update using (is_support() or (assigned_to=auth.uid() and is_staff())) with check (is_support() or (assigned_to=auth.uid() and is_staff()));
drop policy if exists "read ticket messages" on ticket_messages;
create policy "read ticket messages" on ticket_messages for select using (is_member() and exists(select 1 from tickets t where t.id=ticket_id and (t.user_id=auth.uid() or handles_ticket(t.id))));
drop policy if exists "reply to tickets" on ticket_messages;
create policy "reply to tickets" on ticket_messages for insert with check (is_member() and user_id=auth.uid() and exists(select 1 from tickets t where t.id=ticket_id and t.status='open' and (t.user_id=auth.uid() or handles_ticket(t.id))));
