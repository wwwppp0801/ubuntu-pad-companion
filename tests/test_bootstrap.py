import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock

SPEC = importlib.util.spec_from_file_location(
    "bootstrap", Path(__file__).parents[1] / "scripts/bootstrap-cloudflare.py"
)
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


class BootstrapTests(unittest.TestCase):
    def test_existing_bucket_is_not_created(self):
        request = Mock(
            return_value=(
                200,
                {"success": True, "result": {"name": "ubuntu-pad-companion"}},
            )
        )
        bootstrap.ensure_bucket("account", "ubuntu-pad-companion", request, create=True)
        self.assertEqual(request.call_count, 1)

    def test_missing_bucket_creation_and_recheck(self):
        request = Mock(
            side_effect=[
                (404, {"errors": [{"code": 10006}]}),
                (200, {"success": True}),
                (200, {"success": True, "result": {"name": "ubuntu-pad-companion"}}),
            ]
        )
        bootstrap.ensure_bucket("account", "ubuntu-pad-companion", request, create=True)
        self.assertEqual(
            [call.args[0] for call in request.call_args_list], ["GET", "POST", "GET"]
        )

    def test_permissions_and_unknown_404_never_trigger_create(self):
        for status, payload in (
            (403, {"errors": [{"code": 10000}]}),
            (404, {}),
            (500, {}),
        ):
            request = Mock(return_value=(status, payload))
            with self.assertRaises(bootstrap.BootstrapError):
                bootstrap.ensure_bucket(
                    "account", "ubuntu-pad-companion", request, create=True
                )
            self.assertEqual(request.call_count, 1)

    def test_normal_deploy_does_not_create_missing_bucket(self):
        request = Mock(return_value=(404, {"errors": [{"code": 10006}]}))
        with self.assertRaises(bootstrap.BootstrapError):
            bootstrap.ensure_bucket("account", "ubuntu-pad-companion", request)
        self.assertEqual(request.call_count, 1)
