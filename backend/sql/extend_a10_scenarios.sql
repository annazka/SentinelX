begin;

-- Preserve existing incidents and expand the allowed scenario IDs.
alter table public.incidents drop constraint if exists incidents_scenario_check;
alter table public.incidents add constraint incidents_scenario_check check (scenario in (
    'authentication_failure', 'database_failure', 'external_api_failure',
    'resource_exhaustion', 'sensitive_error_exposure', 'transaction_corruption',
    'race_condition', 'unhandled_exception'
));

commit;
