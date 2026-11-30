-- name: CreateLink :one
INSERT INTO links (slug, target_url, manage_token_hash, expires_at)
VALUES (@slug, @target_url, @manage_token_hash, @expires_at)
RETURNING *;

-- name: GetLink :one
SELECT *
FROM links
WHERE slug = @slug;

-- name: ListLinks :many
SELECT *
FROM links
WHERE cardinality(@slugs::text[]) = 0 OR slug = ANY (@slugs::text[])
ORDER BY id DESC
LIMIT @max_rows OFFSET @skip_rows;

-- name: UpdateLink :one
UPDATE links
SET target_url = @target_url,
    expires_at = @expires_at,
    updated_at = now()
WHERE slug = @slug
RETURNING *;

-- name: DeleteLink :execrows
DELETE FROM links
WHERE slug = @slug;

-- name: GetManageTokenHash :one
SELECT manage_token_hash
FROM links
WHERE slug = @slug;
