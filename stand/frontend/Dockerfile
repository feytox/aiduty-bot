# syntax=docker/dockerfile:1

FROM node:26-alpine AS build
WORKDIR /app
RUN npm install --global pnpm@11.8.0
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile
COPY . .
RUN pnpm build

FROM nginx:1.30-alpine
ARG VERSION=dev
ENV PORT=8080 \
    SERVICE_NAME=shortener-web \
    SERVICE_VERSION=${VERSION} \
    DEPLOYMENT_ENVIRONMENT=local
COPY nginx/access-log.conf.template nginx/default.conf.template /etc/nginx/templates/
COPY nginx/static.conf /etc/nginx/static.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
