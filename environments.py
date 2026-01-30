import os
import aws_cdk

# Example workload account IDs and regions. Modify as needed.
WORKLOAD_ACCOUNTS = [
    (os.getenv("EXAMPLE_WORKLOAD_ACCOUNT_ID"), os.getenv("EXAMPLE_WORKLOAD_ACCOUNT_REGION")),
    # ("123456789012", "eu-west-2"),  # Example static entry
]
try:
    security_account_id = os.environ["SECURITY_ACCOUNT_ID"]
    logging_account_id = os.environ["LOGGING_ACCOUNT_ID"]
except KeyError as exc:
    raise Exception("Please set the SECURITY_ACCOUNT_ID, LOGGING_ACCOUNT_ID") from exc

security_env = aws_cdk.Environment(account=security_account_id, region=os.getenv("SECURITY_ACCOUNT_REGION", "eu-west-2"))
logging_env = aws_cdk.Environment(account=logging_account_id, region=os.getenv("LOGGING_ACCOUNT_REGION", "eu-west-2"))
workload_envs = [
    aws_cdk.Environment(account=account_id, region=region)
    for account_id, region in WORKLOAD_ACCOUNTS if account_id and region
]
