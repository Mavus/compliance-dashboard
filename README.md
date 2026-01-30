# Control Validation and Dashboard

This is a reference solution for implementing and evidencing verifiable controls in AWS.

## Controls Analysis

### Encryption at rest for all cloud workloads
Data at rest refers to any data persisted in non-volatile storage for any duration in a workload. This might include block storage, object storage, databases, logs, and any other storage medium where data is kept. AWS recommends encryption at rest as a complement to identity or network based access controls and all AWS services offer the ability to encrypt data at rest. This can be typically be done one of two ways
* AWS KMS integrates with many services, giving you options to decide how tightly data needs to be restricted and whether to use customer-managed or AWS-managed keys.
* Additionally some services like S3 or DynamoDB offer fully managed server-side encryption by default at no cost or performance impact.

One challenge here is to first identify all AWS Services used that persist data. To do this will could look at a combination of:
* Billing data (services that persist data will have an ongoing usage charge),
* IAM policies (services that persist data will have IAM roles or users that can access them)
* Cloudtrail logs (services that persist data will have events in the Cloudtrail logs)
The reason for checking multiple logs sources is because some data-layer calls will not appear in every log source, for example RDS connections will not necessarily appear in IAM or Cloudtrail but only in billing data.

### MFA Enforcement
Console sign-ins to AWS can present a risk when not configured with MFA (multi-factor authentication) methods, especially if credentials are leaked or easily guessed. There are multiple ways for human identities to sign in to AWS, but best practice is to centralise your identity provider using AWS Identity Center and federated SSO. However this will shift the responsibility of verifying and enforcing MFA for most users from AWS to the identity provider, for example Microsoft EntraID. Even if federated identity is used, each AWS account will still have a root account, these should be secured with MFA and represent a critical risk as root possesses the most privileged access. Best practice for root account MFA is to use hardware MFA devices, such as Yubico FIDO security keys, for additional security.

Because of federated access we will consider this control partially verifiable. If IAM users or IAM Identity Centre directory are exclusively used it would be fully verifiable.

### Centralised Logging
AWS workloads can generate a wide variety of log types. Of the controls this is the hardest to verify due to this diversity. However we can identify some key log types and create a centralised Log Archive account within our AWS Organization automate the collection of these log types. For example we can use AWS Security Lake which automates the collection of various security log types like Cloutrail or VPC flow logs.

For application workload logs we may choose a centralised logging stack like Opensearch, Grafana or Cloudwatch Logs but it is very difficult to verify or audit that it is used exclusively by workloads and logs are not persisted elsewhere such as S3.

## Control Verifiability Matrix

| ID | Requirement Description | Verifiable | Data Sources | Limitations |
| -- | -- | -- | -- | -- |
| REQ-1  | Encryption at rest for all cloud workloads | Fully | KMS, EC2, EBS, S3, RDS, DynamoDB, +More | We must first know which AWS services that persist data are in use. Application-level client-side encryption is hard to evidence and if used, should be in addition to server-side encryption. |
| REQ-2  | MFA Enforcement | Partially | IAM, IAM Identity Center | If federated identity is used eg. Microsoft Entra ID, MFA will have to be verified outside of AWS.
| REQ-3  | Centralised Logging | Partially | Cloudtrail, Cloudwatch Logs, WAF, ALB, Route53, VPC | It is difficult to completely verify the absence of non-centralised logs. We can ensure that critical security log types are centralised, and that centralised logging stacks for application workloads are easy to adopt and use, and adoption is measured.

## Automation Proposal
To automate the verification and reporting of these controls we will deploy an AWS Config recorder to our workload account with rules to evaluate the compliance of resources. AWS Config will also have a delivery channel with an S3 Bucket in a dedicated central logging account. Managing this multi-account architecture will be done with a python based AWS CDK app that deploys Cloudformation stacks into the relevant accounts. This will allow us to scale the solution across multiple accounts and regions in the future and gradually add more controls. While suitable for controls REQ-1 and REQ-2. AWS Config will not easily allow us to verify centralised logging is used. For this control we may wish to add a custom AWS Config rule, using a Lambda function to verify logs are present in an approved, centralised solution.

## Detective Controls
The following Managed AWS Config rules will be deployed that will evaluate configuration changes and report noncompliance. These can be seen in the `ControlsStack` class in our CDK codebase.
* EBS_ENCRYPTED_VOLUMES: Check encryption for EBS volumes attached to EC2 instances
* RDS_STORAGE_ENCRYPTED: Disallow RDS database instances without storage encryption
* S3_BUCKET_SERVER_SIDE_ENCRYPTION_ENABLED: Checks if S3 buckets have default encryption enabled or have bucket policies that explicitly deny put-object requests without server side encryption using AES-256 or AWS KMS
* DYNAMODB_TABLE_ENCRYPTION_ENABLED: Checks whether the Amazon DynamoDB tables are encrypted and checks their status
* IAM_USER_MFA_ENABLED: Disallow console access to IAM users without MFA
* MFA_ENABLED_FOR_IAM_CONSOLE_ACCESS: Checks if AWS multi-factor authentication (MFA) is enabled for all AWS Identity and Access Management (IAM) users that use a console password.

## Preventative Controls
In addition to AWS Config's detective controls, there are also some controls we can deploy to prevent resources deviating from our defined controls in the first place. One option here are Service Control Policies (SCPs) which can be attached to an Organization or Organization Unit to deny certain IAM actions at the Org level, overriding more permissive local IAM policies.

### Encryption at Rest
To enable EBS encryption by default for a specific region we can run:
```bash
aws ec2 get-ebs-encryption-by-default --region region
```
or for all regions.
```bash
for region in $(aws ec2 describe-regions --region us-east-1 --query "Regions[*].[RegionName]" --output text);
do
   default=$(aws ec2 get-ebs-encryption-by-default --region $region --query "{Encryption_By_Default:EbsEncryptionByDefault}" --output text);
   kms_key=$(aws ec2 get-ebs-default-kms-key-id --region $region | jq '.KmsKeyId');
   echo -e "$region \t $default \t\t $kms_key";
done
```


### MFA Enforcement
If we are using IAM Identity Center, either with a local directory or federated to an identity provider, we can prevent IAM users from being granted console access with the following SCP.
```json
{
 "Version": "2012-10-17",
 "Statement": [
   {
     "Sid": "BlockCreateNewLoginProfile",
     "Effect": "Deny",
     "Action": [
       "iam:CreateLoginProfile",
     ],
     "Resource": "*",
   }
 ]
}
```
If we have many existing console users, we can make this even stricter by denying IAM actions other than setting up MFA, when not enabled. This will force users to configure MFA after signing into the console:
```json
{
   "Sid": "BlockMostAccessUnlessSignedInWithMFA",
   "Effect": "Deny",
   "NotAction":
   [
       "iam:CreateVirtualMFADevice",
       "iam:DeleteVirtualMFADevice",
       "iam:ListVirtualMFADevices",
       "iam:EnableMFADevice",
       "iam:ResyncMFADevice",
       "iam:ListAccountAliases",
       "iam:ListUsers",
       "iam:ListSSHPublicKeys",
       "iam:ListAccessKeys",
       "iam:ListServiceSpecificCredentials",
       "iam:ListMFADevices",
       "iam:GetAccountSummary",
       "sts:GetSessionToken"
   ],
   "Resource": "*",
   "Condition":
   {
       "BoolIfExists":
       {
           "aws:MultiFactorAuthPresent": "false",
           "aws:ViaAWSService": "false"
       }
   }
}
```

### Centralised Logging
We can proactively deploy AWS Security Lake which will allow us to centralise security logs from all our AWS accounts and regions, collecting the following log type:
* AWS CloudTrail events
* AWS EKS audit logs
* Route53 resolver query logs
* Security Hub findings
* VPC flow logs
* WAF logs

Because Security Lake is enabled at the Organization level. It cannot be disabled from member accounts.

## Remediation Approach
For some controls like encryption, we can safely remediate resources without resource owners needing to intervene. This can be done with either automatically or manually triggered from AWS Config using Systems Manager Automations such as:
* AWSConfigRemediation-EnableEbsEncryptionByDefault
* AWSConfigRemediation-EnableEncryptionOnDynamoDbTable
* AWS-EnableS3BucketEncryption

For MFA enforcement, we cannot automatically remediate, as only the user will have access to their MFA method, but through either the SCP shown above or through a policy we attach to an IAM user, we can deny all actions until MFA is enabled. However this might be considered unsafe, as preventing an IAM User from performing certain actions could break workloads.

For centralised logging, with log sources covered by Security Lake, all new resources will automatically be captured. However if we identify other resources like logging S3 buckets that should be centralised, we can build additional automation to enable replication of S3 buckets to a central account.

## Dashboard
The CDK code in this repository will deploy an AWS Config Aggregator to the central security account. As a starting point this actually gives us quite a reasonable dashboard out of the box.

This provides a dashboard of our resources as well as an inventory view that lets you filter by: resource type, AWS Region, account ID, tags, EBS volume encryption, or EBS volume usage, etc.

### Inventory Dashboard
![AWS Config Aggregator inventory dashboard](docs/assets/config_aggregator_inventory1.png)
![AWS Config Aggregator inventory dashboard cont.](docs/assets/config_aggregator_inventory2.png)

### Resource Viewer
![AWS Config Aggregator Resources](docs/assets/config_aggregator_resources1.png)

### Compliance Dashboard
> Unfortunately after deploying this, data had not yet propagated so it appears blank currently.

![AWS Config Aggregator compliance dashboard](docs/assets/config_compliance_dashboard1.png)
![AWS Config Aggregator compliance dashboard cont.](docs/assets/config_compliance_dashboard2.png)

However, these dashboards are limited because they only display the current resources and compliance, and cannot track historical trends. To solve this we will make use of our S3 delivery channel, which includes daily snapshots of our compliance status. From our structured data in S3 we can create our own custom dashboard using Amazon Athena and Quicksight as a BI platform. This will allow us to build a dashboard based on the needs of our stakeholders and track our status over time.

### Quicksight Dashboard Concept
The first page shows a high-level overview of compliance by resource and rule, as well as a trend over time. We can calculate percentages using metric math. eg. `(CompliantResources / (CompliantResources + NonCompliantResources)) * 100`. With daily snapshots we can also graph a time series showing how compliance is changing over time. This is useful to spot spikes or deviations as well as track progress towards a target deadline.

![Dashboard tab 1 sketch](docs/assets/dashboard_tab1.png)

The second page lets us drill down into resources. This improves upon the default AWS Config console by allowing us to surface resource properties, such as KMS encryption key, or filter by custom tags.

![Dashboard tab 2 sketch](docs/assets/dashboard_tab2.png)

The third page is an account and region level summary. This allows us to identify particular accounts or workloads that are struggling with compliance. As with any other dataset we can choose to model this as a time-series graph if it would be beneficial.

![Dashboard tab 3 sketch](docs/assets/dashboard_tab3.png)

Another benefit of a custom dashboard is the ability to introduce an exception tag with an expiry timestamp. We can modify our Athena SQL queries to only return resources without an exception tag, or that have one with an expiry date in the past. We can even display percentages as a total of three possible states: COMPLIANT, NON_COMPLIANT, RISK_ACCEPTED (or some other state)

## Deployment
To deploy this solution you will first need to install the AWS CDK CLI and set up a Python environment.
```bash
npm install aws-cdk
```
Before deploying any Cloudformation stacks you will need to set some environmental variables. Create a `.env` file with the following contents replaced with real account IDs and regions
```bash
export SECURITY_ACCOUNT_ID="<SECURITY ACCOUNT ID>"
export LOGGING_ACCOUNT_ID="<LOGGING ACCOUNT ID>"
export EXAMPLE_WORKLOAD_ACCOUNT_ID="<WORKLOAD ACCOUNT ID>"
export EXAMPLE_WORKLOAD_ACCOUNT_REGION="<AWS REGION>"
```
Then run `source .env` to load these variables into your shell.

This project uses `uv` for package management. When executing commands with `uv run` it will ensure that the project environment is up-to-date before running the given command.

To test all Cloudformation templates can be synthesised, run
```bash
uv run cdk synth
```

For each next deployment step, make sure you have valid credentials for the AWS account set, eg. by running `aws login` before deployment.
1. Deploy Log Audit account resources
```bash
uv run cdk deploy LoggingStack
```
2. Deploy Security account resources
```bash
uv run cdk deploy CentralAggregationStack
```
3. Deploy workload account resources
```bash
uv run cdk deploy ControlsStack-$ACCOUNT_ID-$AWS_REGION
```
After running these commands you can sign in and view your resources in the AWS Console

## Architecture Overview
The architecture for this solution divides resources between a number of 'workload' accounts, which need only an AWS Config configuration recorder, delivery channel and AWS Config managed rules deployed. When scaling this solution to a larger number of workload accounts, we can use Cloudformation Stacksets to automatically deploy these resources as soon as an account is created.
![Architecture](docs/assets/architecture.png)

## Trade-offs / Assumptions
Although this solution does separate resources between accounts with different purposes there are some assumptions and simplifications made that I would change to scale this to production.

First I would enable AWS Organizations, and delegate a security account as the administrator of AWS Security Hub and AWS Config, and delegate a log archive account as the administrator of CloudTrail and Security Lake. This would simplify the permissions management required to centralise various data sources across the Organization. We can also make use of SCPs to introduce powerful central preventative controls that cannot be removed from Org member accounts.

I have also made some assumptions about logging. Security logs can be quite voluminous and costly when enabled widely. For each log source we should evaluate what requirement we are trying to meet and set a logging and retention policy that supports this.

I have also tried to stay within one stack I am familiar with, however AWS Config does skew towards detective controls for resources deployed by any method in any account, even those that exist before the controls are devised. Ideally we would pair these controls with Infrastructure-as-Code scanning tools that can be run before resources are deployed. These work well when the whole organisation uses a shared deployment method such as Cloudformation or Terraform. This is important because the best time to catch misconfigurations is shifted left as early in the development process as possible. A tool like [CloudFormation Guard](https://github.com/aws-cloudformation/cloudformation-guard) would be useful here to define policies. Our EBS Encryption policy, for example, would look like this:
```
AWS::EC2::Volume {
   Properties {
       Encrypted == true
   }
}
```

Rather than manage the deployment of individual rules to workload accounts. I would bundle controls in a Conformance Pack, or if suitable use one of Security Hub's security standards, a set of requirements that's based on regulatory frameworks or industry best practices. Security Hub will automatically manage AWS Config rules on your behalf when you enable a security standard. Alternatively we can create a Conformance Pack template that we manage centrally and deploy this to individual accounts, this is also helpful for grouping controls by topic or compliance framework. A template for the rules in this project would look like this:

```yaml
Resources:
   EBSEncryptedVolumes:
       Properties:
           ConfigRuleName: ebs-encrypted-volumes
           Source:
               Owner: AWS
               SourceIdentifier: EBS_ENCRYPTED_VOLUMES
       Type: "AWS::Config::ConfigRule"
   RDSEncryptedStorage:
       Properties:
           ConfigRuleName: rds-storage-encrypted
           Source:
               Owner: AWS
               SourceIdentifier: RDS_STORAGE_ENCRYPTED
       Type: "AWS::Config::ConfigRule"
   S3BucketServerSideEncryptionEnabled:
       Properties:
           ConfigRuleName: s3-bucket-server-side-encryption-enabled
           Source:
               Owner: AWS
               SourceIdentifier: S3_BUCKET_SERVER_SIDE_ENCRYPTION_ENABLED
       Type: "AWS::Config::ConfigRule"
   DynamoDBTableEncryptionEnabled:
       Properties:
           ConfigRuleName: dynamodb-table-encryption-enabled
           Source:
               Owner: AWS
               SourceIdentifier: DYNAMODB_TABLE_ENCRYPTION_ENABLED
       Type: "AWS::Config::ConfigRule"
   IAMUserMFAEnabled:
       Properties:
           ConfigRuleName: iam-user-mfa-enabled
           Source:
               Owner: AWS
               SourceIdentifier: IAM_USER_MFA_ENABLED
       Type: "AWS::Config::ConfigRule"
   MFAEnabledForIAMConsoleAccess:
       Properties:
           ConfigRuleName: mfa-enabled-for-iam-console-access
           Source:
               Owner: AWS
               SourceIdentifier: MFA_ENABLED_FOR_IAM_CONSOLE_ACCESS
       Type: "AWS::Config::ConfigRule"
   RootAccountHardwareMFAEnabled:
       Properties:
           ConfigRuleName: root-account-hardware-mfa-enabled
           Source:
               Owner: AWS
               SourceIdentifier: ROOT_ACCOUNT_HARDWARE_MFA_ENABLED
       Type: "AWS::Config::ConfigRule"
```


Then we can replace the individual rule deployments in the workload accounts with a single Conformance Pack deployment.
```python
       conformance_pack = config.CfnConformancePack(
           self,
           "ControlsConformancePack",
           conformance_pack_name="ControlsConformancePack",
           template_s3_uri=f"s3://{BUCKET_NAME}/conformance-packs/controls-conformance-pack.yaml",
       )
```
This conveniently separates the definition of controls from their deployment code and allows for easier updates and auditing. We can also extend managed rules with custom ones using our own Lambda functions.

## AI Responsible Usage Declaration

This document and this architecture was created entirely by me based on AWS documentation and best practices. Python code was written in VS Code and used Copilot Inline suggestions to autocomplete fragments of code. No agentic, prompt-based or 'vibecoding' tools were used.
