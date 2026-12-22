# Keep the state in S3. The bucket name contains the account number, so it is
# passed in when running "terraform init" instead of being written here.
terraform {
  backend "s3" {
    key          = "bootstrap/terraform.tfstate"
    region       = "eu-west-2"
    use_lockfile = true
  }
}
