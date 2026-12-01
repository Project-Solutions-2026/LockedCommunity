-- Run once in Supabase: SQL Editor > New query > paste > Run
-- This community has channels (read-only or members-can-post, chosen by the admin per channel) and support tickets (1 open per member).

create table profiles(
  id uuid primary key references auth.users on delete cascade,
  username text unique not null check (username ~ '^[a-z0-9_]{3,20}$'),
  role text not null default 'member' check (role in ('admin','moderator','member')),
  banned boolean not null default false,
  invite_code text,
  support boolean not null default false
);
create table channels(
  id bigint generated always as identity primary key,
  name text unique not null check (name ~ '^[a-z0-9-]{1,30}$'),
  writable boolean not null default false  -- false: only staff post; true: members can post too
);
create table messages(
  id bigint generated always as identity primary key,
  channel_id bigint not null references channels on delete cascade,
  user_id uuid not null default auth.uid() references profiles,
  username text not null default '',
  body text not null check (length(body) between 1 and 2000),
  created_at timestamptz not null default now()
);
create index on messages(channel_id, id desc);
create table invites(
  code text primary key,
  max_uses int not null check (max_uses between 1 and 100),
  uses int not null default 0,
  label text not null default '',
  created_at timestamptz not null default now()
);
create table tickets(
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references profiles on delete cascade,
  subject text not null check (length(subject) between 1 and 100),
  status text not null default 'open' check (status in ('open','closed')),
  assigned_to uuid references profiles on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create table ticket_messages(
  id bigint generated always as identity primary key,
  ticket_id bigint not null references tickets on delete cascade,
  user_id uuid not null default auth.uid() references profiles,
  username text not null default '',
  body text not null check (length(body) between 1 and 4000),
  created_at timestamptz not null default now()
);
create index on ticket_messages(ticket_id, id);
create index on tickets(user_id, id desc);

alter table profiles enable row level security;
alter table channels enable row level security;
alter table messages enable row level security;
alter table invites enable row level security;
alter table tickets enable row level security;
alter table ticket_messages enable row level security;

create function is_member() returns boolean language sql security definer stable set search_path=public as
$$ select exists(select 1 from profiles where id=auth.uid() and not banned) $$;
create function is_admin() returns boolean language sql security definer stable set search_path=public as
$$ select exists(select 1 from profiles where id=auth.uid() and role='admin' and not banned) $$;
create function is_staff() returns boolean language sql security definer stable set search_path=public as
$$ select exists(select 1 from profiles where id=auth.uid() and role in ('admin','moderator') and not banned) $$;

-- First person to call this becomes admin (the builder can create your admin for you instead).
create function claim_admin(uname text) returns void language plpgsql security definer set search_path=public as $$
begin
  if exists(select 1 from profiles where role='admin') then raise exception 'An admin already exists'; end if;
  insert into profiles(id,username,role) values (auth.uid(), lower(uname), 'admin');
  insert into channels(name) values ('general');
end $$;

create function join_community(uname text, invite text) returns void language plpgsql security definer set search_path=public as $$
begin
  update invites set uses=uses+1 where code=invite and uses<max_uses;
  if not found then raise exception 'Invite code is invalid or used up'; end if;
  insert into profiles(id,username,invite_code) values (auth.uid(), lower(uname), invite);
end $$;

-- Username is stamped by the database so nobody can fake it
create function stamp_username() returns trigger language plpgsql security definer set search_path=public as $$
begin new.username := (select username from profiles where id=auth.uid()); return new; end $$;
create trigger messages_stamp before insert on messages for each row execute function stamp_username();

-- Support tickets: only the admin, and moderators the admin has given ticket access, can see everyone's tickets.
create function is_support() returns boolean language sql security definer stable set search_path=public as
$$ select exists(select 1 from profiles where id=auth.uid() and not banned and (role='admin' or (role='moderator' and support))) $$;

create function open_ticket(subject text, body text) returns bigint language plpgsql security definer set search_path=public as $$
declare tid bigint;
begin
  if not is_member() then raise exception 'Not a member'; end if;
  if (select count(*) from tickets where user_id=auth.uid() and status='open')>=1 then
    raise exception 'You already have an open ticket. Please wait for a reply, or close it, before opening another.'; end if;
  insert into tickets(user_id,subject) values (auth.uid(), left(trim(subject),100)) returning id into tid;
  insert into ticket_messages(ticket_id,user_id,body) values (tid, auth.uid(), body);
  return tid;
end $$;

create function stamp_ticket_message() returns trigger language plpgsql security definer set search_path=public as $$
begin
  new.username := (select username from profiles where id=auth.uid());
  update tickets set updated_at=now() where id=new.ticket_id;
  return new;
end $$;
create trigger ticket_messages_stamp before insert on ticket_messages for each row execute function stamp_ticket_message();

-- Delegation: the admin can hand a ticket to one moderator, who can then see and answer just that ticket.
create function handles_ticket(tid bigint) returns boolean language sql security definer stable set search_path=public as
$$ select is_support() or exists(select 1 from tickets where id=tid and assigned_to=auth.uid() and is_staff()) $$;

create function guard_ticket_update() returns trigger language plpgsql security definer set search_path=public as $$
begin
  if new.user_id is distinct from old.user_id or new.subject is distinct from old.subject then raise exception 'Tickets cannot be edited'; end if;
  if new.assigned_to is distinct from old.assigned_to then
    if not is_admin() then raise exception 'Only the admin can assign tickets'; end if;
    if new.assigned_to is not null and not exists(select 1 from profiles where id=new.assigned_to and role='moderator' and not banned) then
      raise exception 'Tickets can only be assigned to moderators'; end if;
  end if;
  return new;
end $$;
create trigger tickets_guard before update on tickets for each row execute function guard_ticket_update();

-- If someone stops being a moderator, their assigned tickets go back to unassigned.
create function release_tickets() returns trigger language plpgsql security definer set search_path=public as $$
begin
  if old.role='moderator' and new.role<>'moderator' then update tickets set assigned_to=null where assigned_to=new.id; end if;
  return new;
end $$;
create trigger profiles_release after update of role on profiles for each row execute function release_tickets();

create policy "read profiles" on profiles for select using (is_member() or id=auth.uid());
create policy "admin edits profiles" on profiles for update using (is_admin()) with check (is_admin());
create policy "read channels" on channels for select using (is_member());
create policy "admin adds channels" on channels for insert with check (is_admin());
create policy "admin removes channels" on channels for delete using (is_admin());
create policy "admin edits channels" on channels for update using (is_admin()) with check (is_admin());
create policy "read messages" on messages for select using (is_member());
-- Admins and moderators can post anywhere. Members can post only in channels the admin marked writable.
create policy "post messages" on messages for insert with check (user_id=auth.uid() and (is_staff() or (is_member() and exists(select 1 from channels c where c.id=channel_id and c.writable))));
create policy "staff delete messages" on messages for delete using (is_staff());
create policy "admin invites" on invites for all using (is_admin()) with check (is_admin());
create policy "read tickets" on tickets for select using (is_member() and (user_id=auth.uid() or is_support() or (assigned_to=auth.uid() and is_staff())));
create policy "support updates tickets" on tickets for update using (is_support() or (assigned_to=auth.uid() and is_staff())) with check (is_support() or (assigned_to=auth.uid() and is_staff()));
create policy "read ticket messages" on ticket_messages for select using (is_member() and exists(select 1 from tickets t where t.id=ticket_id and (t.user_id=auth.uid() or handles_ticket(t.id))));
create policy "reply to tickets" on ticket_messages for insert with check (is_member() and user_id=auth.uid() and exists(select 1 from tickets t where t.id=ticket_id and t.status='open' and (t.user_id=auth.uid() or handles_ticket(t.id))));

alter publication supabase_realtime add table messages, channels, profiles, tickets, ticket_messages;
