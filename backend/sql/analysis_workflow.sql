begin;

create unique index if not exists agent_runs_active_incident_idx
    on public.agent_runs(incident_id) where status = 'running';

create or replace function public.claim_incident_analysis(p_incident_id uuid, p_owner_id uuid)
returns jsonb
language plpgsql security invoker set search_path = ''
as $$
declare
    incident_row public.incidents%rowtype;
    run_row public.agent_runs%rowtype;
begin
    select i.* into incident_row
    from public.incidents i
    join public.applications a on a.application_id = i.application_id
    where i.incident_id = p_incident_id and a.owner_id = p_owner_id
    for update of i;
    if not found then
        return jsonb_build_object('claimed', false, 'state', 'not_found');
    end if;

    select * into run_row from public.agent_runs
    where incident_id = p_incident_id and status = 'succeeded'
    order by started_at desc limit 1;
    if found then
        return jsonb_build_object('claimed', false, 'state', 'succeeded', 'run', to_jsonb(run_row));
    end if;

    if incident_row.status not in ('detected', 'investigating') then
        return jsonb_build_object('claimed', false, 'state', 'not_available');
    end if;

    select * into run_row from public.agent_runs
    where incident_id = p_incident_id and status = 'running' for update;
    if found then
        if run_row.started_at > now() - interval '10 minutes' then
            return jsonb_build_object('claimed', false, 'state', 'running', 'run', to_jsonb(run_row));
        end if;
        update public.agent_runs set status = 'failed', finished_at = now()
        where run_id = run_row.run_id;
        insert into public.audit_logs (application_id, incident_id, actor_type, event_type, details)
        values (incident_row.application_id, p_incident_id, 'system', 'analysis_expired',
            jsonb_build_object('run_id', run_row.run_id));
    end if;

    update public.incidents set status = 'investigating' where incident_id = p_incident_id;
    insert into public.agent_runs (incident_id) values (p_incident_id) returning * into run_row;
    insert into public.audit_logs (application_id, incident_id, actor_type, actor_id, event_type, details)
    values (incident_row.application_id, p_incident_id, 'user', p_owner_id, 'analysis_started',
        jsonb_build_object('run_id', run_row.run_id));
    return jsonb_build_object('claimed', true, 'state', 'running', 'run', to_jsonb(run_row));
end;
$$;

create or replace function public.complete_incident_analysis(p_run_id uuid, p_analysis jsonb)
returns jsonb
language plpgsql security invoker set search_path = ''
as $$
declare
    incident_row public.incidents%rowtype;
    run_row public.agent_runs%rowtype;
    plan_data jsonb;
    proposed_action_id uuid;
    permitted_action text;
begin
    select i.* into incident_row from public.incidents i
    join public.agent_runs r on r.incident_id = i.incident_id
    where r.run_id = p_run_id for update of i;
    if not found then
        raise exception 'Analysis run not found';
    end if;
    select * into run_row from public.agent_runs where run_id = p_run_id for update;
    if run_row.status = 'succeeded' then
        return to_jsonb(run_row);
    end if;
    if run_row.status <> 'running' or incident_row.status <> 'investigating' then
        raise exception 'Analysis run is no longer active';
    end if;

    -- The backend validates the Gemini output; the transaction checks scope and action type again.
    if (p_analysis->>'incident_id') is distinct from incident_row.incident_id::text
        or p_analysis->>'risk' is null
        or p_analysis->>'risk' not in ('low', 'medium', 'high', 'critical')
        or jsonb_typeof(p_analysis->'evidence_event_ids') is distinct from 'array'
        or coalesce(p_analysis->>'suspected_cause', '') = '' then
        raise exception 'Invalid analysis result';
    end if;
    if array_position(array['low', 'medium', 'high', 'critical'], p_analysis->>'risk')
        < coalesce(array_position(array['low', 'medium', 'high', 'critical'], incident_row.risk), 1) then
        raise exception 'Analysis cannot lower the detected risk';
    end if;
    if jsonb_array_length(p_analysis->'evidence_event_ids') = 0 or exists (
        select 1 from jsonb_array_elements_text(p_analysis->'evidence_event_ids') evidence_id
        where not (evidence_id::uuid = any(incident_row.evidence_event_ids))
    ) then
        raise exception 'Analysis evidence is outside the incident';
    end if;

    plan_data := p_analysis->'plan';
    if plan_data is not null and jsonb_typeof(plan_data) <> 'null' then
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
        if (plan_data->>'incident_id') is distinct from incident_row.incident_id::text
            or (plan_data->>'action_type') is distinct from permitted_action
            or (plan_data->>'requires_approval') is distinct from 'true'
            or (plan_data->>'risk') is distinct from (p_analysis->>'risk')
            or (plan_data->'parameters') is distinct from '{}'::jsonb then
            raise exception 'Mitigation proposal is outside the permitted candidates';
        end if;
        insert into public.mitigation_actions (incident_id, run_id, action_type, parameters, risk, requires_approval, status)
        values (incident_row.incident_id, p_run_id, permitted_action, '{}'::jsonb, p_analysis->>'risk', true, 'proposed')
        returning action_id into proposed_action_id;
    end if;

    update public.incidents
    set suspected_cause = p_analysis->>'suspected_cause', risk = p_analysis->>'risk',
        status = case when proposed_action_id is null then 'escalated' else 'investigating' end
    where incident_id = incident_row.incident_id;
    update public.agent_runs set status = 'succeeded', analysis = p_analysis, finished_at = now()
    where run_id = p_run_id returning * into run_row;
    insert into public.audit_logs (application_id, incident_id, actor_type, event_type, details)
    values (incident_row.application_id, incident_row.incident_id, 'system', 'analysis_completed',
        jsonb_build_object('run_id', p_run_id, 'action_id', proposed_action_id, 'model', p_analysis->>'model', 'risk', p_analysis->>'risk'));
    return to_jsonb(run_row);
end;
$$;

create or replace function public.fail_incident_analysis(p_run_id uuid, p_failure_code text)
returns void
language plpgsql security invoker set search_path = ''
as $$
declare
    incident_row public.incidents%rowtype;
    run_row public.agent_runs%rowtype;
begin
    select i.* into incident_row from public.incidents i
    join public.agent_runs r on r.incident_id = i.incident_id
    where r.run_id = p_run_id for update of i;
    if not found then
        return;
    end if;
    select * into run_row from public.agent_runs where run_id = p_run_id for update;
    if run_row.status <> 'running' then
        return;
    end if;
    update public.agent_runs set status = 'failed', finished_at = now() where run_id = p_run_id;
    update public.incidents set status = 'detected'
        where incident_id = incident_row.incident_id and status = 'investigating';
    insert into public.audit_logs (application_id, incident_id, actor_type, event_type, details)
    values (incident_row.application_id, incident_row.incident_id, 'system', 'analysis_failed',
        jsonb_build_object('run_id', p_run_id, 'failure_code', p_failure_code));
end;
$$;

revoke execute on function public.claim_incident_analysis(uuid, uuid) from public, anon, authenticated;
revoke execute on function public.complete_incident_analysis(uuid, jsonb) from public, anon, authenticated;
revoke execute on function public.fail_incident_analysis(uuid, text) from public, anon, authenticated;
grant execute on function public.claim_incident_analysis(uuid, uuid) to service_role;
grant execute on function public.complete_incident_analysis(uuid, jsonb) to service_role;
grant execute on function public.fail_incident_analysis(uuid, text) to service_role;

commit;
