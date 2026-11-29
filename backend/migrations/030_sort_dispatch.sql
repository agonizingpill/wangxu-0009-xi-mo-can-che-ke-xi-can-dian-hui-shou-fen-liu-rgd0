CREATE TABLE wash_bins (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    handover_id bigint NOT NULL REFERENCES mat_handovers(id),
    bin_code text NOT NULL,
    material text NOT NULL CHECK (material IN ('cotton','silicone','polyester')),
    lane text NOT NULL CHECK (lane IN ('clean','dry_rewash','wet_rewash')),
    capacity integer NOT NULL CHECK (capacity BETWEEN 1 AND 100),
    UNIQUE (handover_id,bin_code),
    UNIQUE (id,handover_id,material)
);

CREATE TABLE bin_allocations (
    mat_id bigint PRIMARY KEY,
    bin_id bigint NOT NULL,
    handover_id bigint NOT NULL,
    material text NOT NULL,
    FOREIGN KEY (mat_id,handover_id,material) REFERENCES returned_mats(id,handover_id,material),
    FOREIGN KEY (bin_id,handover_id,material) REFERENCES wash_bins(id,handover_id,material)
);
CREATE INDEX allocations_by_bin ON bin_allocations (bin_id);

CREATE TABLE bin_dispatches (
    bin_id bigint PRIMARY KEY REFERENCES wash_bins(id),
    waybill text NOT NULL UNIQUE,
    receiver text NOT NULL,
    checked_count integer NOT NULL CHECK (checked_count BETWEEN 1 AND 100),
    checked_by bigint NOT NULL REFERENCES users(id),
    dispatched_at timestamptz NOT NULL DEFAULT now()
);
