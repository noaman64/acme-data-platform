# Infrastructure

Terraform code that creates the AWS resources for the dev, uat and prod environments.

- `bootstrap/`: the one-off foundation, applied by hand.
- `modules/`: building blocks that the other folders share.

## How to run

Sign in with `aws login`, then preview the foundation. This changes nothing:

```bash
cd infra/bootstrap
terraform init
terraform plan
```

## How to test

```bash
terraform fmt -check -recursive infra
trivy config infra
```
