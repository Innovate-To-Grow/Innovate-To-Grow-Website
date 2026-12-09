"""The post-quantum migration switches reach both ECS containers from the deploy config, with safe defaults."""

import json

from django.test import SimpleTestCase

from . import test_ecs_task_definition as base
from .test_ecs_task_definition import TASK_DEFINITION_PATH, WORKFLOW_PATH, validator

SWITCHES = {
    "AUTH_PASSWORD_ENCRYPTION": ("hybrid_preferred", ("rsa", "hybrid_preferred", "hybrid_only")),
    "AUTH_KEY_AT_REST_ALGORITHM": ("aes256gcm", ("aes256gcm", "fernet")),
    "SNS_REJECT_SIGNATURE_V1": ("false", ("true", "false")),
}


class ECSPqcSwitchTests(SimpleTestCase):
    _rendered = base.ECSTaskDefinitionTopologyTests._rendered  # module import: unittest does not collect it twice

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.taskdef = json.loads(TASK_DEFINITION_PATH.read_text(encoding="utf-8"))

    def test_every_allowed_value_renders_valid(self):
        for name, (_default, allowed) in SWITCHES.items():
            for value in allowed:
                with self.subTest(name=name, value=value):
                    validator.validate_task_definition(self._rendered(**{name: value}), rendered=True)

    def test_an_unknown_value_is_refused_before_deploy(self):
        for name in SWITCHES:
            with self.subTest(name=name), self.assertRaisesRegex(validator.TaskDefinitionValidationError, name):
                validator.validate_task_definition(self._rendered(**{name: "bogus"}), rendered=True)

    def test_template_keeps_the_placeholders(self):
        web = next(c for c in self.taskdef["containerDefinitions"] if c["name"] == validator.WEB_CONTAINER)
        environment = {item["name"]: item["value"] for item in web["environment"]}
        for name in SWITCHES:
            self.assertEqual(environment[name], f"__{name}__")

    def test_workflow_renders_each_switch_with_its_safe_default(self):
        workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
        for name, (default, _allowed) in SWITCHES.items():
            with self.subTest(name=name):
                self.assertIn(f"{name}: ${{{{ env.{name} || '{default}' }}}}", workflow)
                self.assertIn(f'"__{name}__": env_value("{name}", "{default}")', workflow)

    def test_deploy_config_accepts_the_switches(self):
        keys = json.loads((TASK_DEFINITION_PATH.parents[2] / "aws" / "cicd" / "deploy-config-keys.json").read_text())
        self.assertLessEqual(set(SWITCHES), set(keys))
