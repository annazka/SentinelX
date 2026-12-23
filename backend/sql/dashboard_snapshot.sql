begin;

create or replace function public.get_dashboard_snapshot(p_application_id uuid, p_owner_id uuid)
returns jsonb
language plpgsql stable security invoker set search_path = ''
as $$
declare
    application_data jsonb;
begin
    select jsonb_build_object('application_id', application_id, 'name', name, 'created_at', created_at)
    into application_data from public.applications
    where application_id = p_application_id and owner_id = p_owner_id;
    if not found then
        return null;
    end if;

    return (
        with recent_incidents as (
            select * from public.incidents where application_id = p_application_id
            order by detected_at desc, incident_id limit 100
        ), scoped_actions as (
            select m.*, i.application_id, i.agent_id
            from public.mitigation_actions m join recent_incidents i on i.incident_id = m.incident_id
        ), recent_logs as (
            select event_id, application_id, agent_id, timestamp, received_at, level, source,
                left(message, 4096) as message, length(message) > 4096 as message_truncated
            from public.logs where application_id = p_application_id
            order by received_at desc, event_id desc limit 100
        )
        select jsonb_build_object(
            'application', application_data,
            'agents', coalesce((select jsonb_agg(jsonb_build_object(
                'application_id', application_id, 'agent_id', agent_id, 'status', status,
                'last_seen_at', last_seen_at, 'revoked_at', revoked_at
            ) order by created_at desc, agent_id) from public.agents where application_id = p_application_id), '[]'::jsonb),
            'logs', coalesce((select jsonb_agg(to_jsonb(l) order by l.received_at desc, l.event_id desc) from recent_logs l), '[]'::jsonb),
            'incidents', coalesce((select jsonb_agg(to_jsonb(i) order by i.detected_at desc, i.incident_id) from recent_incidents i), '[]'::jsonb),
            'actions', coalesce((select jsonb_agg(to_jsonb(m) order by m.created_at desc, m.action_id) from scoped_actions m), '[]'::jsonb),
            'approvals', coalesce((select jsonb_agg(to_jsonb(a) order by a.timestamp desc, a.approval_id)
                from public.approvals a join scoped_actions m on m.action_id = a.action_id), '[]'::jsonb),
            'verification_results', coalesce((select jsonb_agg(to_jsonb(v) order by v.timestamp desc, v.verification_id)
                from public.verification_results v join scoped_actions m on m.action_id = v.action_id), '[]'::jsonb)
        )
    );
end;
$$;

revoke execute on function public.get_dashboard_snapshot(uuid, uuid) from public, anon, authenticated;
grant execute on function public.get_dashboard_snapshot(uuid, uuid) to service_role;

commit;
