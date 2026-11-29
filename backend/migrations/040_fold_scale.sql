-- Fold instrument rulers: every reading is captured on a physical scale, but
-- calibration references and density scoring are defined on the original
-- (baseline) ruler.  Readings taken on a replacement ruler are converted back
-- to baseline units before they are screened.
CREATE TABLE fold_scales (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    scale_code text NOT NULL UNIQUE,
    label text,
    is_baseline boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX fold_scales_one_baseline ON fold_scales ((is_baseline)) WHERE is_baseline;
INSERT INTO fold_scales(scale_code,label,is_baseline) VALUES ('RULER-BASE','原折边标尺',true);

-- Same-material standard mats read on both rulers.  The fit predicts the
-- baseline reading from the replacement-ruler reading.
CREATE TABLE fold_scale_pairs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    scale_id bigint NOT NULL REFERENCES fold_scales(id),
    material text NOT NULL CHECK (material IN ('cotton','silicone','polyester')),
    sample_code text NOT NULL,
    measured_on date NOT NULL,
    baseline_fold_darkness double precision NOT NULL CHECK (baseline_fold_darkness BETWEEN 0 AND 100),
    baseline_residue_mg double precision NOT NULL CHECK (baseline_residue_mg BETWEEN 0 AND 20),
    scale_fold_darkness double precision NOT NULL CHECK (scale_fold_darkness BETWEEN 0 AND 100),
    scale_residue_mg double precision NOT NULL CHECK (scale_residue_mg BETWEEN 0 AND 20),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (scale_id,material,sample_code)
);
CREATE INDEX fold_scale_pairs_material ON fold_scale_pairs (scale_id,material,id);

-- Fitted per (ruler, material) conversion: baseline = slope * scale + intercept.
CREATE TABLE fold_scale_profiles (
    scale_id bigint NOT NULL REFERENCES fold_scales(id),
    material text NOT NULL CHECK (material IN ('cotton','silicone','polyester')),
    darkness_slope double precision NOT NULL,
    darkness_intercept double precision NOT NULL,
    residue_slope double precision NOT NULL,
    residue_intercept double precision NOT NULL,
    pair_count integer NOT NULL CHECK (pair_count >= 2),
    fitted_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scale_id,material)
);

-- One row per upload attempt.  Offline devices retry with the same client_ref;
-- the unique key makes a retry idempotent.  Several scans of the same tag are
-- all retained so the earliest captured_at can be selected.
CREATE TABLE mat_scans (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    handover_id bigint NOT NULL REFERENCES mat_handovers(id),
    mat_tag text NOT NULL,
    material text NOT NULL CHECK (material IN ('cotton','silicone','polyester')),
    scale_id bigint NOT NULL REFERENCES fold_scales(id),
    raw_fold_darkness double precision NOT NULL CHECK (raw_fold_darkness BETWEEN 0 AND 100),
    raw_residue_mg double precision NOT NULL CHECK (raw_residue_mg BETWEEN 0 AND 20),
    wet boolean NOT NULL,
    visible_soil boolean NOT NULL,
    captured_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    client_ref text,
    converted_fold_darkness double precision,
    converted_residue_mg double precision,
    conversion_status text NOT NULL DEFAULT 'pending' CHECK (conversion_status IN ('pending','converted')),
    UNIQUE (handover_id,client_ref)
);
CREATE INDEX mat_scans_choice ON mat_scans (handover_id,mat_tag,captured_at,received_at,id);
CREATE INDEX mat_scans_scale_material ON mat_scans (scale_id,material);

ALTER TABLE returned_mats
    ALTER COLUMN fold_darkness DROP NOT NULL,
    ALTER COLUMN residue_mg DROP NOT NULL;
ALTER TABLE returned_mats
    ADD COLUMN raw_fold_darkness double precision,
    ADD COLUMN raw_residue_mg double precision,
    ADD COLUMN scale_id bigint REFERENCES fold_scales(id),
    ADD COLUMN captured_at timestamptz,
    ADD COLUMN received_at timestamptz,
    ADD COLUMN conversion_status text NOT NULL DEFAULT 'converted' CHECK (conversion_status IN ('pending','converted')),
    ADD COLUMN chosen_scan_id bigint,
    ADD COLUMN sealed_scan_id bigint,
    ADD COLUMN sealed_scale_id bigint REFERENCES fold_scales(id),
    ADD COLUMN sealed_raw_fold_darkness double precision,
    ADD COLUMN sealed_raw_residue_mg double precision,
    ADD COLUMN sealed_fold_darkness double precision,
    ADD COLUMN sealed_residue_mg double precision,
    ADD COLUMN sealed_at timestamptz;

-- Existing mats predate the ruler registry: they were captured on the
-- baseline ruler and keep their readings unchanged.
UPDATE returned_mats
SET raw_fold_darkness = fold_darkness,
    raw_residue_mg = residue_mg,
    scale_id = (SELECT id FROM fold_scales WHERE is_baseline),
    captured_at = now(),
    received_at = now()
WHERE raw_fold_darkness IS NULL;

INSERT INTO mat_scans(
    handover_id,mat_tag,material,scale_id,raw_fold_darkness,raw_residue_mg,
    wet,visible_soil,captured_at,received_at,converted_fold_darkness,
    converted_residue_mg,conversion_status
)
SELECT handover_id,mat_tag,material,scale_id,raw_fold_darkness,raw_residue_mg,
       wet,visible_soil,captured_at,received_at,fold_darkness,residue_mg,'converted'
FROM returned_mats;

UPDATE returned_mats m
SET chosen_scan_id = s.id
FROM mat_scans s
WHERE s.handover_id = m.handover_id AND s.mat_tag = m.mat_tag;

ALTER TABLE returned_mats
    ALTER COLUMN raw_fold_darkness SET NOT NULL,
    ALTER COLUMN raw_residue_mg SET NOT NULL,
    ALTER COLUMN scale_id SET NOT NULL,
    ALTER COLUMN captured_at SET NOT NULL,
    ALTER COLUMN captured_at SET DEFAULT now(),
    ALTER COLUMN received_at SET NOT NULL,
    ALTER COLUMN received_at SET DEFAULT now(),
    ADD CONSTRAINT returned_mats_raw_darkness_range CHECK (raw_fold_darkness BETWEEN 0 AND 100),
    ADD CONSTRAINT returned_mats_raw_residue_range CHECK (raw_residue_mg BETWEEN 0 AND 20);
ALTER TABLE mat_scans ADD CONSTRAINT mat_scans_id_handover_key UNIQUE (id,handover_id);
ALTER TABLE returned_mats
    ADD CONSTRAINT returned_mats_chosen_scan_fk FOREIGN KEY (chosen_scan_id,handover_id)
        REFERENCES mat_scans(id,handover_id);
CREATE INDEX returned_mats_pending ON returned_mats (handover_id) WHERE conversion_status = 'pending';
