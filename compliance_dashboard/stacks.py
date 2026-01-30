from aws_cdk import (
    Environment,
    Stack,
    aws_config,
    aws_iam,
    aws_s3,
)
from constructs import Construct


class LoggingStack(Stack):
    """
    Deploys a centralised logging S3 bucket with appropriate
    bucket policies and lifecycle rules.
    
    This stack should be deployed to the centralised logging account.
    """
    def __init__(
            self,
            scope: Construct,
            construct_id: str,
            env: Environment,
            config_recorder_bucket_name: str,
            **kwargs
        ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # S3 Bucket for centralised Config logging defined here
        # with appropriate bucket policies and lifecycle rules.
        config_log_bucket =aws_s3.Bucket(
            self,
            "ConfigLogBucket",
            bucket_name=config_recorder_bucket_name,
        )

        # Bucket Policy to allow workload accounts to write logs to the bucket using Service linked role
        config_log_bucket.add_to_resource_policy(
            aws_iam.PolicyStatement(
                sid="AllowConfigServiceRoleAccess",
                actions=[
                    "s3:GetBucketAcl",
                    "s3:ListBucket",
                ],
                principals=[
                    aws_iam.ServicePrincipal("config.amazonaws.com"),
                ],
                effect=aws_iam.Effect.ALLOW,
                resources=[config_log_bucket.bucket_arn],
            )
        )
        config_log_bucket.add_to_resource_policy(
            aws_iam.PolicyStatement(
                sid="AllowPutObjectFromWorkloadAccounts",
                actions=[
                    "s3:PutObject",
                ],
                principals=[
                    aws_iam.ServicePrincipal("config.amazonaws.com"),
                ],
                effect=aws_iam.Effect.ALLOW,
                resources=[f"{config_log_bucket.bucket_arn}/*"],
            )
        )

class CentralAggregationStack(Stack):
    """
    Deploys resources to the security account for aggregating and visualising controls
    """
    def __init__(self, scope: Construct, construct_id: str, workload_accounts: list[str] = None, env: Environment = None, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # If a list of accounts is provided, use it; otherwise, aggregate from the whole Organization
        if workload_accounts:
            aws_config.CfnConfigurationAggregator(
                self,
                "ConfigAggregator",
                configuration_aggregator_name="CentralAggregator",
                account_aggregation_sources=[
                    aws_config.CfnConfigurationAggregator.AccountAggregationSourceProperty(
                        account_ids=workload_accounts,
                        all_aws_regions=True,
                    )
                ],
            )
        else:
            aws_config.CfnConfigurationAggregator(
                self,
                "ConfigAggregator",
                configuration_aggregator_name="CentralAggregator",
                organization_aggregation_source=aws_config.CfnConfigurationAggregator.OrganizationAggregationSourceProperty(
                    all_aws_regions=True,
                    role_arn=f"arn:aws:iam::{self.account}:role/aws-service-role/config.amazonaws.com/AWSServiceRoleForConfig",
                )
            )


class ControlsStack(Stack):
    """
    Deploys AWS Config recorder and rules to manage
    * Encryption at rest
    * MFA enforcement
    * Centralised logging

    Deployed to each workload member account.
    """
    def __init__(
            self,
            scope: Construct,
            construct_id: str,
            config_recorder_bucket_name: str,
            config_aggregation_account_id: str,
            config_aggregation_region: str,
            **kwargs,
        ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        config_role_policy = aws_iam.PolicyDocument(
            statements=[
                aws_iam.PolicyStatement(
                    actions=[
                        "s3:PutObject",
                    ],
                    resources=[f"arn:aws:s3:::{config_recorder_bucket_name}/*"],
                    effect=aws_iam.Effect.ALLOW,
                ),
                aws_iam.PolicyStatement(
                    actions=[
                        "config:Put*",
                        "config:BatchPut*",
                    ],
                    resources=["*"],
                    effect=aws_iam.Effect.ALLOW,
                ),
            ]
        )
        config_role = aws_iam.Role(
            self,
            "ConfigServiceRole",
            assumed_by=aws_iam.ServicePrincipal("config.amazonaws.com"),
            inline_policies={
                "ConfigS3BucketAccess": config_role_policy
            },
            managed_policies=[
                aws_iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWS_ConfigRole"),
            ],
        )

        configuration_recorder = aws_config.CfnConfigurationRecorder(
            self,
            "ConfigRecorder",
            name="default",
            role_arn=config_role.role_arn,
            recording_group=aws_config.CfnConfigurationRecorder.RecordingGroupProperty(
                all_supported=False,
                recording_strategy=aws_config.CfnConfigurationRecorder.RecordingStrategyProperty(
                    use_only="INCLUSION_BY_RESOURCE_TYPES"
                ),
                resource_types=[
                    "AWS::DynamoDB::Table",
                    "AWS::IAM::User",
                    "AWS::EC2::Instance",
                    "AWS::EC2::Volume",
                    "AWS::S3::Bucket",
                    "AWS::RDS::DBInstance",
                ]
            ),
            recording_mode=aws_config.CfnConfigurationRecorder.RecordingModeProperty(
                recording_frequency="CONTINUOUS",
            ),
        )

        config_delivery_channel = aws_config.CfnDeliveryChannel(
            self,
            "ConfigDeliveryChannel",
            name="default",
            s3_bucket_name=config_recorder_bucket_name,
            config_snapshot_delivery_properties=aws_config.CfnDeliveryChannel.ConfigSnapshotDeliveryPropertiesProperty(
                delivery_frequency="One_Hour",
            ),
        )

        # Note that if we have an AWS Organization we do not need to set up aggregation authorizations in each account.
        # Instead we can delegate from the management account.
        aws_config.CfnAggregationAuthorization(
            self,
            "AggregationAuthorization", 
            authorized_account_id=config_aggregation_account_id,  
            authorized_aws_region=config_aggregation_region
        )

        # AWS Config Rules
        aws_config_rules = [
            # Encryption-at-Rest Rules
            aws_config.ManagedRule(
                self,
                "EBSEncryptedVolumes",
                identifier=aws_config.ManagedRuleIdentifiers.EBS_ENCRYPTED_VOLUMES,
            ),
            aws_config.ManagedRule(
                self,
                "S3BucketServerSideEncryptionEnabled",
                identifier=aws_config.ManagedRuleIdentifiers.S3_BUCKET_SERVER_SIDE_ENCRYPTION_ENABLED
            ),
            aws_config.ManagedRule(
                self,
                "RDSStorageEncrypted",
                identifier=aws_config.ManagedRuleIdentifiers.RDS_STORAGE_ENCRYPTED
            ),
            aws_config.ManagedRule(
                self,
                "DynamoDBTableEncryptionEnabled",
                identifier=aws_config.ManagedRuleIdentifiers.DYNAMODB_TABLE_ENCRYPTION_ENABLED
            ),
            # MFA Enforcement Rules
            aws_config.ManagedRule(
                self,
                "IAMUserMFAEnabled",
                identifier=aws_config.ManagedRuleIdentifiers.IAM_USER_MFA_ENABLED
            ),
            aws_config.ManagedRule(
                self,
                "ConsoleUserMFAEnabled",
                identifier=aws_config.ManagedRuleIdentifiers.MFA_ENABLED_FOR_IAM_CONSOLE_ACCESS
            ),
            aws_config.ManagedRule(
                self,
                "RootAccountHardwareMFAEnabled",
                identifier=aws_config.ManagedRuleIdentifiers.ROOT_ACCOUNT_HARDWARE_MFA_ENABLED
            ),
            # Centralised Logging Rules
            # TODO add rules for Cloudtrail logs.
        ]
        for rule in aws_config_rules:
            rule.node.add_dependency(configuration_recorder)
            rule.node.add_dependency(config_delivery_channel)
