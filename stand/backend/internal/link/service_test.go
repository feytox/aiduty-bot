package link

import (
	"context"
	"errors"
	"slices"
	"testing"
	"time"
)

var testNow = time.Date(2026, 9, 1, 12, 0, 0, 0, time.UTC)

type memoryRepo struct {
	links      map[string]Link
	hashes     map[string][]byte
	nextID     int64
	takenSlugs int
}

func newMemoryRepo() *memoryRepo {
	return &memoryRepo{links: map[string]Link{}, hashes: map[string][]byte{}}
}

func (r *memoryRepo) Create(_ context.Context, l NewLink) (Link, error) {
	if r.takenSlugs > 0 {
		r.takenSlugs--
		return Link{}, ErrSlugTaken
	}
	if _, exists := r.links[l.Slug]; exists {
		return Link{}, ErrSlugTaken
	}
	r.nextID++
	created := Link{ID: r.nextID, Slug: l.Slug, TargetURL: l.TargetURL, ExpiresAt: l.ExpiresAt, CreatedAt: testNow, UpdatedAt: testNow}
	r.links[l.Slug] = created
	r.hashes[l.Slug] = l.ManageTokenHash
	return created, nil
}

func (r *memoryRepo) Get(_ context.Context, slug string) (Link, error) {
	l, ok := r.links[slug]
	if !ok {
		return Link{}, ErrNotFound
	}
	return l, nil
}

func (r *memoryRepo) List(_ context.Context, q ListQuery) ([]Link, error) {
	var all []Link
	for _, l := range r.links {
		if len(q.Slugs) > 0 && !slices.Contains(q.Slugs, l.Slug) {
			continue
		}
		all = append(all, l)
	}
	slices.SortFunc(all, func(a, b Link) int { return int(b.ID - a.ID) })
	all = all[min(q.Offset, len(all)):]
	return all[:min(q.Limit, len(all))], nil
}

func (r *memoryRepo) Update(_ context.Context, slug string, c Changes) (Link, error) {
	l, ok := r.links[slug]
	if !ok {
		return Link{}, ErrNotFound
	}
	l.TargetURL, l.ExpiresAt = c.TargetURL, c.ExpiresAt
	r.links[slug] = l
	return l, nil
}

func (r *memoryRepo) Delete(_ context.Context, slug string) error {
	if _, ok := r.links[slug]; !ok {
		return ErrNotFound
	}
	delete(r.links, slug)
	delete(r.hashes, slug)
	return nil
}

func (r *memoryRepo) ManageTokenHash(_ context.Context, slug string) ([]byte, error) {
	hash, ok := r.hashes[slug]
	if !ok {
		return nil, ErrNotFound
	}
	return hash, nil
}

func newTestService() (*Service, *memoryRepo) {
	repo := newMemoryRepo()
	return NewService(repo, Options{SlugLength: 7, Now: func() time.Time { return testNow }}), repo
}

func TestCreateGeneratesSlugAndToken(t *testing.T) {
	svc, repo := newTestService()

	created, err := svc.Create(context.Background(), CreateInput{TargetURL: "https://go.dev"})
	if err != nil {
		t.Fatal(err)
	}
	if len(created.Link.Slug) != 7 {
		t.Errorf("slug = %q; want 7 characters", created.Link.Slug)
	}
	if created.ManageToken == "" {
		t.Error("manage token is empty")
	}
	if !manageTokenMatches(created.ManageToken, repo.hashes[created.Link.Slug]) {
		t.Error("stored hash does not match returned token")
	}
}

func TestCreateRetriesOnRandomSlugCollision(t *testing.T) {
	svc, repo := newTestService()
	repo.takenSlugs = slugGenerationRetries - 1

	if _, err := svc.Create(context.Background(), CreateInput{TargetURL: "https://go.dev"}); err != nil {
		t.Fatalf("create after collisions: %v", err)
	}

	repo.takenSlugs = slugGenerationRetries
	if _, err := svc.Create(context.Background(), CreateInput{TargetURL: "https://go.dev"}); err == nil {
		t.Fatal("expected error when every generated slug collides")
	}
}

func TestCreateWithCustomSlug(t *testing.T) {
	svc, _ := newTestService()
	ctx := context.Background()

	created, err := svc.Create(ctx, CreateInput{TargetURL: "https://go.dev", Slug: "go-home"})
	if err != nil || created.Link.Slug != "go-home" {
		t.Fatalf("create = %+v, %v", created.Link, err)
	}
	if _, err := svc.Create(ctx, CreateInput{TargetURL: "https://go.dev", Slug: "go-home"}); !errors.Is(err, ErrSlugTaken) {
		t.Fatalf("duplicate slug error = %v; want ErrSlugTaken", err)
	}
}

func TestUpdateAndDeleteRequireMatchingToken(t *testing.T) {
	svc, _ := newTestService()
	ctx := context.Background()
	created, _ := svc.Create(ctx, CreateInput{TargetURL: "https://go.dev"})
	slug := created.Link.Slug
	update := UpdateInput{TargetURL: "https://pkg.go.dev"}

	if _, err := svc.Update(ctx, slug, "", update); !errors.Is(err, ErrUnauthorized) {
		t.Errorf("update without token = %v; want ErrUnauthorized", err)
	}
	if _, err := svc.Update(ctx, slug, "wrong", update); !errors.Is(err, ErrForbidden) {
		t.Errorf("update with wrong token = %v; want ErrForbidden", err)
	}
	if _, err := svc.Update(ctx, "missing", created.ManageToken, update); !errors.Is(err, ErrNotFound) {
		t.Errorf("update missing link = %v; want ErrNotFound", err)
	}
	updated, err := svc.Update(ctx, slug, created.ManageToken, update)
	if err != nil || updated.TargetURL != "https://pkg.go.dev" {
		t.Errorf("update = %+v, %v", updated, err)
	}

	if err := svc.Delete(ctx, slug, "wrong"); !errors.Is(err, ErrForbidden) {
		t.Errorf("delete with wrong token = %v; want ErrForbidden", err)
	}
	if err := svc.Delete(ctx, slug, created.ManageToken); err != nil {
		t.Errorf("delete: %v", err)
	}
	if _, err := svc.Get(ctx, slug); !errors.Is(err, ErrNotFound) {
		t.Errorf("get after delete = %v; want ErrNotFound", err)
	}
}

func TestResolve(t *testing.T) {
	svc, repo := newTestService()
	ctx := context.Background()
	created, _ := svc.Create(ctx, CreateInput{TargetURL: "https://go.dev"})

	target, err := svc.Resolve(ctx, created.Link.Slug)
	if err != nil || target != "https://go.dev" {
		t.Fatalf("resolve = %q, %v", target, err)
	}

	expired := repo.links[created.Link.Slug]
	expiredAt := testNow
	expired.ExpiresAt = &expiredAt
	repo.links[created.Link.Slug] = expired
	if _, err := svc.Resolve(ctx, created.Link.Slug); !errors.Is(err, ErrExpired) {
		t.Errorf("resolve expired = %v; want ErrExpired", err)
	}
	if _, err := svc.Resolve(ctx, "missing"); !errors.Is(err, ErrNotFound) {
		t.Errorf("resolve missing = %v; want ErrNotFound", err)
	}
}

func TestListPagination(t *testing.T) {
	svc, _ := newTestService()
	ctx := context.Background()
	for range 5 {
		if _, err := svc.Create(ctx, CreateInput{TargetURL: "https://go.dev"}); err != nil {
			t.Fatal(err)
		}
	}

	first, err := svc.List(ctx, ListQuery{Limit: 3})
	if err != nil || len(first) != 3 {
		t.Fatalf("first page = %d links, err=%v", len(first), err)
	}
	second, err := svc.List(ctx, ListQuery{Limit: 3, Offset: 3})
	if err != nil || len(second) != 2 {
		t.Fatalf("second page = %d links, err=%v", len(second), err)
	}
}

type recorderSpy struct {
	created  int
	rejected []RejectReason
	failed   int
	updated  int
	deleted  int
	resolved []ResolveResult
}

func (r *recorderSpy) LinkCreated()                     { r.created++ }
func (r *recorderSpy) LinkRejected(reason RejectReason) { r.rejected = append(r.rejected, reason) }
func (r *recorderSpy) LinkCreateFailed()                { r.failed++ }
func (r *recorderSpy) LinkUpdated()                     { r.updated++ }
func (r *recorderSpy) LinkDeleted()                     { r.deleted++ }
func (r *recorderSpy) LinkResolved(result ResolveResult) {
	r.resolved = append(r.resolved, result)
}

func TestServiceRecordsOutcomes(t *testing.T) {
	repo := newMemoryRepo()
	spy := &recorderSpy{}
	svc := NewService(repo, Options{SlugLength: 7, Now: func() time.Time { return testNow }, Recorder: spy})
	ctx := context.Background()
	past := testNow.Add(-time.Hour)

	created, _ := svc.Create(ctx, CreateInput{TargetURL: "https://go.dev", Slug: "go-home"})
	svc.Create(ctx, CreateInput{TargetURL: "https://go.dev", Slug: "go-home"})
	svc.Create(ctx, CreateInput{TargetURL: "ftp://go.dev"})
	svc.Create(ctx, CreateInput{TargetURL: "https://go.dev", Slug: "api"})
	svc.Create(ctx, CreateInput{TargetURL: "https://go.dev", ExpiresAt: &past})
	repo.takenSlugs = slugGenerationRetries
	svc.Create(ctx, CreateInput{TargetURL: "https://go.dev"})

	svc.Update(ctx, "go-home", "wrong", UpdateInput{TargetURL: "https://pkg.go.dev"})
	svc.Update(ctx, "go-home", created.ManageToken, UpdateInput{TargetURL: "https://pkg.go.dev"})

	svc.Resolve(ctx, "go-home")
	svc.Resolve(ctx, "missing")
	expired := repo.links["go-home"]
	expired.ExpiresAt = &past
	repo.links["go-home"] = expired
	svc.Resolve(ctx, "go-home")

	svc.Delete(ctx, "go-home", "wrong")
	svc.Delete(ctx, "go-home", created.ManageToken)

	wantRejected := []RejectReason{RejectSlugTaken, RejectInvalidTargetURL, RejectInvalidSlug, RejectInvalidExpiry}
	wantResolved := []ResolveResult{ResolveFound, ResolveNotFound, ResolveExpired}
	if spy.created != 1 || spy.failed != 1 || spy.updated != 1 || spy.deleted != 1 {
		t.Errorf("created, failed, updated, deleted = %d, %d, %d, %d; want 1, 1, 1, 1", spy.created, spy.failed, spy.updated, spy.deleted)
	}
	if !slices.Equal(spy.rejected, wantRejected) {
		t.Errorf("rejected = %v; want %v", spy.rejected, wantRejected)
	}
	if !slices.Equal(spy.resolved, wantResolved) {
		t.Errorf("resolved = %v; want %v", spy.resolved, wantResolved)
	}
}
