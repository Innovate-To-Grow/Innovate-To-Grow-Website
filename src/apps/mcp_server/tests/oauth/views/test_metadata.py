from django.test import TestCase, override_settings

ISSUER = "https://api.example.edu"


@override_settings(BACKEND_URL=ISSUER + "/")
class MetadataTests(TestCase):
    def test_protected_resource_metadata_at_both_paths(self):
        for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.json(),
                    {
                        "resource": ISSUER + "/mcp",
                        "authorization_servers": [ISSUER],
                        "scopes_supported": ["mcp"],
                        "bearer_methods_supported": ["header"],
                        "resource_name": "I2G Admin",
                    },
                )

    def test_authorization_server_metadata(self):
        data = self.client.get("/.well-known/oauth-authorization-server").json()
        self.assertEqual(data["issuer"], ISSUER)
        self.assertEqual(data["authorization_endpoint"], ISSUER + "/mcp/oauth/authorize")
        self.assertEqual(data["token_endpoint"], ISSUER + "/mcp/oauth/token")
        self.assertEqual(data["revocation_endpoint"], ISSUER + "/mcp/oauth/revoke")
        self.assertEqual(data["code_challenge_methods_supported"], ["S256"])
        self.assertEqual(data["grant_types_supported"], ["authorization_code", "refresh_token"])
        self.assertEqual(data["token_endpoint_auth_methods_supported"], ["none"])
        self.assertTrue(data["client_id_metadata_document_supported"])
        self.assertTrue(data["authorization_response_iss_parameter_supported"])
        self.assertNotIn("registration_endpoint", data)

    def test_metadata_is_read_only(self):
        self.assertEqual(self.client.post("/.well-known/oauth-authorization-server").status_code, 405)
