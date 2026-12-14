# 前端镜像：构建静态产物后交给 nginx（同时反代 /api、/health 到后端）
FROM node:20-alpine AS build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
# 生产构建含类型检查与密钥扫描；dist 由 .dockerignore 排除，避免拷入宿主旧产物
RUN npm run build

FROM nginx:1.27-alpine
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
