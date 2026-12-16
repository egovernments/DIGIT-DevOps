output "gke_cluster" {
  value     = google_container_cluster.gke_cluster
  sensitive = true
}