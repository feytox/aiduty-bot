# syntax=docker/dockerfile:1

FROM golang:1.27-alpine AS build
WORKDIR /src
COPY . .
ARG VERSION=dev
RUN --mount=type=cache,target=/go/pkg/mod \
    --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 go build -trimpath -ldflags="-s -w -X main.version=${VERSION}" -o /out/shortener ./cmd/shortener

FROM gcr.io/distroless/static-debian13:nonroot
COPY --from=build /out/shortener /usr/local/bin/shortener
EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/shortener"]
CMD ["serve"]
