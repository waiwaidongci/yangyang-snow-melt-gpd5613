CREATE TABLE remeasurement_windows (
    id uuid PRIMARY KEY,
    dataset_id uuid NOT NULL REFERENCES datasets(id),
    run_id uuid NOT NULL REFERENCES runs(id),
    capacity integer NOT NULL CHECK (capacity BETWEEN 1 AND 500),
    observation_id text NOT NULL,
    ramp_sector text NOT NULL,
    exposure text NOT NULL,
    reference_snow_depth_cm double precision,
    observe_from_minute integer NOT NULL CHECK (observe_from_minute >= 0),
    observe_through_minute integer NOT NULL CHECK (observe_through_minute >= observe_from_minute),
    tail_exceedance_probability double precision,
    continues uuid REFERENCES remeasurement_windows(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, capacity, observation_id)
);
CREATE INDEX remeasurement_windows_dataset ON remeasurement_windows (dataset_id, created_at, id);
