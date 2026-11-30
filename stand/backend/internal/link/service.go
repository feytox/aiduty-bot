package link

import (
	"context"
	"errors"
	"time"
)

const (
	defaultSlugLength     = 7
	slugGenerationRetries = 3
)

type Repository interface {
	Create(ctx context.Context, link NewLink) (Link, error)
	Get(ctx context.Context, slug string) (Link, error)
	List(ctx context.Context, query ListQuery) ([]Link, error)
	Update(ctx context.Context, slug string, changes Changes) (Link, error)
	Delete(ctx context.Context, slug string) error
	ManageTokenHash(ctx context.Context, slug string) ([]byte, error)
}

type Options struct {
	SlugLength int
	Now        func() time.Time
	Recorder   Recorder
}

type Service struct {
	repo       Repository
	slugLength int
	now        func() time.Time
	recorder   Recorder
}

func NewService(repo Repository, opts Options) *Service {
	if opts.SlugLength <= 0 {
		opts.SlugLength = defaultSlugLength
	}
	if opts.Now == nil {
		opts.Now = time.Now
	}
	if opts.Recorder == nil {
		opts.Recorder = discardRecorder{}
	}
	return &Service{repo: repo, slugLength: opts.SlugLength, now: opts.Now, recorder: opts.Recorder}
}

type CreateInput struct {
	TargetURL string
	Slug      string
	ExpiresAt *time.Time
}

type Created struct {
	Link        Link
	ManageToken string
}

func (s *Service) Create(ctx context.Context, in CreateInput) (Created, error) {
	created, err := s.create(ctx, in)
	if err == nil {
		s.recorder.LinkCreated()
	} else if reason, rejected := rejectReason(err); rejected {
		s.recorder.LinkRejected(reason)
	} else {
		s.recorder.LinkCreateFailed()
	}
	return created, err
}

func (s *Service) create(ctx context.Context, in CreateInput) (Created, error) {
	targetURL, err := validateTargetURL(in.TargetURL)
	if err != nil {
		return Created{}, err
	}
	if err := validateExpiry(in.ExpiresAt, s.now()); err != nil {
		return Created{}, err
	}
	if in.Slug != "" {
		if err := validateCustomSlug(in.Slug); err != nil {
			return Created{}, err
		}
	}

	token := newManageToken()
	newLink := NewLink{
		Slug:            in.Slug,
		TargetURL:       targetURL,
		ManageTokenHash: hashManageToken(token),
		ExpiresAt:       in.ExpiresAt,
	}

	if in.Slug != "" {
		created, err := s.repo.Create(ctx, newLink)
		return Created{Link: created, ManageToken: token}, err
	}

	for range slugGenerationRetries {
		newLink.Slug = randomSlug(s.slugLength)
		created, err := s.repo.Create(ctx, newLink)
		if errors.Is(err, ErrSlugTaken) {
			continue
		}
		return Created{Link: created, ManageToken: token}, err
	}
	return Created{}, errors.New("failed to generate a unique slug")
}

func (s *Service) Get(ctx context.Context, slug string) (Link, error) {
	return s.repo.Get(ctx, slug)
}

func (s *Service) List(ctx context.Context, query ListQuery) ([]Link, error) {
	return s.repo.List(ctx, query)
}

type UpdateInput struct {
	TargetURL string
	ExpiresAt *time.Time
}

func (s *Service) Update(ctx context.Context, slug, manageToken string, in UpdateInput) (Link, error) {
	targetURL, err := validateTargetURL(in.TargetURL)
	if err != nil {
		return Link{}, err
	}
	if err := validateExpiry(in.ExpiresAt, s.now()); err != nil {
		return Link{}, err
	}
	if err := s.authorize(ctx, slug, manageToken); err != nil {
		return Link{}, err
	}
	updated, err := s.repo.Update(ctx, slug, Changes{TargetURL: targetURL, ExpiresAt: in.ExpiresAt})
	if err == nil {
		s.recorder.LinkUpdated()
	}
	return updated, err
}

func (s *Service) Delete(ctx context.Context, slug, manageToken string) error {
	if err := s.authorize(ctx, slug, manageToken); err != nil {
		return err
	}
	if err := s.repo.Delete(ctx, slug); err != nil {
		return err
	}
	s.recorder.LinkDeleted()
	return nil
}

func (s *Service) Resolve(ctx context.Context, slug string) (string, error) {
	target, err := s.resolve(ctx, slug)
	s.recorder.LinkResolved(resolveResult(err))
	return target, err
}

func (s *Service) resolve(ctx context.Context, slug string) (string, error) {
	link, err := s.repo.Get(ctx, slug)
	if err != nil {
		return "", err
	}
	if link.IsExpired(s.now()) {
		return "", ErrExpired
	}
	return link.TargetURL, nil
}

func (s *Service) authorize(ctx context.Context, slug, manageToken string) error {
	hash, err := s.repo.ManageTokenHash(ctx, slug)
	if err != nil {
		return err
	}
	if manageToken == "" {
		return ErrUnauthorized
	}
	if !manageTokenMatches(manageToken, hash) {
		return ErrForbidden
	}
	return nil
}
