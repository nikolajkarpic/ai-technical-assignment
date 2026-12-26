# The web app. Built from the root of the repository, because it also reads executives.toml.
FROM node:20-slim AS build
WORKDIR /app/web
ENV NEXT_TELEMETRY_DISABLED=1
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web .
RUN npm run build && npm prune --omit=dev

FROM node:20-slim
WORKDIR /app/web
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
# With an owner: a strict umask on the computer would otherwise make them unreadable for this user.
COPY --chown=node:node deploy/start.sh /start.sh
COPY --chown=node:node executives.toml /app/executives.toml
COPY --from=build --chown=node:node /app/web ./
USER node
ENTRYPOINT ["sh", "/start.sh"]
CMD ["sh", "-c", "echo \"Web chat: http://localhost:$WEB_PORT\"; exec node_modules/.bin/next start -H 0.0.0.0 -p 3000"]
