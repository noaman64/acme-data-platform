"""AWS runs this whenever a till file arrives in the inbox."""

import logging
import os
from typing import Any
from urllib.parse import unquote_plus

import boto3

from acme_ingestion import alerts
from acme_ingestion.core.logs import set_up_logging
from acme_ingestion.core.manifest import make_run_id
from acme_ingestion.core.raw_writer import RawWriter
from acme_ingestion.sources import epos

log = logging.getLogger(__name__)


def handler(event: dict[str, Any], context: object) -> None:
    """If this fails, AWS tries twice more and then sends an alert."""
    set_up_logging()
    s3 = boto3.client("s3")
    for record in event["Records"]:
        bucket = record["s3"]["bucket"]["name"]
        # S3 writes names the way web addresses do, such as + for a space.
        key = unquote_plus(record["s3"]["object"]["key"])
        writer = RawWriter(s3, bucket, code_version=os.environ["CODE_VERSION"])
        try:
            epos.accept_file(s3, bucket, key, writer, make_run_id())
        except epos.RejectedFileError as error:
            # Trying again would not help, so tell someone instead of failing.
            log.warning("file rejected", extra={"key": key, "reason": str(error)})
            subject, message = alerts.compose(
                os.environ["ACME_ENV"], "Till file rejected", {"File": key, "Reason": str(error)}
            )
            boto3.client("sns").publish(
                TopicArn=os.environ["ALERTS_TOPIC_ARN"], Subject=subject, Message=message
            )
