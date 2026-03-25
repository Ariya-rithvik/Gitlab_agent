# AgentCore — Terraform Variables
# Copy this to terraform.tfvars and fill in your values

# Your Google Cloud project ID (e.g. "my-project-123456")
project_id = "YOUR_GCP_PROJECT_ID"

# GCP region for Firestore + Cloud Run + Vertex AI
region = "us-central1"

# Your GitLab project numeric ID
# Find it: GitLab → your repo → Settings → General → Project ID
gitlab_project_id = "YOUR_GITLAB_PROJECT_ID"

# Your GitLab namespace path (e.g. "gitlab-ai-hackathon/participants/yourname/agentcore")
gitlab_namespace = "YOUR_GITLAB_NAMESPACE"
