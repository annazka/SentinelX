begin;

create or replace function public.validate_mitigation_action(p_action_id uuid, p_owner_id uuid)
returns jsonb
language plpgsql security invoker set search_path = ''
as $$
declare
    incident_row public.incidents%rowtype;
    action_row public.mitigation_actions%rowtype;
    permitted_action text;
    allowed boolean;
    decision_reason text;
begin
    select i.* into incident_row
    from public.incidents i
    join public.mitigation_actions m on m.incident_id = i.incident_id
    join public.applications a on a.application_id = i.application_id
    where m.action_id = p_action_id and a.owner_id = p_owner_id
    for update of i;
    if not found then
        return jsonb_build_object('state', 'not_found');
    end if;

    select * into action_row from public.mitigation_actions where action_id = p_action_id for update;
    if action_row.status = 'proposed' then
        if incident_row.status <> 'investigating' then
            return jsonb_build_object('state', 'conflict');
        end if;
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
        allowed := action_row.action_type = permitted_action
            and action_row.parameters = '{}'::jsonb
            and action_row.risk = incident_row.risk;

        if allowed then
            decision_reason := 'Scenario-specific action allowed; human approval required before execution.';
            update public.mitigation_actions
            set status = 'awaiting_approval', requires_approval = true, policy_reason = decision_reason
            where action_id = p_action_id returning * into action_row;
            update public.incidents set status = 'awaiting_approval' where incident_id = incident_row.incident_id;
        else
            decision_reason := 'Action, parameters, or risk failed the scenario policy.';
            update public.mitigation_actions
            set status = 'rejected', policy_reason = decision_reason, completed_at = now()
            where action_id = p_action_id returning * into action_row;
            update public.incidents set status = 'escalated' where incident_id = incident_row.incident_id;
        end if;

        insert into public.audit_logs (application_id, incident_id, actor_type, event_type, details)
        values (incident_row.application_id, incident_row.incident_id, 'system',
            case when allowed then 'policy_validated' else 'policy_rejected' end,
            jsonb_build_object('action_id', p_action_id, 'action_type', action_row.action_type, 'reason', decision_reason));
    end if;

    return jsonb_build_object('state', 'ok', 'action', to_jsonb(action_row) ||
        jsonb_build_object('application_id', incident_row.application_id, 'agent_id', incident_row.agent_id));
end;
$$;

create or replace function public.decide_mitigation_approval(
    p_action_id uuid, p_owner_id uuid, p_decision text, p_reason text
)
returns jsonb
language plpgsql security invoker set search_path = ''
as $$
declare
    incident_row public.incidents%rowtype;
    action_row public.mitigation_actions%rowtype;
    prior_decision text;
begin
    if p_decision not in ('approved', 'rejected') then
        return jsonb_build_object('state', 'conflict');
    end if;

    select i.* into incident_row
    from public.incidents i
    join public.mitigation_actions m on m.incident_id = i.incident_id
    join public.applications a on a.application_id = i.application_id
    where m.action_id = p_action_id and a.owner_id = p_owner_id
    for update of i;
    if not found then
        return jsonb_build_object('state', 'not_found');
    end if;

    select * into action_row from public.mitigation_actions where action_id = p_action_id for update;
    select decision into prior_decision from public.approvals where action_id = p_action_id;
    if found then
        if prior_decision is distinct from p_decision then
            return jsonb_build_object('state', 'conflict');
        end if;
    else
        if action_row.status <> 'awaiting_approval' or incident_row.status <> 'awaiting_approval'
            or not action_row.requires_approval then
            return jsonb_build_object('state', 'conflict');
        end if;

        insert into public.approvals (action_id, approver_id, decision, reason)
        values (p_action_id, p_owner_id, p_decision, p_reason);
        update public.mitigation_actions
        set status = p_decision, completed_at = case when p_decision = 'rejected' then now() else null end
        where action_id = p_action_id returning * into action_row;
        update public.incidents
        set status = case when p_decision = 'approved' then 'mitigating' else 'escalated' end
        where incident_id = incident_row.incident_id;

        insert into public.audit_logs (application_id, incident_id, actor_type, actor_id, event_type, details)
        values (incident_row.application_id, incident_row.incident_id, 'user', p_owner_id,
            case when p_decision = 'approved' then 'action_approved' else 'action_rejected' end,
            jsonb_build_object('action_id', p_action_id, 'decision', p_decision, 'reason', p_reason));
    end if;

    return jsonb_build_object('state', 'ok', 'action', to_jsonb(action_row) ||
        jsonb_build_object('application_id', incident_row.application_id, 'agent_id', incident_row.agent_id));
end;
$$;

create or replace function public.authorize_autopilot_action(p_action_id uuid, p_application_id uuid)
returns boolean
language plpgsql security invoker set search_path = ''
as $$
declare
    incident_row public.incidents%rowtype;
begin
    select i.* into incident_row
    from public.incidents i join public.mitigation_actions m on m.incident_id = i.incident_id
    where m.action_id = p_action_id and i.application_id = p_application_id
    for update of i;
    if not found or incident_row.status <> 'awaiting_approval' then
        return false;
    end if;

    update public.mitigation_actions
    set status = 'approved', policy_reason = 'Authorized by the application Autopilot policy.'
    where action_id = p_action_id and status = 'awaiting_approval'
        and requires_approval and parameters = '{}'::jsonb
        and exists (
            select 1 from public.audit_logs
            where incident_id = incident_row.incident_id and actor_type = 'system'
                and event_type = 'policy_validated' and details->>'action_id' = p_action_id::text
        );
    if not found then
        return false;
    end if;

    update public.incidents set status = 'mitigating' where incident_id = incident_row.incident_id;
    insert into public.audit_logs (application_id, incident_id, actor_type, event_type, details)
    values (p_application_id, incident_row.incident_id, 'system', 'action_autopilot_authorized',
        jsonb_build_object('action_id', p_action_id));
    return true;
end;
$$;

revoke execute on function public.authorize_autopilot_action(uuid, uuid) from public, anon, authenticated;
grant execute on function public.authorize_autopilot_action(uuid, uuid) to service_role;
revoke execute on function public.validate_mitigation_action(uuid, uuid) from public, anon, authenticated;
revoke execute on function public.decide_mitigation_approval(uuid, uuid, text, text) from public, anon, authenticated;
grant execute on function public.validate_mitigation_action(uuid, uuid) to service_role;
grant execute on function public.decide_mitigation_approval(uuid, uuid, text, text) to service_role;

commit;
