# Copyright (c) 2025 ADBC Drivers Contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import argparse
import json
from pathlib import Path

import pytest
import tomlkit
from pydantic import ValidationError
from ruamel.yaml import YAML

from adbc_drivers_dev.generate import GenerateConfig, LangConfig, LangTestConfig
from adbc_drivers_dev.workflow import (
    generate_workflows,
    latest_action_version,
    template_environment,
)


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        (["v0.9.2", "v0.10.0-rc1"], ("v0.9.2", "sha0")),
        (["v0.9.2", "v0.10.0", "v0.10.0^{}"], ("v0.10.0", "sha2")),
        (["v1", "v1.2", "1.2.3", "v2.0.0-beta"], None),
    ],
)
def test_latest_action_version(monkeypatch, tags, expected):
    output = "\n".join(f"sha{i} refs/tags/{tag}" for i, tag in enumerate(tags))
    monkeypatch.setattr("subprocess.check_output", lambda *args, **kwargs: output)
    lookup = latest_action_version.__wrapped__
    if expected is None:
        with pytest.raises(ValueError, match="No valid version tags found"):
            lookup("example/action")
    else:
        _, tag, sha = lookup("example/action")
        assert (tag, sha) == expected


def test_model_default() -> None:
    config = GenerateConfig.model_validate({})
    assert config.driver == "(unknown)"
    assert config.private is False
    assert config.lang == {}
    assert config._processed_secrets == {
        "all": {},
        "build:release": {},
        "build:test": {},
        "test": {},
        "validate": {},
    }
    assert config._permissions == {}
    assert config.aws is None
    assert config.gcloud is False
    assert config.validation.extra_dependencies == {}
    assert config.validation.extra_pypi_dependencies == {}

    assert config.to_dict() == {
        "driver": "(unknown)",
        "repository": "(unknown)",
        "concurrency_key": None,
        "private": False,
        "license_header": None,
        "lang": {},
        "secrets": {
            "all": {},
            "build:release": {},
            "build:test": {},
            "test": {},
            "validate": {},
        },
        "permissions": {},
        "aws": None,
        "gcloud": False,
        "azure": False,
        "validation": {
            "extra_dependencies": {},
            "extra_pypi_dependencies": {},
        },
    }

    assert config == GenerateConfig.model_validate({})


def test_model_custom() -> None:
    config = GenerateConfig.model_validate({"driver": "postgresql"})
    assert config.driver == "postgresql"
    assert config.to_dict()["driver"] == "postgresql"
    assert config == config
    assert config != GenerateConfig.model_validate({})

    config = GenerateConfig.model_validate({"private": True})
    assert config.private is True
    assert config.to_dict()["private"] is True
    assert config == config
    assert config != GenerateConfig.model_validate({})

    config = GenerateConfig.model_validate({"lang": {"python": True, "java": False}})
    assert config.lang == {"python": LangConfig(), "java": None}
    assert config == config
    assert config != GenerateConfig.model_validate({})


def test_github_stack_behavior_default() -> None:
    assert LangConfig().github_stack_behavior == "all"
    config = GenerateConfig.model_validate({"lang": {"go": True}})
    assert config.lang["go"].github_stack_behavior == "all"


@pytest.mark.parametrize("behavior", ["all", "bottom", "top"])
@pytest.mark.parametrize("key", ["github-stack-behavior", "github_stack_behavior"])
def test_github_stack_behavior(key: str, behavior: str) -> None:
    config = GenerateConfig.model_validate({"lang": {"go": {key: behavior}}})
    assert config.lang["go"].github_stack_behavior == behavior
    assert (
        config.model_dump(by_alias=True)["lang"]["go"]["github-stack-behavior"]
        == behavior
    )
    assert config.model_dump()["lang"]["go"]["github_stack_behavior"] == behavior


@pytest.mark.parametrize("behavior", ["invalid", "TOP", "", None, True, 1])
def test_github_stack_behavior_invalid(behavior) -> None:
    with pytest.raises(ValidationError):
        GenerateConfig.model_validate(
            {"lang": {"go": {"github-stack-behavior": behavior}}}
        )


def test_params_secrets() -> None:
    config = GenerateConfig.model_validate(
        {
            "secrets": {
                "foo": "bar",
                "spam": {"secret": "eggs"},
                "fizz": {"secret": "buzz", "contexts": ["test", "validate"]},
            }
        }
    )
    assert config._processed_secrets == {
        "all": {"foo": "bar", "spam": "eggs", "fizz": "buzz"},
        "build:release": {"foo": "bar", "spam": "eggs"},
        "build:test": {"foo": "bar", "spam": "eggs"},
        "test": {"foo": "bar", "spam": "eggs", "fizz": "buzz"},
        "validate": {"foo": "bar", "spam": "eggs", "fizz": "buzz"},
    }
    assert config.to_dict()["secrets"] == {
        "all": {"foo": "bar", "spam": "eggs", "fizz": "buzz"},
        "build:release": {"foo": "bar", "spam": "eggs"},
        "build:test": {"foo": "bar", "spam": "eggs"},
        "test": {"foo": "bar", "spam": "eggs", "fizz": "buzz"},
        "validate": {"foo": "bar", "spam": "eggs", "fizz": "buzz"},
    }


def test_extra_pypi_dependencies_by_platform() -> None:
    dependencies = {
        "plain": ">=1",
        "included": {"version": ">=2", "test-packages": True},
        "excluded": {"version": ">=3", "test-packages": False},
        "implicit": {"version": ">=4"},
    }
    config = GenerateConfig.model_validate(
        {"validation": {"extra-pypi-dependencies": dependencies}}
    )
    template = template_environment().get_template("pixi.toml")
    targets = tomlkit.parse(template.render(**config.to_dict()))["target"]
    for platform in ["linux-64", "linux-aarch64", "osx-arm64", "win-64", "win-arm64"]:
        packages = targets[platform]["pypi-dependencies"]
        expected = {"included": ">=2"}
        if platform != "win-arm64":
            expected.update(plain=">=1", excluded=">=3", implicit=">=4")
        assert {k: packages[k] for k in dependencies if k in packages} == expected


def test_params_aws() -> None:
    config = GenerateConfig.model_validate({"aws": {"region": "us-west-2"}})
    assert config.aws.region == "us-west-2"
    assert config._permissions == {"id_token": True}
    assert config.to_dict()["permissions"] == {"id_token": True}
    assert config._processed_secrets == {
        "all": {
            "AWS_ROLE": "AWS_ROLE",
            "AWS_ROLE_SESSION_NAME": "AWS_ROLE_SESSION_NAME",
        },
        "build:release": {},
        "build:test": {},
        "test": {},
        "validate": {},
    }
    assert config.to_dict()["secrets"] == {
        "all": {
            "AWS_ROLE": "AWS_ROLE",
            "AWS_ROLE_SESSION_NAME": "AWS_ROLE_SESSION_NAME",
        },
        "build:release": {},
        "build:test": {},
        "test": {},
        "validate": {},
    }


def test_params_gcloud() -> None:
    config = GenerateConfig.model_validate({"gcloud": True})
    assert config.gcloud is True
    assert config._permissions == {"id_token": True}
    assert config.to_dict()["permissions"] == {"id_token": True}
    assert config._processed_secrets == {
        "all": {
            "GCLOUD_SERVICE_ACCOUNT": "GCLOUD_SERVICE_ACCOUNT",
            "GCLOUD_WORKLOAD_IDENTITY_PROVIDER": "GCLOUD_WORKLOAD_IDENTITY_PROVIDER",
        },
        "build:release": {},
        "build:test": {},
        "test": {},
        "validate": {},
    }
    assert config.to_dict()["secrets"] == {
        "all": {
            "GCLOUD_SERVICE_ACCOUNT": "GCLOUD_SERVICE_ACCOUNT",
            "GCLOUD_WORKLOAD_IDENTITY_PROVIDER": "GCLOUD_WORKLOAD_IDENTITY_PROVIDER",
        },
        "build:release": {},
        "build:test": {},
        "test": {},
        "validate": {},
    }


def test_params_invalid() -> None:
    with pytest.raises(ValidationError):
        GenerateConfig.model_validate({"private": ""})

    with pytest.raises(ValidationError):
        GenerateConfig.model_validate({"environment": 2})

    with pytest.raises(ValidationError):
        GenerateConfig.model_validate({"environment": ""})

    with pytest.raises(ValidationError):
        GenerateConfig.model_validate(
            {
                "secrets": {
                    "fizz": {
                        "secret": "buzz",
                        "contexts": ["test", "validate"],
                        "foo": "bar",
                    },
                }
            }
        )

    with pytest.raises(ValidationError):
        GenerateConfig.model_validate(
            {
                "secrets": {
                    "fizz": {"secret": "buzz", "contexts": ["asdf"], "foo": "bar"},
                }
            }
        )


def test_model_unknown() -> None:
    with pytest.raises(ValidationError):
        GenerateConfig.model_validate({"unknown_key": "value"})

    with pytest.raises(ValidationError):
        GenerateConfig.model_validate({"aws": {"foo": "bar"}})

    with pytest.raises(ValidationError):
        GenerateConfig.model_validate({"aws": {"region": "foo", "foo": "bar"}})


def test_validation_config_alias() -> None:
    config = GenerateConfig.model_validate(
        {"validation": {"extra-dependencies": {"pytest": "^7.0", "black": "*"}}}
    )
    assert config.validation.extra_dependencies == {"pytest": "^7.0", "black": "*"}
    assert config.validation.extra_pypi_dependencies == {}

    config = GenerateConfig.model_validate(
        {"validation": {"extra_dependencies": {"mypy": "^1.0"}}}
    )
    assert config.validation.extra_dependencies == {"mypy": "^1.0"}
    assert config.validation.extra_pypi_dependencies == {}

    config = GenerateConfig.model_validate(
        {"validation": {"extra_pypi_dependencies": {"mypy": ">=1.0"}}}
    )
    assert config.validation.extra_dependencies == {}
    assert config.validation.extra_pypi_dependencies == {"mypy": ">=1.0"}


def test_params_aws_and_gcloud() -> None:
    config = GenerateConfig.model_validate(
        {"aws": {"region": "us-west-2"}, "gcloud": True}
    )
    assert config.aws.region == "us-west-2"
    assert config.gcloud is True
    assert config._permissions == {"id_token": True}

    # Ensure both sets of secrets end up in "all"
    assert config._processed_secrets["all"] == {
        "AWS_ROLE": "AWS_ROLE",
        "AWS_ROLE_SESSION_NAME": "AWS_ROLE_SESSION_NAME",
        "GCLOUD_SERVICE_ACCOUNT": "GCLOUD_SERVICE_ACCOUNT",
        "GCLOUD_WORKLOAD_IDENTITY_PROVIDER": "GCLOUD_WORKLOAD_IDENTITY_PROVIDER",
    }

    # Individual contexts should be empty too
    assert config._processed_secrets["build:release"] == {}
    assert config._processed_secrets["build:test"] == {}
    assert config._processed_secrets["test"] == {}
    assert config._processed_secrets["validate"] == {}


def test_default_model() -> None:
    config = GenerateConfig().model_dump(
        mode="json",
        by_alias=True,
        exclude_none=True,
    )

    # Should include the basic fields with defaults
    assert config["driver"] == "(unknown)"
    assert config["private"] is False
    assert config["lang"] == {}
    assert config["secrets"] == {}
    assert config["gcloud"] is False
    assert config["validation"] == {
        "extra-dependencies": {},
        "extra-pypi-dependencies": {},
    }

    # Should not include None values (environment, aws)
    assert "environment" not in config
    assert "aws" not in config

    # Should not include private fields
    assert "_processed_secrets" not in config
    assert "_permissions" not in config


def test_repository_override() -> None:
    config = GenerateConfig.model_validate({"driver": "foo"})
    assert config.driver == "foo"
    assert config.repository == "foo"

    config = GenerateConfig.model_validate({"driver": "foo", "repository": "bar"})
    assert config.driver == "foo"
    assert config.repository == "bar"


def test_exclude_platforms_config() -> None:
    assert LangConfig().exclude_platforms == []
    for key in ("exclude-platforms", "exclude_platforms"):
        config = GenerateConfig.model_validate(
            tomlkit.loads(f'[lang.go]\n{key} = ["linux_arm64"]\n').unwrap()
        )
        assert config.lang["go"].exclude_platforms == ["linux_arm64"]
        assert config.lang["go"].model_dump(by_alias=True)["exclude-platforms"] == [
            "linux_arm64"
        ]


@pytest.mark.parametrize(
    "excluded",
    [
        ["linux_aarch64"],
        ["win_amd64"],
        "linux_arm64",
        ["linux_amd64", "linux_arm64", "macos_arm64", "windows_amd64"],
    ],
)
def test_exclude_platforms_invalid(excluded) -> None:
    with pytest.raises(ValidationError):
        LangConfig.model_validate({"exclude-platforms": excluded})


def test_generate_schema_matches_model() -> None:
    schema_path = Path(__file__).parents[1] / "schema" / "generate-schema.json"
    assert json.loads(schema_path.read_text()) == GenerateConfig.model_json_schema(
        mode="validation"
    )


def test_test_timeout_config() -> None:
    assert LangTestConfig().timeout_minutes == 15
    for key in ("timeout-minutes", "timeout_minutes"):
        config = LangTestConfig.model_validate({key: 30})
        assert config.timeout_minutes == 30
        assert config.model_dump(by_alias=True)["timeout-minutes"] == 30


@pytest.mark.parametrize("timeout", [0, -1, "15", "PT15M", 1.5, 15.0, True, None])
def test_test_timeout_invalid(timeout) -> None:
    with pytest.raises(ValidationError):
        LangTestConfig.model_validate({"timeout-minutes": timeout})


@pytest.mark.parametrize("lang", ["go", "rust"])
@pytest.mark.parametrize(
    ("options", "expected"),
    [({}, 4), ({"max-parallel": 1}, 1), ({"max_parallel": 2}, 2)],
)
def test_validation_max_parallel(tmp_path, lang, options, expected):
    workflows = tmp_path / ".github/workflows"
    workflows.mkdir(parents=True)
    config = {"lang": {lang: {"validation": options}}}
    (workflows / "generate.toml").write_text(tomlkit.dumps(config))
    (tmp_path / lang).mkdir()
    (tmp_path / lang / "license.tpl").touch()

    assert generate_workflows(argparse.Namespace(repository=tmp_path)) == 0
    for kind in ("test", "release"):
        workflow = YAML(typ="safe").load(workflows / f"{lang}_{kind}.yaml")
        assert workflow["jobs"]["validate"]["strategy"]["max-parallel"] == expected


@pytest.mark.parametrize("value", [0, -1, "1", 1.5, 1.0, True, None])
def test_validation_max_parallel_invalid(value):
    with pytest.raises(ValidationError):
        GenerateConfig.model_validate(
            {"lang": {"go": {"validation": {"max-parallel": value}}}}
        )


@pytest.mark.parametrize(
    ("secrets", "key", "expected"),
    [
        (
            {"token": "TOKEN"},
            None,
            "${{ inputs.ref || github.ref }}-${{ github.workflow }}",
        ),
        ({}, None, "${{ github.ref }}-${{ github.workflow }}"),
        ({"token": "TOKEN"}, "shared", "shared"),
    ],
)
def test_workflow_concurrency(tmp_path, secrets, key, expected):
    workflows = tmp_path / ".github/workflows"
    workflows.mkdir(parents=True)
    config = {"lang": {"go": True}, "secrets": secrets}
    if key:
        config["concurrency-key"] = key
    (workflows / "generate.toml").write_text(tomlkit.dumps(config))
    (tmp_path / "go").mkdir()
    (tmp_path / "go/license.tpl").touch()

    assert generate_workflows(argparse.Namespace(repository=tmp_path)) == 0
    prefix = "  group: ${{ github.repository }}-"
    assert prefix + expected in (workflows / "go_test.yaml").read_text().splitlines()
    release = key or "${{ github.ref }}-${{ github.workflow }}"
    assert prefix + release in (workflows / "go_release.yaml").read_text().splitlines()
