package link

import "time"

type Link struct {
	ID        int64
	Slug      string
	TargetURL string
	ExpiresAt *time.Time
	CreatedAt time.Time
	UpdatedAt time.Time
}

func (l Link) IsExpired(now time.Time) bool {
	return l.ExpiresAt != nil && !now.Before(*l.ExpiresAt)
}

type NewLink struct {
	Slug            string
	TargetURL       string
	ManageTokenHash []byte
	ExpiresAt       *time.Time
}

type Changes struct {
	TargetURL string
	ExpiresAt *time.Time
}

type ListQuery struct {
	Limit  int
	Offset int
	Slugs  []string
}
