FROM node:26-alpine AS build
WORKDIR /app

RUN npm i -g pnpm@9.15.9

ENV HUSKY=0
ARG VITE_API_BASE_URL
ARG VITE_SITE_HOSTNAME
ARG VITE_UMAMI_SCRIPT_URL
ARG VITE_UMAMI_WEBSITE_ID
ARG VITE_PRIMEUI_LICENSE_KEY

ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
ENV VITE_SITE_HOSTNAME=${VITE_SITE_HOSTNAME}
ENV VITE_UMAMI_SCRIPT_URL=${VITE_UMAMI_SCRIPT_URL}
ENV VITE_UMAMI_WEBSITE_ID=${VITE_UMAMI_WEBSITE_ID}
ENV VITE_PRIMEUI_LICENSE_KEY=${VITE_PRIMEUI_LICENSE_KEY}

COPY package.json pnpm-lock.yaml ./

RUN pnpm install --frozen-lockfile

COPY . .

# Set here so that a new version does not install the packages again
ARG VITE_APP_VERSION
ENV VITE_APP_VERSION=${VITE_APP_VERSION}

# Vite reads the VITE_* variables from the environment set above. Source maps are
# only for local debugging; keep them out of the served image
RUN pnpm build && find dist \( -name '*.map' -o -name '*.map.gz' \) -delete

FROM nginx:1.30.9-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
