begin;

create schema if not exists sentinelx_connector;
create table if not exists sentinelx_connector.breaker_actions (
    application_id uuid not null,
    action_id uuid not null,
    active boolean not null,
    primary key (application_id, action_id)
);
revoke all on schema sentinelx_connector from public, anon, authenticated;
grant usage on schema sentinelx_connector to service_role;
grant select, insert, update on sentinelx_connector.breaker_actions to service_role;

create or replace function public.sentinelx_breaker_change(p_application_id uuid, p_action_id uuid, p_apply boolean)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
    if p_apply then
        insert into sentinelx_connector.breaker_actions as existing values (p_application_id, p_action_id, true)
        on conflict (application_id, action_id) do update set active = true where existing.active;
        return found;
    end if;
    insert into sentinelx_connector.breaker_actions values (p_application_id, p_action_id, false)
    on conflict (application_id, action_id) do update set active = false;
    return true;
end;
$$;

create or replace function public.sentinelx_breaker_open(p_application_id uuid)
returns boolean language sql stable security invoker set search_path = '' as $$
    select exists (select 1 from sentinelx_connector.breaker_actions where application_id = p_application_id and active);
$$;

revoke execute on function public.sentinelx_breaker_change(uuid, uuid, boolean) from public, anon, authenticated;
revoke execute on function public.sentinelx_breaker_open(uuid) from public, anon, authenticated;
grant execute on function public.sentinelx_breaker_change(uuid, uuid, boolean) to service_role;
grant execute on function public.sentinelx_breaker_open(uuid) to service_role;

commit;
