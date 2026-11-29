CREATE TABLE clean_fold_references (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    material text NOT NULL CHECK (material IN ('cotton','silicone','polyester')),
    sample_code text NOT NULL,
    measured_on date NOT NULL,
    fold_darkness double precision NOT NULL CHECK (fold_darkness BETWEEN 0 AND 100),
    residue_mg double precision NOT NULL CHECK (residue_mg BETWEEN 0 AND 20),
    UNIQUE (material,sample_code)
);
CREATE INDEX reference_material_tip ON clean_fold_references (material,id DESC);

CREATE TABLE fold_screenings (
    mat_id bigint PRIMARY KEY REFERENCES returned_mats(id),
    job_id bigint NOT NULL REFERENCES jobs(id),
    lane text NOT NULL CHECK (lane IN ('clean','dry_rewash','wet_rewash')),
    reason text NOT NULL CHECK (reason IN ('wet','visible_soil','low_density','profile_match')),
    log_density double precision NOT NULL,
    clean_threshold double precision NOT NULL
);
