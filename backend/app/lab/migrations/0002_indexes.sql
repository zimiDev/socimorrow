CREATE INDEX experiments_workspace ON experiments(workspace_id);
CREATE INDEX scenarios_experiment ON scenarios(experiment_id);
CREATE INDEX interventions_scenario ON interventions(scenario_id, position);
CREATE INDEX runs_experiment ON runs(experiment_id, scenario_id, seed);
CREATE INDEX runs_status ON runs(status);
CREATE INDEX metrics_run ON metrics(run_id, name);
CREATE INDEX observations_run ON observations(run_id);
