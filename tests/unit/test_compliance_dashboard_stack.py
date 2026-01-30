import aws_cdk as core
import aws_cdk.assertions as assertions

from compliance_dashboard.stacks import LoggingStack

# Here we can write unit tests for our CDK stacks
def test_s3_bucket_created():
    app = core.App()
    stack = LoggingStack(
        app,
        "test-logging-stack",
        env=core.Environment(account="123456789012", region="eu-west-2"),
        config_recorder_bucket_name="test-config-logs-bucket",
        workload_accounts=["111111111111", "222222222222"],
    )
    template = assertions.Template.from_stack(stack)

    template.has_resource_properties("AWS::S3::Bucket", {
        "BucketName": "test-config-logs-bucket"
    })
