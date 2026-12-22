# The login Airflow uses on a laptop. All it can do is take on an
# environment's Airflow role. Its access key is created with the AWS command
# line, not here, so that the secret never reaches Terraform's state.

resource "aws_iam_user" "local_runner" {
  name = "acme-dp-local-runner"
}

data "aws_iam_policy_document" "local_runner" {
  statement {
    actions   = ["sts:AssumeRole"]
    resources = [for env in local.envs : "arn:aws:iam::${local.account_id}:role/acme-dp-${env}-airflow"]
  }
}

resource "aws_iam_user_policy" "local_runner" {
  name   = "assume-airflow-roles"
  user   = aws_iam_user.local_runner.name
  policy = data.aws_iam_policy_document.local_runner.json
}
