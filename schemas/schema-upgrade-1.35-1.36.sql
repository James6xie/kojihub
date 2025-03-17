-- upgrade script to migrate the Koji database schema
-- from version 1.35 to 1.36

BEGIN;
    INSERT INTO archivetypes (name, description, extensions) VALUES ('raw-zst', 'zst compressed raw disk image', 'raw.zst') ON CONFLICT DO NOTHING;
COMMIT;
