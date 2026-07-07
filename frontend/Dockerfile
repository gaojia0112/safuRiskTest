FROM docker.m.daocloud.io/library/node:22-alpine

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json /app/
RUN npm ci --no-audit --no-fund --registry=https://registry.npmmirror.com

COPY frontend /app

EXPOSE 5173

CMD ["npm", "run", "dev"]
