package link

import "errors"

type ResolveResult string

const (
	ResolveFound    ResolveResult = "found"
	ResolveNotFound ResolveResult = "not_found"
	ResolveExpired  ResolveResult = "expired"
	ResolveFailed   ResolveResult = "error"
)

var ResolveResults = []ResolveResult{ResolveFound, ResolveNotFound, ResolveExpired, ResolveFailed}

type RejectReason string

const (
	RejectInvalidTargetURL RejectReason = "invalid_target_url"
	RejectInvalidSlug      RejectReason = "invalid_slug"
	RejectInvalidExpiry    RejectReason = "invalid_expiry"
	RejectSlugTaken        RejectReason = "slug_taken"
)

var RejectReasons = []RejectReason{RejectInvalidTargetURL, RejectInvalidSlug, RejectInvalidExpiry, RejectSlugTaken}

type Recorder interface {
	LinkCreated()
	LinkRejected(reason RejectReason)
	LinkCreateFailed()
	LinkUpdated()
	LinkDeleted()
	LinkResolved(result ResolveResult)
}

type discardRecorder struct{}

func (discardRecorder) LinkCreated()               {}
func (discardRecorder) LinkRejected(RejectReason)  {}
func (discardRecorder) LinkCreateFailed()          {}
func (discardRecorder) LinkUpdated()               {}
func (discardRecorder) LinkDeleted()               {}
func (discardRecorder) LinkResolved(ResolveResult) {}

func rejectReason(err error) (RejectReason, bool) {
	if errors.Is(err, ErrSlugTaken) {
		return RejectSlugTaken, true
	}
	validation, ok := errors.AsType[*ValidationError](err)
	if !ok {
		return "", false
	}
	switch validation.Field {
	case fieldTargetURL:
		return RejectInvalidTargetURL, true
	case fieldSlug:
		return RejectInvalidSlug, true
	case fieldExpiresAt:
		return RejectInvalidExpiry, true
	}
	return "", false
}

func resolveResult(err error) ResolveResult {
	switch {
	case err == nil:
		return ResolveFound
	case errors.Is(err, ErrNotFound):
		return ResolveNotFound
	case errors.Is(err, ErrExpired):
		return ResolveExpired
	default:
		return ResolveFailed
	}
}
