# Argo CD repo-server init container: sops + helm-secrets (+ the helm wrapper) into /gitops-tools,
# so Helm sources can use SOPS-encrypted values files (valueFiles: secrets://...). Same as digit-lts.
mkdir -p "${HELM_PLUGINS}"
GO_ARCH=$(uname -m | sed -e 's/x86_64/amd64/' -e 's/aarch64$/arm64/')
wget -qO "${HELM_SECRETS_SOPS_PATH}" "https://github.com/getsops/sops/releases/download/v${SOPS_VERSION}/sops-v${SOPS_VERSION}.linux.${GO_ARCH}"
wget -qO- "https://github.com/jkroepke/helm-secrets/releases/download/v${HELM_SECRETS_VERSION}/helm-secrets.tar.gz" | tar -C "${HELM_PLUGINS}" -xzf-
chmod +x "${HELM_SECRETS_SOPS_PATH}"
cp "${HELM_PLUGINS}/helm-secrets/scripts/wrapper/helm.sh" /gitops-tools/helm
