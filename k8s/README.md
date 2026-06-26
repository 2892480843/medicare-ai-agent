# K8s 部署清单 (P13)

生产编排。应用镜像 `evidence-lens-api:latest` 由仓库根 `Dockerfile` 构建后推送到镜像仓库
（本地集群可 `kind load docker-image` / `minikube image load`）。

## 部署

```bash
# 构建并加载镜像（示例：kind）
docker build -t evidence-lens-api:latest .
kind load docker-image evidence-lens-api:latest

# 应用全部清单
kubectl apply -k k8s/            # 或：kubectl apply -f k8s/
kubectl -n evidence-lens get pods
```

## 组件

| 资源 | 说明 |
|---|---|
| postgres | StatefulSet + 10Gi PVC，pgvector 镜像 |
| redis | Deployment + Service |
| minio | Deployment + 20Gi PVC，S3 对象存储（控制台 :9001） |
| api | Deployment×2 + Service + HPA(2–8, CPU 70%)；initContainer 等待 PG 并跑 `alembic upgrade head` |
| worker | Deployment×2（Celery）；initContainer 等待 PG/Redis |
| el-migrate | Job：显式 `alembic upgrade head`（CI / 手动） |
| ingress | nginx，`evidence-lens.local` → api:8000 |

机密集中在 `config.yaml` 的 Secret —— 生产请替换为真实值并改用 External Secrets /
Sealed Secrets / 云 KMS，切勿提交明文。`AUTO_CREATE_TABLES=false`，schema 完全由 Alembic 管理。

## 离线校验（无需集群）

```bash
docker run --rm -v "$PWD/k8s":/k8s ghcr.io/yannh/kubeconform:latest \
  -strict -summary -ignore-missing-schemas \
  $(ls k8s/*.yaml | grep -v kustomization)
```
