# Deferred infrastructure

No Terraform resources or remote state are configured. Phase 13 needs an approved region, account, expected spend, teardown time and least-privilege review. Plan ECR, Fargate, S3, CloudWatch, IAM and ALB only after locally verified adapters and workload isolation. Never store account credentials or state in Git.
