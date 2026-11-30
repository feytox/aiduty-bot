package app

import (
	"io"

	"github.com/feytox/twelve-app/backend/internal/httpapi"
)

func WriteOpenAPI(w io.Writer) error {
	spec, err := httpapi.OpenAPISpec()
	if err != nil {
		return err
	}
	_, err = w.Write(append(spec, '\n'))
	return err
}
