package httpapi

import (
	"errors"
	"log/slog"
	"net/http"

	"github.com/go-chi/chi/v5"

	"github.com/feytox/twelve-app/backend/internal/link"
	"github.com/feytox/twelve-app/backend/internal/logattr"
)

func redirect(links LinkService, log *slog.Logger) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		target, err := links.Resolve(r.Context(), chi.URLParam(r, "slug"))
		switch {
		case err == nil:
			w.Header().Set("Cache-Control", "no-store")
			http.Redirect(w, r, target, http.StatusFound)
		case errors.Is(err, link.ErrNotFound):
			http.Error(w, "short link not found", http.StatusNotFound)
		case errors.Is(err, link.ErrExpired):
			http.Error(w, "short link expired", http.StatusGone)
		default:
			log.ErrorContext(r.Context(), "failed to resolve link", logattr.Error(err))
			http.Error(w, "internal error", http.StatusInternalServerError)
		}
	}
}
