package app

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"strconv"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"github.com/feytox/twelve-app/backend/internal/config"
	"github.com/feytox/twelve-app/backend/internal/httpapi"
	"github.com/feytox/twelve-app/backend/internal/link"
	"github.com/feytox/twelve-app/backend/internal/logattr"
	"github.com/feytox/twelve-app/backend/internal/metrics"
	"github.com/feytox/twelve-app/backend/internal/postgres"
)

func Serve(ctx context.Context, log *slog.Logger, version string) error {
	cfg, err := config.Load[config.Serve]()
	if err != nil {
		return fmt.Errorf("load config: %w", err)
	}

	srv, err := newServer(ctx, cfg, log, version)
	if err != nil {
		return err
	}
	defer srv.close()

	return srv.run(ctx)
}

type server struct {
	log             *slog.Logger
	pool            *pgxpool.Pool
	httpServer      *http.Server
	metricsServer   *http.Server
	shutdownTimeout time.Duration
}

func newServer(ctx context.Context, cfg config.Serve, log *slog.Logger, version string) (*server, error) {
	pool, err := postgres.Connect(ctx, cfg.Database)
	if err != nil {
		return nil, err
	}

	registry := metrics.NewRegistry()
	links := link.NewService(postgres.NewLinkStore(pool), link.Options{
		SlugLength: cfg.Links.SlugLength,
		Recorder:   metrics.NewLinks(registry),
	})

	httpServer := &http.Server{
		Addr: net.JoinHostPort("", strconv.Itoa(cfg.HTTP.Port)),
		Handler: httpapi.NewHandler(httpapi.Deps{
			Links:         links,
			Database:      pool,
			Requests:      metrics.NewHTTP(registry),
			Log:           log,
			PublicBaseURL: cfg.Links.PublicBaseURL,
			Version:       version,
		}),
		ReadHeaderTimeout: cfg.HTTP.ReadHeaderTimeout,
		ReadTimeout:       cfg.HTTP.ReadTimeout,
		WriteTimeout:      cfg.HTTP.WriteTimeout,
		IdleTimeout:       cfg.HTTP.IdleTimeout,
	}

	metricsServer := &http.Server{
		Addr:              net.JoinHostPort("", strconv.Itoa(cfg.Metrics.Port)),
		Handler:           metrics.Handler(registry),
		ReadHeaderTimeout: cfg.HTTP.ReadHeaderTimeout,
		ReadTimeout:       cfg.HTTP.ReadTimeout,
		WriteTimeout:      cfg.HTTP.WriteTimeout,
		IdleTimeout:       cfg.HTTP.IdleTimeout,
	}

	return &server{
		log:             log,
		pool:            pool,
		httpServer:      httpServer,
		metricsServer:   metricsServer,
		shutdownTimeout: cfg.HTTP.ShutdownTimeout,
	}, nil
}

func (s *server) run(ctx context.Context) error {
	serveErr := make(chan error, 2)
	go func() {
		s.log.Info("http server listening", "addr", s.httpServer.Addr)
		serveErr <- s.httpServer.ListenAndServe()
	}()
	go func() {
		s.log.Info("metrics server listening", "addr", s.metricsServer.Addr)
		serveErr <- s.metricsServer.ListenAndServe()
	}()

	select {
	case err := <-serveErr:
		if !errors.Is(err, http.ErrServerClosed) {
			s.shutdown()
			return fmt.Errorf("http server: %w", err)
		}
	case <-ctx.Done():
		s.log.Info("shutdown signal received")
	}

	s.shutdown()
	return nil
}

func (s *server) shutdown() {
	ctx, cancel := context.WithTimeout(context.Background(), s.shutdownTimeout)
	defer cancel()

	if err := s.httpServer.Shutdown(ctx); err != nil {
		s.log.Error("http server shutdown failed", logattr.Error(err))
	}
	if err := s.metricsServer.Shutdown(ctx); err != nil {
		s.log.Error("metrics server shutdown failed", logattr.Error(err))
	}
	s.log.Info("shutdown complete")
}

func (s *server) close() {
	s.pool.Close()
}
