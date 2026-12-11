FROM node:20-alpine
WORKDIR /app
COPY package*.json ./
RUN npm install
COPY . .
RUN npm run build
# Run as the image's unprivileged `node` user, not root. The served files stay
# owned by root, so the process can read the build but cannot rewrite it.
RUN chown -R node:node /app
USER node
EXPOSE 3000
CMD ["npm", "start"]
