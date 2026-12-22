# Replace the Airflow access key

Airflow on a laptop logs in to AWS as the user `acme-dp-local-runner`. Its access key is the only permanent key in the project. Replace it every 90 days, or straight away if it may have leaked.

The key is in `~/.aws-acme-airflow/credentials`, outside the repository.

## If it may have leaked

Switch it off first, then follow the steps below:

```bash
aws iam list-access-keys --user-name acme-dp-local-runner
aws iam update-access-key --user-name acme-dp-local-runner --access-key-id OLD_KEY_ID --status Inactive
```

## Steps

1. Sign in with `aws login`.
2. Create a second key. This prints the secret, so don't share your screen:

   ```bash
   aws iam create-access-key --user-name acme-dp-local-runner
   ```

3. Put the new key ID and secret in `~/.aws-acme-airflow/credentials`, in place of the old ones.
4. Check that it works. It should print a name ending in `acme-dp-local-runner`:

   ```bash
   AWS_SHARED_CREDENTIALS_FILE=~/.aws-acme-airflow/credentials \
   AWS_CONFIG_FILE=~/.aws-acme-airflow/config \
   aws sts get-caller-identity --profile acme-local-runner
   ```

5. Restart Airflow if it is running.
6. Delete the old key:

   ```bash
   aws iam delete-access-key --user-name acme-dp-local-runner --access-key-id OLD_KEY_ID
   ```
