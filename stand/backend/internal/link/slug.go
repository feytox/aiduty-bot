package link

import "math/rand/v2"

const slugAlphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"

func randomSlug(length int) string {
	slug := make([]byte, length)
	for i := range slug {
		slug[i] = slugAlphabet[rand.IntN(len(slugAlphabet))]
	}
	return string(slug)
}
