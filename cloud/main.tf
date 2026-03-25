## AgentCore — Google Cloud Infrastructure
## Provisions: Firestore, Workload Identity (keyless GitLab auth), Vertex AI, Cloud Run
## Run: terraform init && terraform apply

terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

variable "project_id"       { type = string }
variable "region"            { type = string  default = "us-central1" }
variable "gitlab_project_id" { type = string  description = "Your GitLab project ID (numeric)" }
variable "gitlab_namespace"  { type = string  description = "gitlab.com/your-namespace/agentcore" }

provider "google" {
  project = var.project_id
  region  = var.region
}

# ── Enable APIs ───────────────────────────────────────────────────────────────

resource "google_project_service" "apis" {
  for_each = toset([
    "firestore.googleapis.com",
    "aiplatform.googleapis.com",
    "run.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "sts.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}

# ── Firestore ─────────────────────────────────────────────────────────────────

resource "google_firestore_database" "agentcore" {
  name        = "agentcore"
  location_id = var.region
  type        = "FIRESTORE_NATIVE"
  depends_on  = [google_project_service.apis]
}

# Composite index for Oracle search (file_path + indexed_at)
resource "google_firestore_index" "oracle_files" {
  database   = google_firestore_database.agentcore.name
  collection = "oracle_index"
  fields {
    field_path = "project_id"
    order      = "ASCENDING"
  }
  fields {
    field_path = "indexed_at"
    order      = "DESCENDING"
  }
}

# Vector index for Oracle semantic search
resource "google_firestore_index" "oracle_vectors" {
  database   = google_firestore_database.agentcore.name
  collection = "oracle_functions"
  fields {
    field_path   = "embedding"
    vector_config {
      dimension         = 768
      flat {}
    }
  }
}

# Index for Ledger checkpoint queries
resource "google_firestore_index" "ledger_checkpoints" {
  database   = google_firestore_database.agentcore.name
  collection = "checkpoints"
  fields {
    field_path = "session_id"
    order      = "ASCENDING"
  }
  fields {
    field_path = "created_at"
    order      = "DESCENDING"
  }
}

# ── Service Account for AgentCore ─────────────────────────────────────────────

resource "google_service_account" "agentcore" {
  account_id   = "agentcore-sa"
  display_name = "AgentCore Service Account"
}

resource "google_project_iam_member" "agentcore_firestore" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.agentcore.email}"
}

resource "google_project_iam_member" "agentcore_vertex" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.agentcore.email}"
}

resource "google_project_iam_member" "agentcore_run" {
  project = var.project_id
  role    = "roles/run.invoker"
  member  = "serviceAccount:${google_service_account.agentcore.email}"
}

# ── Workload Identity Federation (keyless GitLab → GCP auth) ─────────────────
# No service account JSON keys. GitLab CI gets short-lived GCP credentials
# via OIDC token exchange. This is the secure, modern way.

resource "google_iam_workload_identity_pool" "gitlab" {
  workload_identity_pool_id = "gitlab-pool"
  display_name              = "GitLab CI Pool"
  description               = "Keyless auth for GitLab CI pipelines"
}

resource "google_iam_workload_identity_pool_provider" "gitlab" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.gitlab.workload_identity_pool_id
  workload_identity_pool_provider_id = "gitlab-provider"
  display_name                       = "GitLab OIDC Provider"

  oidc {
    issuer_uri = "https://gitlab.com"
  }

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.project_id" = "assertion.project_id"
    "attribute.ref"        = "assertion.ref"
    "attribute.ref_type"   = "assertion.ref_type"
  }

  # Only allow tokens from the specific GitLab project
  attribute_condition = "attribute.project_id == \"${var.gitlab_project_id}\""
}

resource "google_service_account_iam_binding" "gitlab_wif" {
  service_account_id = google_service_account.agentcore.name
  role               = "roles/iam.workloadIdentityUser"
  members = [
    "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.gitlab.name}/attribute.project_id/${var.gitlab_project_id}"
  ]
}

# ── Cloud Run — Oracle Indexer ────────────────────────────────────────────────
# Triggered by GitLab push webhook to re-index changed files.

resource "google_cloud_run_v2_service" "oracle_indexer" {
  name     = "agentcore-oracle-indexer"
  location = var.region

  template {
    service_account = google_service_account.agentcore.email

    containers {
      image = "gcr.io/${var.project_id}/agentcore-oracle:latest"

      env {
        name  = "GCP_PROJECT_ID"
        value = var.project_id
      }
      env {
        name  = "FIRESTORE_DATABASE"
        value = "agentcore"
      }
      env {
        name  = "VERTEX_LOCATION"
        value = var.region
      }

      resources {
        limits = {
          cpu    = "2"
          memory = "2Gi"
        }
      }
    }

    scaling {
      min_instance_count = 0
      max_instance_count = 5
    }
  }

  depends_on = [google_project_service.apis]
}

# Allow unauthenticated invocations from GitLab webhooks
resource "google_cloud_run_service_iam_member" "oracle_public" {
  location = var.region
  service  = google_cloud_run_v2_service.oracle_indexer.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# ── Outputs ───────────────────────────────────────────────────────────────────

output "workload_identity_provider" {
  value = google_iam_workload_identity_pool_provider.gitlab.name
  description = "Set this as GCP_WORKLOAD_IDENTITY_PROVIDER in GitLab CI/CD variables"
}

output "service_account_email" {
  value = google_service_account.agentcore.email
  description = "Set this as GCP_SERVICE_ACCOUNT in GitLab CI/CD variables"
}

output "oracle_indexer_url" {
  value = google_cloud_run_v2_service.oracle_indexer.uri
  description = "Set this as Oracle indexer webhook URL in GitLab project settings"
}

output "firestore_database" {
  value = google_firestore_database.agentcore.name
}
