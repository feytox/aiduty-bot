package httpapi

import (
	"context"
	"encoding/json"
	"log/slog"
	"net/http"

	"github.com/danielgtaylor/huma/v2"
	"github.com/danielgtaylor/huma/v2/adapters/humachi"
	"github.com/go-chi/chi/v5"
	"github.com/go-chi/chi/v5/middleware"

	"github.com/feytox/twelve-app/backend/internal/link"
)

const (
	apiTitle            = "Shortener API"
	apiVersion          = "1.0.0"
	manageTokenSecurity = "manageToken"
)

type LinkService interface {
	Create(ctx context.Context, in link.CreateInput) (link.Created, error)
	Get(ctx context.Context, slug string) (link.Link, error)
	List(ctx context.Context, query link.ListQuery) ([]link.Link, error)
	Update(ctx context.Context, slug, manageToken string, in link.UpdateInput) (link.Link, error)
	Delete(ctx context.Context, slug, manageToken string) error
	Resolve(ctx context.Context, slug string) (string, error)
}

type Pinger interface {
	Ping(ctx context.Context) error
}

type Deps struct {
	Links         LinkService
	Database      Pinger
	Requests      RequestRecorder
	Log           *slog.Logger
	PublicBaseURL string
	Version       string
}

func NewHandler(deps Deps) http.Handler {
	router := chi.NewRouter()
	router.Use(advertiseVersion(deps.Version), middleware.RequestID, middleware.RealIP, observeRequests(deps.Log, deps.Requests), recoverPanics(deps.Log))

	registerHealth(router, deps.Database)
	registerAPI(router, deps)
	router.Get("/{slug}", redirect(deps.Links, deps.Log))

	return router
}

func OpenAPISpec() ([]byte, error) {
	api := registerAPI(chi.NewRouter(), Deps{Log: slog.New(slog.DiscardHandler)})
	return json.MarshalIndent(api.OpenAPI(), "", "  ")
}

func registerAPI(router chi.Router, deps Deps) huma.API {
	config := huma.DefaultConfig(apiTitle, apiVersion)
	config.DocsPath = "/swagger"
	config.DocsRenderer = huma.DocsRendererSwaggerUI
	config.SchemasPath = ""
	config.CreateHooks = nil
	config.Components.SecuritySchemes = map[string]*huma.SecurityScheme{
		manageTokenSecurity: {
			Type:   "http",
			Scheme: "bearer",
		},
	}

	api := humachi.New(router, config)
	registerLinkOperations(api, &linkHandlers{
		links:         deps.Links,
		log:           deps.Log,
		publicBaseURL: deps.PublicBaseURL,
	})
	return api
}
