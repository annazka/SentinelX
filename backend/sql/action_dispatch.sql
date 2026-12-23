begin;

alter table public.mitigation_actions add column if not exists dispatched_at timestamptz;
alter table public.mitigation_actions add column if not exists execution_deadline_at timestamptz;

create or replace function public.claim_next_mitigation_action(
    p_application_id uuid, p_agent_id uuid, p_token_hash text
)
returns jsonb
language plpgsql security invoker set search_path = ''
as $$
declare
    agent_row public.agents%rowtype;
    incident_row public.incidents%rowtype;
    action_row public.mitigation_actions%rowtype;
    selected_action_id uuid;
    selected_incident_id uuid;
    permitted_action text;
begin
    select * into agent_row from public.agents
    where agent_id = p_agent_id and application_id = p_application_id
        and token_hash = p_token_hash and revoked_at is null for update;
    if not found then
        return jsonb_build_object('state', 'unauthorized');
    end if;
    if agent_row.status = 'offline' or agent_row.last_seen_at is null
        or agent_row.last_seen_at < now() - interval '120 seconds' then
        return jsonb_build_object('state', 'heartbeat_required');
    end if;

    select m.action_id, i.incident_id into selected_action_id, selected_incident_id
    from public.incidents i join public.mitigation_actions m on m.incident_id = i.incident_id
    where i.application_id = p_application_id and i.agent_id = p_agent_id
        and i.status = 'mitigating' and m.status in ('approved', 'executing')
    order by case when m.status = 'executing' then 0 else 1 end, m.created_at
    limit 1 for update of i;
    if not found then
        return jsonb_build_object('state', 'ok', 'action', null);
    end if;

    select * into incident_row from public.incidents where incident_id = selected_incident_id;
    select * into action_row from public.mitigation_actions where action_id = selected_action_id for update;
    permitted_action := case incident_row.scenario
        when 'authentication_failure' then 'enable_fail_closed'
        when 'database_failure' then 'enter_database_limited_mode'
        when 'external_api_failure' then 'open_circuit_breaker'
        when 'resource_exhaustion' then 'apply_resource_limits'
        when 'sensitive_error_exposure' then 'enable_safe_error_handler'
        when 'transaction_corruption' then 'rollback_failed_transaction'
        when 'race_condition' then 'enforce_idempotency_guard'
        when 'unhandled_exception' then 'enable_exception_validation'
    end;

    -- Recheck the policy and approval at the execution boundary.
    if action_row.action_type is distinct from permitted_action
        or action_row.parameters is distinct from '{}'::jsonb
        or action_row.risk is distinct from incident_row.risk
        or not action_row.requires_approval
        or (
            not exists (select 1 from public.approvals where action_id = selected_action_id and decision = 'approved')
            and not exists (
                select 1 from public.audit_logs
                where application_id = p_application_id and incident_id = selected_incident_id
                    and actor_type = 'system' and event_type = 'action_autopilot_authorized'
                    and details->>'action_id' = selected_action_id::text
            )
        ) then
        update public.mitigation_actions set status = 'rejected', completed_at = now()
        where action_id = selected_action_id;
        update public.incidents set status = 'escalated' where incident_id = selected_incident_id;
        insert into public.audit_logs (application_id, incident_id, actor_type, event_type, details)
        values (p_application_id, selected_incident_id, 'system', 'dispatch_policy_rejected',
            jsonb_build_object('action_id', selected_action_id));
        return jsonb_build_object('state', 'ok', 'action', null);
    end if;

    if action_row.status = 'executing' and (action_row.execution_deadline_at is null or action_row.execution_deadline_at <= now()) then
        update public.mitigation_actions set status = 'timed_out', completed_at = now()
        where action_id = selected_action_id;
        update public.incidents set status = 'escalated' where incident_id = selected_incident_id;
        insert into public.audit_logs (application_id, incident_id, actor_type, event_type, details)
        values (p_application_id, selected_incident_id, 'system', 'action_timed_out',
            jsonb_build_object('action_id', selected_action_id));
        return jsonb_build_object('state', 'ok', 'action', null);
    end if;

    if action_row.status = 'approved' then
        update public.mitigation_actions set status = 'executing', dispatched_at = now(),
            execution_deadline_at = now() + interval '120 seconds'
        where action_id = selected_action_id returning * into action_row;
        insert into public.audit_logs (application_id, incident_id, actor_type, actor_id, event_type, details)
        values (p_application_id, selected_incident_id, 'agent', p_agent_id, 'action_dispatched',
            jsonb_build_object('action_id', selected_action_id));
    end if;

    -- A repeated claim returns the same action ID; the agent must execute each ID at most once.
    return jsonb_build_object('state', 'ok', 'action', to_jsonb(action_row) ||
        jsonb_build_object('application_id', p_application_id, 'agent_id', p_agent_id));
end;
$$;

create or replace function public.record_mitigation_action_result(
    p_action_id uuid, p_token_hash text, p_status text, p_evidence text[]
)
returns jsonb
language plpgsql security invoker set search_path = ''
as $$
declare
    agent_row public.agents%rowtype;
    incident_row public.incidents%rowtype;
    action_row public.mitigation_actions%rowtype;
begin
    select ag.* into agent_row
    from public.agents ag
    join public.incidents i on i.agent_id = ag.agent_id and i.application_id = ag.application_id
    join public.mitigation_actions m on m.incident_id = i.incident_id
    where m.action_id = p_action_id and ag.token_hash = p_token_hash and ag.revoked_at is null
    for update of ag;
    if not found then
        return jsonb_build_object('state', 'unauthorized');
    end if;

    select i.* into incident_row from public.incidents i
    join public.mitigation_actions m on m.incident_id = i.incident_id
    where m.action_id = p_action_id for update of i;
    select * into action_row from public.mitigation_actions where action_id = p_action_id for update;

    if p_status is null or p_status not in ('succeeded', 'failed', 'rejected', 'timed_out')
        or coalesce(cardinality(p_evidence), 0) = 0 then
        return jsonb_build_object('state', 'conflict');
    end if;
    if action_row.status = p_status and action_row.evidence = p_evidence and action_row.dispatched_at is not null then
        return jsonb_build_object('state', 'ok', 'action', to_jsonb(action_row) ||
            jsonb_build_object('application_id', incident_row.application_id, 'agent_id', incident_row.agent_id));
    end if;
    if action_row.status <> 'executing' or incident_row.status <> 'mitigating' then
        return jsonb_build_object('state', 'conflict');
    end if;
    if action_row.execution_deadline_at is null or action_row.execution_deadline_at <= now() then
        update public.mitigation_actions set status = 'timed_out', completed_at = now() where action_id = p_action_id;
        update public.incidents set status = 'escalated' where incident_id = incident_row.incident_id;
        insert into public.audit_logs (application_id, incident_id, actor_type, event_type, details)
        values (incident_row.application_id, incident_row.incident_id, 'system', 'action_timed_out',
            jsonb_build_object('action_id', p_action_id));
        return jsonb_build_object('state', 'conflict');
    end if;

    update public.mitigation_actions
    set status = p_status, evidence = p_evidence, completed_at = now()
    where action_id = p_action_id returning * into action_row;
    update public.incidents set status = case when p_status = 'succeeded' then 'verifying' else 'escalated' end
    where incident_id = incident_row.incident_id;
    insert into public.audit_logs (application_id, incident_id, actor_type, actor_id, event_type, details)
    values (incident_row.application_id, incident_row.incident_id, 'agent', agent_row.agent_id, 'action_result_received',
        jsonb_build_object('action_id', p_action_id, 'status', p_status, 'evidence_count', cardinality(p_evidence)));
    return jsonb_build_object('state', 'ok', 'action', to_jsonb(action_row) ||
        jsonb_build_object('application_id', incident_row.application_id, 'agent_id', incident_row.agent_id));
end;
$$;

revoke execute on function public.claim_next_mitigation_action(uuid, uuid, text) from public, anon, authenticated;
revoke execute on function public.record_mitigation_action_result(uuid, text, text, text[]) from public, anon, authenticated;
grant execute on function public.claim_next_mitigation_action(uuid, uuid, text) to service_role;
grant execute on function public.record_mitigation_action_result(uuid, text, text, text[]) to service_role;

create unique index if not exists verification_results_final_action_idx
    on public.verification_results(action_id);

create or replace function public.record_mitigation_verification(
    p_action_id uuid, p_token_hash text, p_reported_passed boolean, p_checks jsonb
)
returns jsonb
language plpgsql security invoker set search_path = ''
as $$
declare
    agent_row public.agents%rowtype;
    incident_row public.incidents%rowtype;
    action_row public.mitigation_actions%rowtype;
    verification_row public.verification_results%rowtype;
    passed_all_checks boolean;
begin
    select ag.* into agent_row
    from public.agents ag
    join public.incidents i on i.agent_id = ag.agent_id and i.application_id = ag.application_id
    join public.mitigation_actions m on m.incident_id = i.incident_id
    where m.action_id = p_action_id and ag.token_hash = p_token_hash and ag.revoked_at is null
    for update of ag;
    if not found then
        return jsonb_build_object('state', 'unauthorized');
    end if;
    select i.* into incident_row from public.incidents i
    join public.mitigation_actions m on m.incident_id = i.incident_id
    where m.action_id = p_action_id for update of i;
    select * into action_row from public.mitigation_actions where action_id = p_action_id for update;

    if jsonb_typeof(p_checks) is distinct from 'array' then
        return jsonb_build_object('state', 'conflict');
    end if;
    if jsonb_array_length(p_checks) not between 1 and 20 or exists (
        select 1 from jsonb_array_elements(p_checks) as c(value)
        where coalesce(c.value->>'category', '') not in ('functionality', 'security')
            or jsonb_typeof(c.value->'passed') is distinct from 'boolean'
            or coalesce(c.value->>'name', '') = '' or coalesce(c.value->>'evidence', '') = ''
    ) then
        return jsonb_build_object('state', 'conflict');
    end if;

    passed_all_checks := coalesce(p_reported_passed, false)
        and exists (select 1 from jsonb_array_elements(p_checks) as c(value) where c.value->>'category' = 'functionality')
        and exists (select 1 from jsonb_array_elements(p_checks) as c(value) where c.value->>'category' = 'security')
        and not exists (select 1 from jsonb_array_elements(p_checks) as c(value) where c.value->>'passed' is distinct from 'true');

    select * into verification_row from public.verification_results where action_id = p_action_id;
    if found then
        if verification_row.passed is distinct from passed_all_checks or verification_row.checks is distinct from p_checks then
            return jsonb_build_object('state', 'conflict');
        end if;
        return jsonb_build_object('state', 'ok', 'verification', to_jsonb(verification_row));
    end if;
    if action_row.status <> 'succeeded' or incident_row.status <> 'verifying' then
        return jsonb_build_object('state', 'conflict');
    end if;

    insert into public.verification_results (action_id, passed, checks)
    values (p_action_id, passed_all_checks, p_checks) returning * into verification_row;
    update public.incidents
    set status = case when passed_all_checks then 'resolved' else 'escalated' end,
        resolved_at = case when passed_all_checks then now() else null end
    where incident_id = incident_row.incident_id;
    insert into public.audit_logs (application_id, incident_id, actor_type, actor_id, event_type, details)
    values (incident_row.application_id, incident_row.incident_id, 'agent', agent_row.agent_id,
        case when passed_all_checks then 'verification_passed' else 'verification_failed' end,
        jsonb_build_object('action_id', p_action_id, 'verification_id', verification_row.verification_id, 'passed', passed_all_checks));
    return jsonb_build_object('state', 'ok', 'verification', to_jsonb(verification_row));
end;
$$;

revoke execute on function public.record_mitigation_verification(uuid, text, boolean, jsonb) from public, anon, authenticated;
grant execute on function public.record_mitigation_verification(uuid, text, boolean, jsonb) to service_role;

commit;
