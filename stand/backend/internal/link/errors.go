package link

import (
	"errors"
	"fmt"
)

var (
	ErrNotFound     = errors.New("link not found")
	ErrExpired      = errors.New("link expired")
	ErrSlugTaken    = errors.New("slug already taken")
	ErrUnauthorized = errors.New("manage token required")
	ErrForbidden    = errors.New("manage token does not match")
)

type ValidationError struct {
	Field  string
	Reason string
}

func (e *ValidationError) Error() string {
	return fmt.Sprintf("%s: %s", e.Field, e.Reason)
}

func invalid(field, reason string) error {
	return &ValidationError{Field: field, Reason: reason}
}
