package link

import (
	"errors"
	"strings"
	"testing"
	"time"
)

func TestValidateTargetURL(t *testing.T) {
	tests := []struct {
		name    string
		raw     string
		want    string
		wantErr bool
	}{
		{name: "https", raw: "https://go.dev/doc/", want: "https://go.dev/doc/"},
		{name: "http with query", raw: "http://example.com/a?b=c", want: "http://example.com/a?b=c"},
		{name: "trims spaces", raw: "  https://example.com  ", want: "https://example.com"},
		{name: "empty", raw: "", wantErr: true},
		{name: "relative", raw: "/path", wantErr: true},
		{name: "unsupported scheme", raw: "javascript:alert(1)", wantErr: true},
		{name: "missing host", raw: "https://", wantErr: true},
		{name: "too long", raw: "https://example.com/" + strings.Repeat("a", maxTargetURLLength), wantErr: true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got, err := validateTargetURL(tt.raw)
			if tt.wantErr {
				assertValidationError(t, err, "target_url")
				return
			}
			if err != nil || got != tt.want {
				t.Fatalf("validateTargetURL(%q) = %q, %v; want %q", tt.raw, got, err, tt.want)
			}
		})
	}
}

func TestValidateCustomSlug(t *testing.T) {
	valid := []string{"abc", "go-docs", "Release_2026", strings.Repeat("x", 64)}
	for _, slug := range valid {
		if err := validateCustomSlug(slug); err != nil {
			t.Errorf("validateCustomSlug(%q) = %v; want nil", slug, err)
		}
	}
	invalid := []string{"ab", strings.Repeat("x", 65), "with space", "slash/slug", "кириллица", "api", "Swagger", "openapi.json"}
	for _, slug := range invalid {
		assertValidationError(t, validateCustomSlug(slug), "slug")
	}
}

func TestValidateExpiry(t *testing.T) {
	now := time.Date(2026, 9, 1, 12, 0, 0, 0, time.UTC)
	future := now.Add(time.Minute)
	past := now.Add(-time.Minute)

	if err := validateExpiry(nil, now); err != nil {
		t.Errorf("nil expiry: %v", err)
	}
	if err := validateExpiry(&future, now); err != nil {
		t.Errorf("future expiry: %v", err)
	}
	assertValidationError(t, validateExpiry(&now, now), "expires_at")
	assertValidationError(t, validateExpiry(&past, now), "expires_at")
}

func TestRandomSlug(t *testing.T) {
	seen := make(map[string]struct{})
	for range 1000 {
		slug := randomSlug(7)
		if len(slug) != 7 {
			t.Fatalf("len(%q) = %d; want 7", slug, len(slug))
		}
		for _, r := range slug {
			if !strings.ContainsRune(slugAlphabet, r) {
				t.Fatalf("slug %q contains %q outside the slug alphabet", slug, r)
			}
		}
		seen[slug] = struct{}{}
	}
	if len(seen) < 1000 {
		t.Fatalf("got %d unique slugs out of 1000", len(seen))
	}
}

func TestManageToken(t *testing.T) {
	token := newManageToken()
	hash := hashManageToken(token)
	if !manageTokenMatches(token, hash) {
		t.Fatal("token does not match its own hash")
	}
	if manageTokenMatches(newManageToken(), hash) {
		t.Fatal("different token matches the hash")
	}
}

func assertValidationError(t *testing.T, err error, field string) {
	t.Helper()
	validation, ok := errors.AsType[*ValidationError](err)
	if !ok {
		t.Fatalf("error = %v; want *ValidationError", err)
	}
	if validation.Field != field {
		t.Fatalf("validation field = %q; want %q", validation.Field, field)
	}
}
