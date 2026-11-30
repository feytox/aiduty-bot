package metrics

import (
	"github.com/prometheus/client_golang/prometheus"

	"github.com/feytox/twelve-app/backend/internal/link"
)

const namespace = "shortener"

type Links struct {
	created   prometheus.Counter
	rejected  *prometheus.CounterVec
	failed    prometheus.Counter
	updated   prometheus.Counter
	deleted   prometheus.Counter
	redirects *prometheus.CounterVec
}

func NewLinks(registerer prometheus.Registerer) *Links {
	m := &Links{
		created: prometheus.NewCounter(prometheus.CounterOpts{
			Namespace: namespace,
			Name:      "links_created_total",
			Help:      "Short links created.",
		}),
		rejected: prometheus.NewCounterVec(prometheus.CounterOpts{
			Namespace: namespace,
			Name:      "links_rejected_total",
			Help:      "Link creation requests rejected, by reason.",
		}, []string{"reason"}),
		failed: prometheus.NewCounter(prometheus.CounterOpts{
			Namespace: namespace,
			Name:      "links_create_failed_total",
			Help:      "Link creation requests that failed on the server side.",
		}),
		updated: prometheus.NewCounter(prometheus.CounterOpts{
			Namespace: namespace,
			Name:      "links_updated_total",
			Help:      "Short links updated by their owners.",
		}),
		deleted: prometheus.NewCounter(prometheus.CounterOpts{
			Namespace: namespace,
			Name:      "links_deleted_total",
			Help:      "Short links deleted by their owners.",
		}),
		redirects: prometheus.NewCounterVec(prometheus.CounterOpts{
			Namespace: namespace,
			Name:      "redirects_total",
			Help:      "Short link resolutions, by result.",
		}, []string{"result"}),
	}
	for _, reason := range link.RejectReasons {
		m.rejected.WithLabelValues(string(reason))
	}
	for _, result := range link.ResolveResults {
		m.redirects.WithLabelValues(string(result))
	}
	registerer.MustRegister(m.created, m.rejected, m.failed, m.updated, m.deleted, m.redirects)
	return m
}

func (m *Links) LinkCreated() {
	m.created.Inc()
}

func (m *Links) LinkRejected(reason link.RejectReason) {
	m.rejected.WithLabelValues(string(reason)).Inc()
}

func (m *Links) LinkCreateFailed() {
	m.failed.Inc()
}

func (m *Links) LinkUpdated() {
	m.updated.Inc()
}

func (m *Links) LinkDeleted() {
	m.deleted.Inc()
}

func (m *Links) LinkResolved(result link.ResolveResult) {
	m.redirects.WithLabelValues(string(result)).Inc()
}
