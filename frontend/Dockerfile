# 医审星云 前端镜像：多阶段（Node 构建 → Nginx 伺服 SPA + 反代 /api）
# 构建产物里 axios baseURL=/api/v1、WS=/api/v1/ws/alerts 均为相对路径，
# 由本镜像内的 nginx 反代到后端 api:8000（含 WebSocket 升级）。
FROM node:20-alpine AS build
WORKDIR /app
# 国内构建走 npmmirror，避免 registry.npmjs.org 慢/超时
RUN npm config set registry https://registry.npmmirror.com
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:alpine AS runtime
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
