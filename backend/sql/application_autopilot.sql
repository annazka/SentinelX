begin;

alter table public.applications
    add column if not exists autopilot_enabled boolean not null default false,
    add column if not exists autopilot_actions text[] not null default '{}';

-- Serialize owner opt-out and automatic authorization for the application.
create or replace function public.authorize_enabled_application_action(
    p_action_id uuid, p_application_id uuid
) returns boolean
language plpgsql security invoker set search_path = ''
as $$
declare
    enabled boolean;
    allowed_actions text[];
    incident_row public.incidents%rowtype;
    action_row public.mitigation_actions%rowtype;
begin
    select autopilot_enabled, autopilot_actions into enabled, allowed_actions
    from public.applications
    where application_id = p_application_id
    for update;
    if enabled is distinct from true then
        return false;
    end if;
    select i.* into incident_row
    from public.incidents i join public.mitigation_actions m on m.incident_id = i.incident_id
    where m.action_id = p_action_id and i.application_id = p_application_id
    for update of i;
    if not found or incident_row.status <> 'awaiting_approval' then
        return false;
    end if;
    select * into action_row from public.mitigation_actions where action_id = p_action_id for update;
    if action_row.status <> 'awaiting_approval' then
        return false;
    end if;
    if not (action_row.action_type = any(allowed_actions)) then
        update public.mitigation_actions
        set status = 'rejected', completed_at = now(), policy_reason = 'Action is not configured for this application Autopilot.'
        where action_id = p_action_id;
        update public.incidents set status = 'escalated' where incident_id = incident_row.incident_id;
        insert into public.audit_logs (application_id, incident_id, actor_type, event_type, details)
        values (p_application_id, incident_row.incident_id, 'system', 'policy_rejected',
            jsonb_build_object('action_id', p_action_id, 'reason', 'Application Autopilot capability not configured'));
        return false;
    end if;
    return public.authorize_autopilot_action(p_action_id, p_application_id);
end;
$$;

revoke execute on function public.authorize_enabled_application_action(uuid, uuid) from public, anon, authenticated;
grant execute on function public.authorize_enabled_application_action(uuid, uuid) to service_role;

commit;
