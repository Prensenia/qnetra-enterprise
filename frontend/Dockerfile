FROM node:20-alpine
WORKDIR /app
# NEXT_PUBLIC_* values are baked in at build time, so pass the API URL as a build arg.
ARG NEXT_PUBLIC_API_URL
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build
# Run as the image's unprivileged `node` user, not root. The served files stay
# owned by root, so the process can read the build but cannot rewrite it.
RUN chown -R node:node /app
USER node
EXPOSE 3000
# Trivy DS-0026: health check with Node's built-in fetch; no extra package.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3000/').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"]
CMD ["npm", "start"]
