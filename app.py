#!/usr/bin/env python3
import aws_cdk as cdk

from compliance_dashboard.stacks import CentralAggregationStack, ControlsStack, LoggingStack
from environments import logging_env, security_env, workload_envs, WORKLOAD_ACCOUNTS


CONFIG_BUCKET_NAME = f"{security_env.account}-centralised-config-logs-bucket"
workload_account_ids = [account_id for account_id, _ in WORKLOAD_ACCOUNTS]

app = cdk.App()

# Deploy Logging Stack to Logging Account
LoggingStack(
    app,
    "LoggingStack",
    env=logging_env,
    config_recorder_bucket_name=CONFIG_BUCKET_NAME,
)

CentralAggregationStack(
    app,
    "CentralAggregationStack",
    env=security_env,
    workload_accounts=workload_account_ids,
)

# Deploy Controls Stack to each Workload Account
for workload_env in workload_envs:
    ControlsStack(
        app,
        f"ControlsStack-{workload_env.account}-{workload_env.region}",
        env=workload_env,
        config_recorder_bucket_name=CONFIG_BUCKET_NAME,
        config_aggregation_account_id=security_env.account,
        config_aggregation_region=security_env.region,
    )

app.synth()
