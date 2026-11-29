CREATE TABLE mat_handovers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    handover_code text NOT NULL UNIQUE,
    cart_name text NOT NULL,
    collection_ticket text NOT NULL UNIQUE,
    expected_mats integer NOT NULL CHECK (expected_mats BETWEEN 1 AND 200),
    stage text NOT NULL DEFAULT 'collecting' CHECK (stage IN ('collecting','sealed','sorting','dispatched')),
    score_job_id bigint UNIQUE REFERENCES jobs(id),
    collection_sealed_at timestamptz,
    dispatched_at timestamptz,
    CHECK ((stage <> 'collecting') = (collection_sealed_at IS NOT NULL)),
    CHECK ((stage = 'dispatched') = (dispatched_at IS NOT NULL))
);

CREATE TABLE returned_mats (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    handover_id bigint NOT NULL REFERENCES mat_handovers(id),
    mat_tag text NOT NULL,
    material text NOT NULL CHECK (material IN ('cotton','silicone','polyester')),
    fold_darkness double precision NOT NULL CHECK (fold_darkness BETWEEN 0 AND 100),
    residue_mg double precision NOT NULL CHECK (residue_mg BETWEEN 0 AND 20),
    wet boolean NOT NULL,
    visible_soil boolean NOT NULL,
    UNIQUE (handover_id,mat_tag),
    UNIQUE (id,handover_id,material)
);
