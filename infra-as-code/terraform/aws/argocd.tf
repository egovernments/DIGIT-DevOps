# Argo CD, installed by Terraform (var.enable_argocd) from the packaged chart on helm.digit.org
# (digit3/backbone/argo-cd). The deployment repo is egovernments/DIGIT-DevOps (public: no repo credential).
# AppProjects and ApplicationSets / Applications are NOT created here: they live in Git.
# Like digit-lts: Applications/ApplicationSets (in Git) can use Helm sources with SOPS-encrypted values files
# (valueFiles: secrets://...): the repo-server has helm-secrets + sops, decrypting with the SOPS identity.
# The install also carries what the DIGIT SaaS helmfile deployment needs:
#   - the config-management plugin "digit-saas-helmfile" (helmfile 1.8.4 sidecar), so Applications can
#     render an environment with  source.plugin: {name: digit-saas-helmfile, env: [{name: MODE, value: release|apps}, {name: DIGIT_ENV, value: <env>}, ...]}
#     (same command as egovernments/helm-charts helmfile/digit3-saas/argocd; files/argocd-cmp-generate.sh);
#   - the SOPS identity to decrypt the secrets file: the IRSA role from sops.tf (KMS) and/or an age key;
#   - optional UI ingress at https://<argocd_domain>/argocd.
# Keep deployment.argocd.enabled: false in the environment file (the helmfile must not manage Argo CD).

locals {
  argocd_sops_role_arn = var.enable_sops_kms_key && var.sops_argocd_irsa ? module.sops_argocd_irsa[0].arn : ""
  argocd_age           = var.argocd_sops_age_key != ""
  argocd_github_sso    = var.argocd_github_client_id != "" && var.argocd_domain != ""

  argocd_values = {
    configs = {
      params = {
        "server.insecure"                        = true # TLS ends at ingress-nginx
        "server.basehref"                        = "/argocd"
        "server.rootpath"                        = "/argocd"
        "controller.repo.server.timeout.seconds" = 600 # helmfile renders a whole environment
        "reposerver.parallelism.limit"           = 3   # cap concurrent renders (sidecar memory)
        "reposerver.enable.git.submodule"        = false
        "controller.diff.server.side"            = true
      }
      cm = merge(
        {
          "timeout.reconciliation" = "180s"
          # helm-secrets: valueFiles "secrets://<file>" are decrypted with sops (digit-lts pattern)
          "helm.valuesFileSchemes" = "secrets, secrets+literal, https"
          # the root app waits for each child Application's health (sync waves = deploy order)
          "resource.customizations.health.argoproj.io_Application" = <<-EOT
            hs = {}
            hs.status = "Progressing"
            hs.message = ""
            if obj.status ~= nil and obj.status.health ~= nil then
              hs.status = obj.status.health.status
              if obj.status.health.message ~= nil then hs.message = obj.status.health.message end
            end
            return hs
          EOT
        },
        var.argocd_domain != "" ? { url = "https://${var.argocd_domain}/argocd" } : {},
        # GitHub login inside Argo CD (Dex), on top of the oauth2-proxy gate on the ingress.
        local.argocd_github_sso ? {
          "dex.config" = yamlencode({
            connectors = [{
              type = "github"
              id   = "github"
              name = "GitHub"
              config = {
                clientID      = var.argocd_github_client_id
                clientSecret  = "$dex.github.clientSecret" # key in argocd-secret (configs.secret.extra)
                orgs          = [{ name = var.argocd_github_org, teams = keys(var.argocd_github_team_roles) }]
                teamNameField = "slug" # groups claim = "<org>:<team-slug>"
                loadAllGroups = false
              }
            }]
          })
          "admin.enabled" = tostring(var.argocd_admin_enabled)
        } : {}
      )
      # Team -> Argo CD role. Unlisted users get nothing (policy.default empty).
      rbac = local.argocd_github_sso ? {
        "policy.default" = ""
        "scopes"         = "[groups]"
        # Team -> built-in role bindings, then the custom project-scoped roles.
        "policy.csv" = join("\n", concat(
          [for team, role in var.argocd_github_team_roles : "g, ${var.argocd_github_org}:${team}, role:${role}"],
          [trimspace(var.argocd_extra_rbac_policy_csv)],
        ))
      } : {}
      secret = local.argocd_github_sso ? {
        extra = { "dex.github.clientSecret" = var.argocd_github_client_secret }
      } : {}
      cmp = {
        create = true
        plugins = {
          digit-saas-helmfile = {
            generate = {
              command = ["bash", "-c"]
              args    = [file("${path.module}/files/argocd-cmp-generate.sh")]
            }
          }
        }
      }
    }
    server = var.argocd_domain == "" ? {} : {
      ingress = {
        enabled          = true
        ingressClassName = "nginx"
        hostname         = var.argocd_domain
        path             = "/argocd"
        pathType         = "Prefix"
        annotations = merge(
          { "cert-manager.io/cluster-issuer" = "letsencrypt-prod" },
          # Only members of the oauth2-proxy GitHub org/teams reach the UI (test-lts pattern):
          # auth-url = in-cluster oauth2-proxy, auth-signin = its public login redirect.
          var.argocd_oauth2_proxy_auth_url == "" ? {} : {
            "nginx.ingress.kubernetes.io/auth-url"    = var.argocd_oauth2_proxy_auth_url
            "nginx.ingress.kubernetes.io/auth-signin" = "https://$host/oauth2/start?rd=$escaped_request_uri"
          }
        )
        tls      = false
        extraTls = [{ hosts = [var.argocd_domain], secretName = "${var.argocd_domain}-tls-certs" }]
      }
    }
    repoServer = merge(
      local.argocd_sops_role_arn == "" ? {} : {
        serviceAccount = { annotations = { "eks.amazonaws.com/role-arn" = local.argocd_sops_role_arn } }
      },
      {
        env = concat(
          [
            { name = "ARGOCD_EXEC_TIMEOUT", value = "10m" },
            # helm-secrets for Helm sources (digit-lts pattern); sops uses the IRSA role / age key
            { name = "HELM_PLUGINS", value = "/gitops-tools/helm-plugins/" },
            { name = "HELM_SECRETS_SOPS_PATH", value = "/gitops-tools/sops" },
            { name = "HELM_SECRETS_BACKEND", value = "sops" },
            { name = "HELM_SECRETS_VALUES_ALLOW_SYMLINKS", value = "false" },
            { name = "HELM_SECRETS_VALUES_ALLOW_ABSOLUTE_PATH", value = "true" },
            { name = "HELM_SECRETS_VALUES_ALLOW_PATH_TRAVERSAL", value = "true" },
            { name = "HELM_SECRETS_WRAPPER_ENABLED", value = "true" },
            { name = "HELM_SECRETS_DECRYPT_SECRETS_IN_TMP_DIR", value = "true" },
            { name = "HELM_SECRETS_HELM_PATH", value = "/usr/local/bin/helm" },
            { name = "AWS_REGION", value = data.aws_region.current.region },
          ],
          local.argocd_age ? [{ name = "SOPS_AGE_KEY_FILE", value = "/home/argocd/sops-age/keys.txt" }] : []
        )
        # sops + helm-secrets for the repo-server (versions as on digit-lts)
        initContainers = [{
          name            = "download-tools"
          image           = "alpine:3.20"
          imagePullPolicy = "IfNotPresent"
          command         = ["sh", "-euc"]
          env = [
            { name = "HELM_SECRETS_VERSION", value = var.argocd_helm_secrets_version },
            { name = "SOPS_VERSION", value = var.argocd_sops_version },
            { name = "HELM_PLUGINS", value = "/gitops-tools/helm-plugins/" },
            { name = "HELM_SECRETS_SOPS_PATH", value = "/gitops-tools/sops" },
          ]
          args         = [file("${path.module}/files/argocd-download-tools.sh")]
          volumeMounts = [{ mountPath = "/gitops-tools", name = "gitops-tools" }]
        }]
        volumeMounts = concat(
          [
            { mountPath = "/gitops-tools", name = "gitops-tools" },
            { mountPath = "/usr/local/sbin/helm", subPath = "helm", name = "gitops-tools" },
          ],
          local.argocd_age ? [{ mountPath = "/home/argocd/sops-age", name = "sops-age", readOnly = true }] : []
        )
        volumes = concat(
          [
            { name = "gitops-tools", emptyDir = {} },
            { name = "cmp-tmp", emptyDir = {} },
            { name = "digit-saas-helmfile-plugin", configMap = { name = "argocd-cmp-cm" } },
          ],
          local.argocd_age ? [{ name = "sops-age", secret = { secretName = "sops-age" } }] : []
        )
        extraContainers = [{
          # the same tools a person deploys with: helmfile 1.x, helm, helm-diff, helm-secrets, sops
          name    = "digit-saas-helmfile"
          image   = "ghcr.io/helmfile/helmfile:v1.8.4"
          command = ["/var/run/argocd/argocd-cmp-server"]
          securityContext = {
            runAsNonRoot             = true
            runAsUser                = 999
            allowPrivilegeEscalation = false
            capabilities             = { drop = ["ALL"] }
          }
          env = concat(
            [{ name = "ARGOCD_EXEC_TIMEOUT", value = "10m" }],
            local.argocd_age ? [{ name = "SOPS_AGE_KEY_FILE", value = "/home/argocd/sops-age/keys.txt" }] : []
          )
          resources = {
            requests = { cpu = "200m", memory = "512Mi" }
            limits   = { memory = "2Gi" }
          }
          volumeMounts = concat(
            [
              { name = "var-files", mountPath = "/var/run/argocd" },
              { name = "plugins", mountPath = "/home/argocd/cmp-server/plugins" },
              { name = "digit-saas-helmfile-plugin", mountPath = "/home/argocd/cmp-server/config/plugin.yaml", subPath = "digit-saas-helmfile.yaml" },
              { name = "cmp-tmp", mountPath = "/tmp" },
            ],
            local.argocd_age ? [{ name = "sops-age", mountPath = "/home/argocd/sops-age", readOnly = true }] : []
          )
        }]
      }
    )
  }
}

resource "kubernetes_namespace" "argocd" {
  count = var.enable_argocd ? 1 : 0
  metadata {
    name = "argocd"
  }
  depends_on = [module.eks_managed_node_group]
}

# age key that encrypts the secrets file (when not, or not only, the KMS key from sops.tf).
resource "kubernetes_secret" "argocd_sops_age" {
  count = var.enable_argocd && local.argocd_age ? 1 : 0
  metadata {
    name      = "sops-age"
    namespace = kubernetes_namespace.argocd[0].metadata[0].name
  }
  data = {
    "keys.txt" = var.argocd_sops_age_key
  }
}

resource "helm_release" "argocd" {
  count      = var.enable_argocd ? 1 : 0
  name       = "argo-cd"
  namespace  = kubernetes_namespace.argocd[0].metadata[0].name
  repository = "https://helm.digit.org/digit3/backbone"
  chart      = "argo-cd"
  version    = var.argocd_chart_version
  wait       = true
  timeout    = 900
  values     = [yamlencode(local.argocd_values)]
  depends_on = [kubernetes_secret.argocd_sops_age, module.sops_argocd_irsa]
}
