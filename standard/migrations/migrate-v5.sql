-- Run ONLY if you already set up an earlier version. Adds the support ticket system (every community has one).
alter table profiles add column if not exists support boolean not null default false;
create table if not exists tickets(
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references profiles on delete cascade,
  subject text not null check (length(subject) between 1 and 100),
  status text not null default 'open' check (status in ('open','closed')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create table if not exists ticket_messages(
  id bigint generated always as identity primary key,
  ticket_id bigint not null references tickets on delete cascade,
  user_id uuid not null default auth.uid() references profiles,
  username text not null default '',
  body text not null check (length(body) between 1 and 4000),
  created_at timestamptz not null default now()
);
create index if not exists tk_msg_idx on ticket_messages(ticket_id, id);
create index if not exists tk_user_idx on tickets(user_id, id desc);
alter table tickets enable row level security;
alter table ticket_messages enable row level security;

-- Support tickets: only the admin, and moderators the admin has given ticket access, can see everyone's tickets.
create or replace function is_support() returns boolean language sql security definer stable set search_path=public as
$$ select exists(select 1 from profiles where id=auth.uid() and not banned and (role='admin' or (role='moderator' and support))) $$;

create or replace function open_ticket(subject text, body text) returns bigint language plpgsql security definer set search_path=public as $$
declare tid bigint;
begin
  if not is_member() then raise exception 'Not a member'; end if;
  if (select count(*) from tickets where user_id=auth.uid() and status='open')>=5 then
    raise exception 'You already have 5 open tickets. Please wait for a reply or ask support to close one.'; end if;
  insert into tickets(user_id,subject) values (auth.uid(), left(trim(subject),100)) returning id into tid;
  insert into ticket_messages(ticket_id,user_id,body) values (tid, auth.uid(), body);
  return tid;
end $$;

create or replace function stamp_ticket_message() returns trigger language plpgsql security definer set search_path=public as $$
begin
  new.username := (select username from profiles where id=auth.uid());
  update tickets set updated_at=now() where id=new.ticket_id;
  return new;
end $$;
drop trigger if exists ticket_messages_stamp on ticket_messages;
create trigger ticket_messages_stamp before insert on ticket_messages for each row execute function stamp_ticket_message();
drop policy if exists "read tickets" on tickets;
create policy "read tickets" on tickets for select using (is_member() and (user_id=auth.uid() or is_support()));
drop policy if exists "support updates tickets" on tickets;
create policy "support updates tickets" on tickets for update using (is_support()) with check (is_support());
drop policy if exists "read ticket messages" on ticket_messages;
create policy "read ticket messages" on ticket_messages for select using (is_member() and exists(select 1 from tickets t where t.id=ticket_id and (t.user_id=auth.uid() or is_support())));
drop policy if exists "reply to tickets" on ticket_messages;
create policy "reply to tickets" on ticket_messages for insert with check (is_member() and user_id=auth.uid() and exists(select 1 from tickets t where t.id=ticket_id and t.status='open' and (t.user_id=auth.uid() or is_support())));
do $$ begin alter publication supabase_realtime add table tickets; exception when duplicate_object then null; end $$;
do $$ begin alter publication supabase_realtime add table ticket_messages; exception when duplicate_object then null; end $$;
