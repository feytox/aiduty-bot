package link

import (
	"bytes"
	"crypto/rand"
	"crypto/sha256"
)

func newManageToken() string {
	return rand.Text()
}

func hashManageToken(token string) []byte {
	sum := sha256.Sum256([]byte(token))
	return sum[:]
}

func manageTokenMatches(token string, hash []byte) bool {
	return bytes.Equal(hashManageToken(token), hash)
}
