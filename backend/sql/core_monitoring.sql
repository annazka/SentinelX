begin;

create table public.agents (
    agent_id uuid primary key default gen_random_uuid(),
    application_id uuid not null references public.applications(application_id),
    token_hash text not null unique,
    status text not null default 'offline'
        check (status in ('healthy', 'degraded', 'unhealthy', 'offline')),
    last_seen_at timestamptz,
    revoked_at timestamptz,
    created_at timestamptz not null default now(),
    unique (agent_id, application_id)
);

create table public.logs (
    event_id uuid primary key,
    application_id uuid not null,
    agent_id uuid not null,
    timestamp timestamptz not null,
    level text not null
        check (level in ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL')),
    source text not null,
    message text not null,
    received_at timestamptz not null default now(),
    foreign key (agent_id, application_id)
        references public.agents(agent_id, application_id)
);

create table public.incidents (
    incident_id uuid primary key default gen_random_uuid(),
    application_id uuid not null,
    agent_id uuid not null,
    scenario text not null check (scenario in (
        'authentication_failure', 'database_failure', 'external_api_failure',
        'resource_exhaustion', 'sensitive_error_exposure', 'transaction_corruption',
        'race_condition', 'unhandled_exception'
    )),
    status text not null default 'detected' check (status in (
        'detected', 'investigating', 'awaiting_approval', 'mitigating',
        'verifying', 'resolved', 'escalated'
    )),
    detected_at timestamptz not null default now(),
    risk text check (risk in ('low', 'medium', 'high', 'critical')),
    suspected_cause text,
    evidence_event_ids uuid[] not null default '{}',
    resolved_at timestamptz,
    foreign key (agent_id, application_id)
        references public.agents(agent_id, application_id)
);

create index agents_application_id_idx on public.agents(application_id);
create index logs_application_timestamp_idx on public.logs(application_id, timestamp desc);
create index logs_agent_application_idx on public.logs(agent_id, application_id);
create index incidents_application_detected_at_idx on public.incidents(application_id, detected_at desc);
create index incidents_agent_application_idx on public.incidents(agent_id, application_id);

alter table public.agents enable row level security;
alter table public.logs enable row level security;
alter table public.incidents enable row level security;

-- The FastAPI backend verifies ownership and agent identity before querying.
revoke all on public.agents, public.logs, public.incidents from public, anon, authenticated;
revoke all on public.agents, public.logs, public.incidents from service_role;
grant select, insert, update on public.agents, public.incidents to service_role;
grant select, insert on public.logs to service_role;

commit;
