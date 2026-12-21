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
CMD ["npm", "start"]
