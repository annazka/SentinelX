begin;

create index if not exists logs_agent_received_at_idx
    on public.logs(agent_id, application_id, received_at desc);

create unique index if not exists incidents_active_scenario_idx
    on public.incidents(application_id, agent_id, scenario)
    where status <> 'resolved';

create or replace function public.classify_failure_event(
    p_level text, p_source text, p_message text
)
returns text
language sql immutable security invoker set search_path = ''
as $$
    select case
        when p_level not in ('WARNING', 'ERROR', 'CRITICAL') then null
        when p_source ~* '(^|[^a-z0-9])(auth|authentication|identity|login)([^a-z0-9]|$)'
            and p_message ~* '(timeout|timed out|unavailable|service down|connection refused|crash|out of memory|503|health check.*returned HTTP 5[0-9]{2})'
            then 'authentication_failure'
        when p_source ~* '(^|[^a-z0-9])(db|database|postgres|postgresql|mysql)([^a-z0-9]|$)'
            and p_message ~* '(connection.*(lost|refused|failed|timeout|reset)|timeout.*connection|timed out|database.*(down|unavailable)|pool.*(exhausted|timeout)|health check.*(returned HTTP 5[0-9]{2}|timeout|unavailable))'
            then 'database_failure'
        when p_source ~* '(^|[^a-z0-9])(external[_ -]?api|upstream|payments?|third[_ -]?party)([^a-z0-9]|$)'
            and p_message ~* '(timeout|timed out|503|502|504|service unavailable|connection refused|bad gateway|health check.*(returned HTTP 5[0-9]{2}|unavailable))'
            then 'external_api_failure'
        when p_source ~* '^(system|resource|resource_exhaustion)$'
            and p_message ~* '(health check.*(returned HTTP 5[0-9]{2}|timeout|unavailable)|resource.*(exhaust|limit|quota)|out of memory|system metrics:.*(cpu_percent|memory_percent)=)'
            then 'resource_exhaustion'
        when p_source ~* '^(sensitive_error|sensitive_error_exposure|error_response)$'
            and p_message ~* '(health check.*(returned HTTP 5[0-9]{2}|timeout|unavailable)|stack trace|sensitive.*expos|debug response|error details disclosed)'
            then 'sensitive_error_exposure'
        when p_source ~* '^(transaction|transaction_corruption)$'
            and p_message ~* '(health check.*(returned HTTP 5[0-9]{2}|timeout|unavailable)|partial transaction|rollback failed|ledger.*inconsistent|integrity.*failed)'
            then 'transaction_corruption'
        when p_source ~* '^(race_condition|concurrency)$'
            and p_message ~* '(health check.*(returned HTTP 5[0-9]{2}|timeout|unavailable)|duplicate operation|race condition|idempotency.*(failed|violation))'
            then 'race_condition'
        when p_source ~* '^(unhandled_exception|exception|validation)$'
            and p_message ~* '(health check.*(returned HTTP 5[0-9]{2}|timeout|unavailable)|unhandled exception|exception.*(crash|not handled|leak)|missing.*(uncaught|crash|not handled|HTTP 5[0-9]{2}))'
            then 'unhandled_exception'
        else null
    end;
$$;

create or replace function public.detect_incident_for_event(p_event_id uuid)
returns uuid
language plpgsql security invoker set search_path = ''
as $$
declare
    event_row public.logs%rowtype;
    failure_scenario text;
    active_incident_id uuid;
    latest_resolution timestamptz;
    window_start timestamptz;
    matching_events uuid[];
begin
    select * into event_row from public.logs where event_id = p_event_id;
    if not found then
        return null;
    end if;

    failure_scenario := public.classify_failure_event(event_row.level, event_row.source, event_row.message);
    if failure_scenario is null then
        return null;
    end if;

    -- Serialize creation and evidence updates for one application/agent/scenario.
    perform pg_advisory_xact_lock(hashtextextended(
        event_row.application_id::text || ':' || event_row.agent_id::text || ':' || failure_scenario, 0
    ));

    select max(coalesce(resolved_at, detected_at)) into latest_resolution
    from public.incidents
    where application_id = event_row.application_id
        and agent_id = event_row.agent_id and scenario = failure_scenario
        and status = 'resolved';

    if latest_resolution is not null and event_row.received_at <= latest_resolution then
        return null;
    end if;

    select incident_id into active_incident_id
    from public.incidents
    where application_id = event_row.application_id
        and agent_id = event_row.agent_id and scenario = failure_scenario
        and status <> 'resolved'
    for update;

    if found then
        update public.incidents
        set evidence_event_ids = array_append(evidence_event_ids, p_event_id)
        where incident_id = active_incident_id and not (p_event_id = any(evidence_event_ids));
        return active_incident_id;
    end if;

    -- Use server receipt time rather than timestamps supplied by the local agent.
    window_start := clock_timestamp() - interval '60 seconds';
    if event_row.received_at < window_start then
        return null;
    end if;

    select array_agg(matched.event_id order by matched.received_at) into matching_events
    from (
        select event_id, received_at
        from public.logs
        where application_id = event_row.application_id
            and agent_id = event_row.agent_id
            and received_at >= window_start
            and (latest_resolution is null or received_at > latest_resolution)
            and public.classify_failure_event(level, source, message) = failure_scenario
        order by received_at desc
        limit 100
    ) matched;

    if coalesce(cardinality(matching_events), 0) < 3 then
        return null;
    end if;

    insert into public.incidents (application_id, agent_id, scenario, risk, evidence_event_ids)
    values (event_row.application_id, event_row.agent_id, failure_scenario,
        case when failure_scenario in ('authentication_failure', 'sensitive_error_exposure', 'transaction_corruption') then 'critical' else 'high' end,
        matching_events)
    returning incident_id into active_incident_id;

    return active_incident_id;
end;
$$;

revoke execute on function public.classify_failure_event(text, text, text) from public, anon, authenticated;
revoke execute on function public.detect_incident_for_event(uuid) from public, anon, authenticated;
grant execute on function public.classify_failure_event(text, text, text) to service_role;
grant execute on function public.detect_incident_for_event(uuid) to service_role;

commit;
