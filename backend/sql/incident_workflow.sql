begin;

create table public.agent_runs (
    run_id uuid primary key default gen_random_uuid(),
    incident_id uuid not null references public.incidents(incident_id),
    status text not null default 'running'
        check (status in ('running', 'succeeded', 'failed')),
    analysis jsonb,
    started_at timestamptz not null default now(),
    finished_at timestamptz,
    unique (run_id, incident_id)
);

create table public.mitigation_actions (
    action_id uuid primary key default gen_random_uuid(),
    incident_id uuid not null references public.incidents(incident_id),
    run_id uuid,
    action_type text not null check (length(action_type) > 0),
    parameters jsonb not null default '{}'::jsonb
        check (jsonb_typeof(parameters) = 'object'),
    risk text not null check (risk in ('low', 'medium', 'high', 'critical')),
    requires_approval boolean not null,
    status text not null default 'proposed' check (status in (
        'proposed', 'awaiting_approval', 'approved', 'rejected',
        'executing', 'succeeded', 'failed', 'timed_out'
    )),
    policy_reason text,
    evidence text[] not null default '{}',
    created_at timestamptz not null default now(),
    completed_at timestamptz,
    foreign key (run_id, incident_id)
        references public.agent_runs(run_id, incident_id)
);

create table public.approvals (
    approval_id uuid primary key default gen_random_uuid(),
    action_id uuid not null unique references public.mitigation_actions(action_id),
    approver_id uuid not null references auth.users(id),
    decision text not null check (decision in ('approved', 'rejected')),
    reason text,
    timestamp timestamptz not null default now()
);

create table public.verification_results (
    verification_id uuid primary key default gen_random_uuid(),
    action_id uuid not null references public.mitigation_actions(action_id),
    passed boolean not null,
    checks jsonb not null
        check (jsonb_typeof(checks) = 'array' and jsonb_array_length(checks) > 0),
    timestamp timestamptz not null default now()
);

create table public.audit_logs (
    audit_id uuid primary key default gen_random_uuid(),
    application_id uuid not null references public.applications(application_id),
    incident_id uuid references public.incidents(incident_id),
    actor_type text not null check (actor_type in ('user', 'agent', 'system')),
    actor_id uuid,
    event_type text not null,
    details jsonb not null default '{}'::jsonb
        check (jsonb_typeof(details) = 'object'),
    timestamp timestamptz not null default now()
);

create index agent_runs_incident_idx on public.agent_runs(incident_id);
create index mitigation_actions_incident_idx on public.mitigation_actions(incident_id);
create index mitigation_actions_run_idx on public.mitigation_actions(run_id, incident_id);
create index approvals_approver_idx on public.approvals(approver_id);
create index verification_results_action_idx on public.verification_results(action_id);
create index audit_logs_application_timestamp_idx on public.audit_logs(application_id, timestamp desc);
create index audit_logs_incident_idx on public.audit_logs(incident_id);

alter table public.agent_runs enable row level security;
alter table public.mitigation_actions enable row level security;
alter table public.approvals enable row level security;
alter table public.verification_results enable row level security;
alter table public.audit_logs enable row level security;

-- All application authorization and policy transitions are handled by FastAPI.
revoke all on public.agent_runs, public.mitigation_actions, public.approvals,
    public.verification_results, public.audit_logs from public, anon, authenticated;
revoke all on public.agent_runs, public.mitigation_actions, public.approvals,
    public.verification_results, public.audit_logs from service_role;
grant select, insert, update on public.agent_runs, public.mitigation_actions to service_role;
grant select, insert on public.approvals, public.verification_results, public.audit_logs to service_role;

commit;
