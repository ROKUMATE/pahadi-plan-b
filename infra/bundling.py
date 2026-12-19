"""Lambda code assets for the repo's Python packages (Python 3.12, arm64).

The asset root is the repo root, keeping only the packages a function needs: tests, web/,
infra/, .local/ and the rest are excluded. Dependencies are installed as linux/aarch64 wheels:
- locally with uv (fast, no Docker), or
- inside the SAM build image when uv isn't installed.
"""

import shutil
import subprocess
from pathlib import Path

import aws_cdk as cdk
import jsii
from aws_cdk import aws_lambda as lambda_

REPO_ROOT = Path(__file__).resolve().parent.parent
ALWAYS_EXCLUDE = ["**/tests", "**/__pycache__", "**/*.pyc", "**/cdk.out", "**/.pytest_cache"]
_UV_CANDIDATES = ("uv", "/opt/homebrew/bin/uv", str(Path.home() / ".local/bin/uv"))


def asset_excludes(keep: list[str]) -> list[str]:
    """Exclude every top-level entry of the repo except ``keep``, plus test/cache files."""
    top = sorted(p.name for p in REPO_ROOT.iterdir() if p.name not in keep)
    return top + ALWAYS_EXCLUDE


@jsii.implements(cdk.ILocalBundling)
class UvBundling:
    def __init__(self, packages: list[str], requirements: str) -> None:
        self.packages, self.requirements = packages, requirements

    def try_bundle(self, output_dir: str, options: cdk.BundlingOptions) -> bool:
        uv = next((found for c in _UV_CANDIDATES if (found := shutil.which(c))), None)
        if uv is None:
            return False  # CDK falls back to Docker bundling
        subprocess.run(
            [
                uv,
                "pip",
                "install",
                "--quiet",
                "--target",
                output_dir,
                "--python-platform",
                "aarch64-manylinux2014",
                "--python-version",
                "3.12",
                "-r",
                str(REPO_ROOT / self.requirements),
            ],
            check=True,
        )
        ignore = shutil.ignore_patterns("tests", "__pycache__", "*.pyc")
        for package in self.packages:
            shutil.copytree(REPO_ROOT / package, Path(output_dir) / package, ignore=ignore)
        return True


def python_code(packages: list[str], requirements: str) -> lambda_.Code:
    """Code asset with ``packages`` (top-level dirs) and ``requirements`` installed."""
    copy = " ".join(packages)
    return lambda_.Code.from_asset(
        str(REPO_ROOT),
        exclude=asset_excludes(packages),
        bundling=cdk.BundlingOptions(
            image=lambda_.Runtime.PYTHON_3_12.bundling_image,
            platform="linux/arm64",
            command=[
                "bash",
                "-c",
                f"pip install -q -r {requirements} -t /asset-output && cp -r {copy} /asset-output/"
                " && find /asset-output -name tests -type d -prune -exec rm -rf {} +",
            ],
            local=UvBundling(packages, requirements),
        ),
    )
