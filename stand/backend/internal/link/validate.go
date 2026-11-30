package link

import (
	"net/url"
	"regexp"
	"strings"
	"time"
)

const (
	maxTargetURLLength = 2048

	fieldTargetURL = "target_url"
	fieldSlug      = "slug"
	fieldExpiresAt = "expires_at"
)

var (
	customSlugPattern = regexp.MustCompile(`^[A-Za-z0-9_-]{3,64}$`)
	reservedSlugs     = map[string]struct{}{
		"api":          {},
		"assets":       {},
		"favicon.ico":  {},
		"favicon.svg":  {},
		"healthz":      {},
		"l":            {},
		"openapi":      {},
		"openapi.json": {},
		"openapi.yaml": {},
		"readyz":       {},
		"robots.txt":   {},
		"swagger":      {},
	}
)

func validateTargetURL(raw string) (string, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return "", invalid(fieldTargetURL, "must not be empty")
	}
	if len(raw) > maxTargetURLLength {
		return "", invalid(fieldTargetURL, "must be at most 2048 characters")
	}
	u, err := url.Parse(raw)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" {
		return "", invalid(fieldTargetURL, "must be an absolute http or https URL")
	}
	return u.String(), nil
}

func validateCustomSlug(slug string) error {
	if !customSlugPattern.MatchString(slug) {
		return invalid(fieldSlug, "must be 3-64 characters of letters, digits, '-' or '_'")
	}
	if _, reserved := reservedSlugs[strings.ToLower(slug)]; reserved {
		return invalid(fieldSlug, "is reserved")
	}
	return nil
}

func validateExpiry(expiresAt *time.Time, now time.Time) error {
	if expiresAt != nil && !expiresAt.After(now) {
		return invalid(fieldExpiresAt, "must be in the future")
	}
	return nil
}
