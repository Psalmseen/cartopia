FROM node:24-alpine AS base
WORKDIR /app

# ---- dev: used by docker-compose (source is bind-mounted) ----
FROM base AS dev
COPY package.json package-lock.json ./
RUN npm ci
EXPOSE 3000
CMD ["npm", "run", "dev", "--", "--hostname", "0.0.0.0"]

# ---- build ----
FROM base AS build
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Addresses are built into the app: rebuild when they change.
ARG NEXT_PUBLIC_API_URL
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
# Stores are served at {slug}.<root domain>, e.g. cartopia.ng
ARG NEXT_PUBLIC_ROOT_DOMAIN
ENV NEXT_PUBLIC_ROOT_DOMAIN=$NEXT_PUBLIC_ROOT_DOMAIN
# "off" where there is no wildcard domain for store addresses.
ARG NEXT_PUBLIC_STOREFRONTS
ENV NEXT_PUBLIC_STOREFRONTS=$NEXT_PUBLIC_STOREFRONTS
# Optional browser error reporting.
ARG NEXT_PUBLIC_SENTRY_DSN
ENV NEXT_PUBLIC_SENTRY_DSN=$NEXT_PUBLIC_SENTRY_DSN

# Who the terms and privacy pages speak for (see docs/PILOT.md).
ARG NEXT_PUBLIC_COMPANY_NAME
ENV NEXT_PUBLIC_COMPANY_NAME=$NEXT_PUBLIC_COMPANY_NAME
ARG NEXT_PUBLIC_SUPPORT_EMAIL
ENV NEXT_PUBLIC_SUPPORT_EMAIL=$NEXT_PUBLIC_SUPPORT_EMAIL
ARG NEXT_PUBLIC_COMPANY_ADDRESS
ENV NEXT_PUBLIC_COMPANY_ADDRESS=$NEXT_PUBLIC_COMPANY_ADDRESS
ARG NEXT_PUBLIC_LEGAL_DRAFT
ENV NEXT_PUBLIC_LEGAL_DRAFT=$NEXT_PUBLIC_LEGAL_DRAFT
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

# ---- prod: minimal standalone server, not root ----
FROM node:24-alpine AS prod
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --from=build --chown=node:node /app/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
