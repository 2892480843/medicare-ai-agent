# 外部密钥管理 (P26)

`k8s/config.yaml` 里的 Secret 是**占位值**，仅用于本地/演示，切勿放真实密钥进 Git。
生产二选一接外部密钥管理（都生成同名 `el-secret`，api/worker 无需改动）：

## 方案 A — External Secrets Operator（推荐：密钥在外部后端，集群只读同步）

密钥存于 Vault / AWS Secrets Manager / GCP SM / Azure KV，集群按需拉取、自动轮转。

```bash
# 1) 装 ESO
helm repo add external-secrets https://charts.external-secrets.io
helm install external-secrets external-secrets/external-secrets -n external-secrets --create-namespace

# 2) 在 config.yaml 删除内联 Secret（保留 ConfigMap），改用本目录清单
kubectl apply -f k8s/secrets/external-secret.yaml
```

`external-secret.yaml` 以 AWS Secrets Manager 为例（密钥 `evidence-lens/prod` 下按 property 取）。
**Vault 变体**：把 `SecretStore.spec.provider` 换成

```yaml
  provider:
    vault:
      server: https://vault.internal:8200
      path: secret
      version: v2
      auth:
        kubernetes:
          mountPath: kubernetes
          role: evidence-lens
```

## 方案 B — Sealed Secrets（密钥加密后随 Git 走，适合 GitOps 无外部后端）

```bash
# 1) 装 controller
helm repo add sealed-secrets https://bitnami-labs.github.io/sealed-secrets
helm install sealed-secrets sealed-secrets/sealed-secrets -n kube-system

# 2) 用真实值生成 SealedSecret（命令见 sealed-secret.example.yaml 顶部注释），提交产出文件
kubectl apply -f k8s/secrets/sealed-secret.yaml
```

只有目标集群的私钥能解密，密文进 Git 是安全的。

## 注意

- 两种方案都要先在 `k8s/config.yaml` 里**移除内联 `Secret`**（避免占位值覆盖真实值），ConfigMap 保留。
- 本目录清单引用的是 CRD（`external-secrets.io` / `bitnami.com`），须先装对应 controller，
  `kubectl apply` / kubeconform 才识别；未装时 `kubeconform -ignore-missing-schemas` 会跳过校验。
