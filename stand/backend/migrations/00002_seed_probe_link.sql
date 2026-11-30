-- +goose Up
INSERT INTO links (slug, target_url, manage_token_hash)
VALUES ('probe', 'https://example.com', sha256(convert_to(gen_random_uuid()::text, 'UTF8')));

-- +goose Down
DELETE FROM links WHERE slug = 'probe';
