package httpapi

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"strings"
	"time"

	"github.com/danielgtaylor/huma/v2"

	"github.com/feytox/twelve-app/backend/internal/link"
	"github.com/feytox/twelve-app/backend/internal/logattr"
)

const linksTag = "Links"

type Link struct {
	Slug      string     `json:"slug"`
	ShortURL  string     `json:"short_url" format:"uri"`
	TargetURL string     `json:"target_url" format:"uri"`
	ExpiresAt *time.Time `json:"expires_at" nullable:"true"`
	CreatedAt time.Time  `json:"created_at"`
	UpdatedAt time.Time  `json:"updated_at"`
}

type LinkOutput struct {
	Body Link
}

type CreateLinkInput struct {
	Body struct {
		TargetURL string     `json:"target_url" maxLength:"2048"`
		Slug      string     `json:"slug,omitempty" maxLength:"64"`
		ExpiresAt *time.Time `json:"expires_at,omitempty"`
	}
}

type CreateLinkOutput struct {
	Body struct {
		Link        Link   `json:"link"`
		ManageToken string `json:"manage_token"`
	}
}

type ListLinksInput struct {
	Limit  int      `query:"limit" default:"20" minimum:"1" maximum:"100"`
	Offset int      `query:"offset" minimum:"0"`
	Slugs  []string `query:"slug,explode" maxItems:"100"`
}

type ListLinksOutput struct {
	Body struct {
		Items []Link `json:"items" nullable:"false"`
	}
}

type SlugInput struct {
	Slug string `path:"slug" maxLength:"64"`
}

type ManagedSlugInput struct {
	SlugInput
	Authorization string `header:"Authorization" hidden:"true"`
}

type UpdateLinkInput struct {
	ManagedSlugInput
	Body struct {
		TargetURL string     `json:"target_url" maxLength:"2048"`
		ExpiresAt *time.Time `json:"expires_at,omitempty"`
	}
}

type linkHandlers struct {
	links         LinkService
	log           *slog.Logger
	publicBaseURL string
}

func registerLinkOperations(api huma.API, h *linkHandlers) {
	manageSecurity := []map[string][]string{{manageTokenSecurity: {}}}

	huma.Register(api, huma.Operation{
		OperationID:   "create-link",
		Method:        http.MethodPost,
		Path:          "/api/links",
		Tags:          []string{linksTag},
		DefaultStatus: http.StatusCreated,
		Errors:        []int{http.StatusConflict, http.StatusUnprocessableEntity},
	}, h.create)

	huma.Register(api, huma.Operation{
		OperationID: "list-links",
		Method:      http.MethodGet,
		Path:        "/api/links",
		Tags:        []string{linksTag},
	}, h.list)

	huma.Register(api, huma.Operation{
		OperationID: "get-link",
		Method:      http.MethodGet,
		Path:        "/api/links/{slug}",
		Tags:        []string{linksTag},
		Errors:      []int{http.StatusNotFound},
	}, h.get)

	huma.Register(api, huma.Operation{
		OperationID: "update-link",
		Method:      http.MethodPut,
		Path:        "/api/links/{slug}",
		Tags:        []string{linksTag},
		Security:    manageSecurity,
		Errors:      []int{http.StatusUnauthorized, http.StatusForbidden, http.StatusNotFound, http.StatusUnprocessableEntity},
	}, h.update)

	huma.Register(api, huma.Operation{
		OperationID:   "delete-link",
		Method:        http.MethodDelete,
		Path:          "/api/links/{slug}",
		Tags:          []string{linksTag},
		Security:      manageSecurity,
		DefaultStatus: http.StatusNoContent,
		Errors:        []int{http.StatusUnauthorized, http.StatusForbidden, http.StatusNotFound},
	}, h.delete)
}

func (h *linkHandlers) create(ctx context.Context, in *CreateLinkInput) (*CreateLinkOutput, error) {
	created, err := h.links.Create(ctx, link.CreateInput{
		TargetURL: in.Body.TargetURL,
		Slug:      in.Body.Slug,
		ExpiresAt: in.Body.ExpiresAt,
	})
	if err != nil {
		return nil, h.problem(ctx, err)
	}
	out := &CreateLinkOutput{}
	out.Body.Link = h.toBody(created.Link)
	out.Body.ManageToken = created.ManageToken
	return out, nil
}

func (h *linkHandlers) list(ctx context.Context, in *ListLinksInput) (*ListLinksOutput, error) {
	links, err := h.links.List(ctx, link.ListQuery{Limit: in.Limit, Offset: in.Offset, Slugs: in.Slugs})
	if err != nil {
		return nil, h.problem(ctx, err)
	}
	out := &ListLinksOutput{}
	out.Body.Items = make([]Link, len(links))
	for i, l := range links {
		out.Body.Items[i] = h.toBody(l)
	}
	return out, nil
}

func (h *linkHandlers) get(ctx context.Context, in *SlugInput) (*LinkOutput, error) {
	l, err := h.links.Get(ctx, in.Slug)
	if err != nil {
		return nil, h.problem(ctx, err)
	}
	return &LinkOutput{Body: h.toBody(l)}, nil
}

func (h *linkHandlers) update(ctx context.Context, in *UpdateLinkInput) (*LinkOutput, error) {
	l, err := h.links.Update(ctx, in.Slug, bearerToken(in.Authorization), link.UpdateInput{
		TargetURL: in.Body.TargetURL,
		ExpiresAt: in.Body.ExpiresAt,
	})
	if err != nil {
		return nil, h.problem(ctx, err)
	}
	return &LinkOutput{Body: h.toBody(l)}, nil
}

func (h *linkHandlers) delete(ctx context.Context, in *ManagedSlugInput) (*struct{}, error) {
	if err := h.links.Delete(ctx, in.Slug, bearerToken(in.Authorization)); err != nil {
		return nil, h.problem(ctx, err)
	}
	return nil, nil
}

func (h *linkHandlers) toBody(l link.Link) Link {
	return Link{
		Slug:      l.Slug,
		ShortURL:  strings.TrimRight(h.publicBaseURL, "/") + "/" + l.Slug,
		TargetURL: l.TargetURL,
		ExpiresAt: l.ExpiresAt,
		CreatedAt: l.CreatedAt,
		UpdatedAt: l.UpdatedAt,
	}
}

func (h *linkHandlers) problem(ctx context.Context, err error) error {
	if validation, ok := errors.AsType[*link.ValidationError](err); ok {
		return huma.Error422UnprocessableEntity("validation failed", &huma.ErrorDetail{
			Location: "body." + validation.Field,
			Message:  validation.Reason,
		})
	}
	switch {
	case errors.Is(err, link.ErrNotFound):
		return huma.Error404NotFound(err.Error())
	case errors.Is(err, link.ErrSlugTaken):
		return huma.Error409Conflict(err.Error())
	case errors.Is(err, link.ErrUnauthorized):
		return huma.Error401Unauthorized(err.Error())
	case errors.Is(err, link.ErrForbidden):
		return huma.Error403Forbidden(err.Error())
	}
	h.log.ErrorContext(ctx, "link operation failed", logattr.Error(err))
	return huma.Error500InternalServerError("internal error")
}

func bearerToken(header string) string {
	scheme, token, found := strings.Cut(header, " ")
	if !found || !strings.EqualFold(scheme, "Bearer") {
		return ""
	}
	return strings.TrimSpace(token)
}
