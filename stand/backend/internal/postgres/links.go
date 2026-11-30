package postgres

import (
	"context"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/feytox/twelve-app/backend/internal/link"
	"github.com/feytox/twelve-app/backend/internal/postgres/db"
)

const uniqueViolation = "23505"

type LinkStore struct {
	queries *db.Queries
}

func NewLinkStore(pool *pgxpool.Pool) *LinkStore {
	return &LinkStore{queries: db.New(pool)}
}

func (s *LinkStore) Create(ctx context.Context, l link.NewLink) (link.Link, error) {
	row, err := s.queries.CreateLink(ctx, db.CreateLinkParams{
		Slug:            l.Slug,
		TargetUrl:       l.TargetURL,
		ManageTokenHash: l.ManageTokenHash,
		ExpiresAt:       l.ExpiresAt,
	})
	if pgErr, ok := errors.AsType[*pgconn.PgError](err); ok && pgErr.Code == uniqueViolation {
		return link.Link{}, link.ErrSlugTaken
	}
	return toLink(row), err
}

func (s *LinkStore) Get(ctx context.Context, slug string) (link.Link, error) {
	row, err := s.queries.GetLink(ctx, slug)
	return toLink(row), notFound(err)
}

func (s *LinkStore) List(ctx context.Context, q link.ListQuery) ([]link.Link, error) {
	params := db.ListLinksParams{Slugs: q.Slugs, MaxRows: int32(q.Limit), SkipRows: int32(q.Offset)}
	if params.Slugs == nil {
		params.Slugs = []string{}
	}
	rows, err := s.queries.ListLinks(ctx, params)
	if err != nil {
		return nil, err
	}
	links := make([]link.Link, len(rows))
	for i, row := range rows {
		links[i] = toLink(row)
	}
	return links, nil
}

func (s *LinkStore) Update(ctx context.Context, slug string, changes link.Changes) (link.Link, error) {
	row, err := s.queries.UpdateLink(ctx, db.UpdateLinkParams{
		Slug:      slug,
		TargetUrl: changes.TargetURL,
		ExpiresAt: changes.ExpiresAt,
	})
	return toLink(row), notFound(err)
}

func (s *LinkStore) Delete(ctx context.Context, slug string) error {
	deleted, err := s.queries.DeleteLink(ctx, slug)
	if err != nil {
		return err
	}
	if deleted == 0 {
		return link.ErrNotFound
	}
	return nil
}

func (s *LinkStore) ManageTokenHash(ctx context.Context, slug string) ([]byte, error) {
	hash, err := s.queries.GetManageTokenHash(ctx, slug)
	return hash, notFound(err)
}

func notFound(err error) error {
	if errors.Is(err, pgx.ErrNoRows) {
		return link.ErrNotFound
	}
	return err
}

func toLink(row db.Link) link.Link {
	return link.Link{
		ID:        row.ID,
		Slug:      row.Slug,
		TargetURL: row.TargetUrl,
		ExpiresAt: utc(row.ExpiresAt),
		CreatedAt: row.CreatedAt.UTC(),
		UpdatedAt: row.UpdatedAt.UTC(),
	}
}

func utc(t *time.Time) *time.Time {
	if t == nil {
		return nil
	}
	u := t.UTC()
	return &u
}
