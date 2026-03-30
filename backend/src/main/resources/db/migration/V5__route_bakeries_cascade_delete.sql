-- Drop existing FK constraint on route_bakeries.bakery_id and re-add with ON DELETE CASCADE
DO $$
DECLARE
    v_constraint_name text;
BEGIN
    SELECT tc.constraint_name INTO v_constraint_name
    FROM information_schema.table_constraints tc
    JOIN information_schema.key_column_usage kcu
        ON tc.constraint_name = kcu.constraint_name
        AND tc.table_schema = kcu.table_schema
    WHERE tc.table_name = 'route_bakeries'
        AND tc.constraint_type = 'FOREIGN KEY'
        AND kcu.column_name = 'bakery_id';

    IF v_constraint_name IS NOT NULL THEN
        EXECUTE 'ALTER TABLE route_bakeries DROP CONSTRAINT ' || quote_ident(v_constraint_name);
    END IF;
END $$;

ALTER TABLE route_bakeries
    ADD CONSTRAINT fk_route_bakeries_bakery_id
    FOREIGN KEY (bakery_id) REFERENCES bakeries(id) ON DELETE CASCADE;
