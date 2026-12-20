"""AgentCore Runtime for the agent: arm64 container from agent/Dockerfile + execution role."""

from aws_cdk import CfnOutput, Stack
from aws_cdk import aws_bedrockagentcore as agentcore
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_ssm as ssm
from constructs import Construct

from bundling import REPO_ROOT, asset_excludes
from shared import config
from shared.keys import BUCKET_ENV, TABLE_NAME_ENV

RUNTIME_NAME = "ppb_agent"  # [a-zA-Z][a-zA-Z0-9_]{0,47}


def foundation_model(profile_id: str) -> str:
    """us.amazon.nova-pro-v1:0 -> amazon.nova-pro-v1:0 (what the profile routes to)."""
    return (
        profile_id.split(".", 1)[1]
        if profile_id.startswith(("us.", "eu.", "apac."))
        else profile_id
    )


class AgentStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        table: dynamodb.ITable,
        bucket: s3.IBucket,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)
        region, account = self.region, self.account
        models = [config.EXTRACT_MODEL_ID_DEFAULT, config.PLAN_MODEL_ID_DEFAULT]

        image = ecr_assets.DockerImageAsset(
            self,
            "AgentImage",
            directory=str(REPO_ROOT),
            file="agent/Dockerfile",
            platform=ecr_assets.Platform.LINUX_ARM64,  # AgentCore Runtime runs arm64 only
            exclude=asset_excludes(["agent", "shared"]),
        )

        role = iam.Role(
            self,
            "RuntimeRole",
            description="Pahadi Plan B AgentCore Runtime execution role",
            assumed_by=iam.ServicePrincipal(
                "bedrock-agentcore.amazonaws.com",
                conditions={
                    "StringEquals": {"aws:SourceAccount": account},
                    "ArnLike": {"aws:SourceArn": f"arn:aws:bedrock-agentcore:{region}:{account}:*"},
                },
            ),
        )
        image.repository.grant_pull(role)
        table.grant_read_write_data(role)
        bucket.grant_read_write(role)
        role.add_to_policy(
            iam.PolicyStatement(
                sid="InvokeNova",
                actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                resources=[
                    f"arn:aws:bedrock:{region}:{account}:inference-profile/{m}" for m in models
                ]
                # a US profile routes to the model in any US region
                + [f"arn:aws:bedrock:*::foundation-model/{foundation_model(m)}" for m in models],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="ReadBotToken",
                actions=["secretsmanager:GetSecretValue"],
                resources=[
                    f"arn:aws:secretsmanager:{region}:{account}:secret:{config.TELEGRAM_TOKEN_SECRET}-*"
                ],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="AgentCoreBrowser",
                actions=[
                    "bedrock-agentcore:StartBrowserSession",
                    "bedrock-agentcore:StopBrowserSession",
                    "bedrock-agentcore:GetBrowserSession",
                    "bedrock-agentcore:ListBrowserSessions",
                    "bedrock-agentcore:UpdateBrowserStream",
                    "bedrock-agentcore:ConnectBrowserAutomationStream",
                ],
                resources=[
                    f"arn:aws:bedrock-agentcore:{region}:aws:browser/*",  # aws.browser.v1
                    f"arn:aws:bedrock-agentcore:{region}:{account}:browser/*",
                ],
            )
        )
        log_groups = f"arn:aws:logs:{region}:{account}:log-group:/aws/bedrock-agentcore/runtimes/*"
        role.add_to_policy(
            iam.PolicyStatement(
                sid="Logs",
                actions=[
                    "logs:CreateLogGroup",
                    "logs:CreateLogStream",
                    "logs:PutLogEvents",
                    "logs:DescribeLogStreams",
                ],
                resources=[log_groups, f"{log_groups}:*"],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="DescribeLogGroups",
                actions=["logs:DescribeLogGroups"],
                resources=[f"arn:aws:logs:{region}:{account}:log-group:*"],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="Observability",
                actions=[
                    "xray:PutTraceSegments",
                    "xray:PutTelemetryRecords",
                    "xray:GetSamplingRules",
                    "xray:GetSamplingTargets",
                    "cloudwatch:PutMetricData",
                ],
                resources=["*"],  # these actions take no resource ARNs
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="WorkloadIdentity",
                actions=[
                    "bedrock-agentcore:GetWorkloadAccessToken",
                    "bedrock-agentcore:GetWorkloadAccessTokenForJWT",
                    "bedrock-agentcore:GetWorkloadAccessTokenForUserId",
                ],
                resources=[
                    f"arn:aws:bedrock-agentcore:{region}:{account}:workload-identity-directory/default",
                    f"arn:aws:bedrock-agentcore:{region}:{account}:workload-identity-directory/default/workload-identity/*",
                ],
            )
        )

        runtime = agentcore.CfnRuntime(
            self,
            "Runtime",
            agent_runtime_name=RUNTIME_NAME,
            description="Pahadi Plan B: road-risk agent (Strands + Nova)",
            role_arn=role.role_arn,
            agent_runtime_artifact=agentcore.CfnRuntime.AgentRuntimeArtifactProperty(
                container_configuration=agentcore.CfnRuntime.ContainerConfigurationProperty(
                    container_uri=image.image_uri
                )
            ),
            network_configuration=agentcore.CfnRuntime.NetworkConfigurationProperty(
                network_mode="PUBLIC"
            ),
            protocol_configuration="HTTP",
            environment_variables={
                TABLE_NAME_ENV: table.table_name,
                BUCKET_ENV: bucket.bucket_name,
                config.REGION_ENV: config.REGION,
                "EXTRACT_MODEL_ID": config.EXTRACT_MODEL_ID_DEFAULT,
                "PLAN_MODEL_ID": config.PLAN_MODEL_ID_DEFAULT,
                # Off since 20 Dec: from the runtime, Google News links never left news.google.com
                # (log line: host=news.google.com title="Google News" chars_returned=85), so each
                # read cost 15-22 s and a browser session for nothing. read_article and
                # scripts/browser_check.py are kept; set "true" to try again.
                "USE_BROWSER": "false",
            },
        )
        runtime.node.add_dependency(role)  # the role's policy must exist before the runtime
        self.runtime_arn = runtime.attr_agent_runtime_arn

        ssm.StringParameter(
            self,
            "RuntimeArnParam",
            parameter_name=config.AGENT_ARN_PARAM,
            string_value=runtime.attr_agent_runtime_arn,
            description="AgentCore runtime ARN for the collector",
        )
        CfnOutput(self, "RuntimeArn", value=runtime.attr_agent_runtime_arn)
        CfnOutput(self, "RuntimeRoleArn", value=role.role_arn)
